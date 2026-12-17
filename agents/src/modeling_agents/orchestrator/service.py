import asyncio
import json
import logging
import urllib.request
from datetime import datetime, timezone
from typing import Any

from ..definitions import load_definition
from ..models import load_model_specs
from ..settings import Settings
from .pods import PodDriver, pod_name
from .sessions import SessionStore

log = logging.getLogger("orchestrator")


class SessionError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


class SessionService:
    """Lifecycle logic on top of the session store and the pod driver (single orchestrator replica)."""

    def __init__(self, settings: Settings, store: SessionStore, pods: PodDriver) -> None:
        self.settings, self.store, self.pods = settings, store, pods
        self._starting: dict[str, asyncio.Task] = {}  # pod start in progress in this process
        self._stopping: set[str] = set()  # pod stop in progress in this process

    async def _transition(self, session_id: str, allowed_from: list[str], to: str, **fields: Any) -> dict[str, Any]:
        doc = await self.store.transition(session_id, allowed_from, to, **fields)
        if doc:
            return doc
        if not await self.store.get(session_id):
            raise SessionError(404, "not_found", f"Session '{session_id}' not found")
        raise SessionError(409, "invalid_state", f"Session '{session_id}' cannot go to '{to}' from its current state")

    async def create(self, owner_id: str, definition_id: str, model_id: str | None) -> dict[str, Any]:
        try:
            definition = load_definition(definition_id)
        except (ValueError, OSError) as error:
            raise SessionError(422, "invalid_request", str(error))
        if model_id:
            if model_id not in load_model_specs():
                raise SessionError(422, "invalid_request", f"Unknown model '{model_id}'")
            definition = definition.model_copy(update={"model": model_id})
        doc = await self.store.create(owner_id, definition)
        self._spawn_start(doc["_id"])
        return doc

    def _spawn_start(self, session_id: str) -> None:
        task = asyncio.create_task(self._start_pod(session_id))
        self._starting[session_id] = task
        task.add_done_callback(lambda _: self._starting.pop(session_id, None))

    async def _start_pod(self, session_id: str) -> None:
        name = pod_name(session_id)
        try:
            await self.pods.create(session_id)
            await self.store.transition(session_id, ["starting"], "starting", pod_name=name)
            await self.pods.wait_ready(name)
            if not await self.store.transition(session_id, ["starting"], "active", last_activity_at=_now()):
                await self.pods.delete(name)  # stopped while starting
        except asyncio.CancelledError:
            raise  # stop() deletes the pod
        except Exception as error:
            log.exception("Pod start failed for %s", session_id)
            if await self.store.transition(session_id, ["starting"], "failed", error=str(error) or type(error).__name__):
                await self.pods.delete(name)

    async def start(self, session_id: str) -> dict[str, Any]:
        doc = await self._transition(
            session_id, ["stopped", "failed"], "starting", error=None, pod_name=None, last_activity_at=_now()
        )
        self._spawn_start(session_id)
        return doc

    async def stop(self, session_id: str) -> dict[str, Any]:
        doc = await self._transition(session_id, ["starting", "active"], "stopping")
        task = self._starting.get(session_id)
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        return await self._finish_stop(session_id) or doc

    async def _finish_stop(self, session_id: str) -> dict[str, Any] | None:
        """Delete the pod and wait until it is gone before `stopped`: two pods must never write `seq` together."""
        if session_id in self._stopping:
            return None
        self._stopping.add(session_id)
        name = pod_name(session_id)
        try:
            await self.pods.delete(name)
            await self.pods.wait_gone(name)
        except Exception as error:
            log.exception("Pod stop failed for %s", session_id)
            return await self.store.transition(session_id, ["stopping"], "failed", error=str(error) or type(error).__name__)
        finally:
            self._stopping.discard(session_id)
        return await self.store.transition(session_id, ["stopping"], "stopped", pod_name=None)

    async def archive(self, session_id: str) -> dict[str, Any]:
        return await self._transition(session_id, ["stopped", "failed"], "archived")

    async def unarchive(self, session_id: str) -> dict[str, Any]:
        return await self._transition(session_id, ["archived"], "stopped")

    async def drain(self) -> int:
        sessions = await self.store.list_by_status(["starting", "active"])
        results = await asyncio.gather(*(self.stop(s["_id"]) for s in sessions), return_exceptions=True)
        return sum(not isinstance(r, Exception) for r in results)

    async def _fail_crashed(self, session_id: str, phase: str) -> None:
        if await self.store.transition(session_id, ["active"], "failed", error=f"Pod ended with phase {phase}"):
            await self.pods.delete(pod_name(session_id))

    async def maintenance(self) -> None:
        # Sessions are listed before pods: a pod created in between belongs to a task in `_starting`.
        sessions = {s["_id"]: s for s in await self.store.list_by_status(["starting", "active", "stopping"])}
        pods = {p["session_id"]: p for p in await self.pods.list_session_pods()}
        for sid, pod in pods.items():
            if sid not in sessions and sid not in self._starting:
                log.info("Deleting orphan pod %s", pod["name"])
                await self.pods.delete(pod["name"])
        for sid, session in sessions.items():
            pod = pods.get(sid)
            status = session["status"]
            if status == "stopping":
                await self._finish_stop(sid)
            elif status == "starting" and sid not in self._starting:
                if pod is None:
                    await self.store.transition(sid, ["starting"], "stopped", pod_name=None)
                elif await self.store.transition(sid, ["starting"], "stopping"):
                    await self._finish_stop(sid)
            elif status == "active":
                if pod is None:
                    await self.store.transition(sid, ["active"], "stopped", pod_name=None)
                elif pod["phase"] in ("Failed", "Succeeded"):
                    await self._fail_crashed(sid, pod["phase"])
                elif pod["ready"] and pod["ip"]:
                    await self._check_idle(session, pod["ip"])

    async def _check_idle(self, session: dict[str, Any], ip: str) -> None:
        try:
            health = await asyncio.to_thread(_get_json, f"http://{ip}:8080/healthz")
        except Exception as error:
            log.warning("Healthz of session %s failed: %s", session["_id"], error)
            return
        now = _now()
        pod_activity = datetime.fromisoformat(health["last_activity_at"])
        # A connected client counts as activity, so the idle clock starts at disconnect.
        last = now if health["connections"] else max(pod_activity, session["last_activity_at"])
        await self.store.touch(session["_id"], last)
        if (
            health["connections"] == 0
            and health["run_state"] == "idle"
            and (now - last).total_seconds() > self.settings.idle_timeout_seconds
        ):
            log.info("Stopping idle session %s", session["_id"])
            try:
                await self.stop(session["_id"])
            except SessionError:
                pass

    async def run_maintenance_loop(self) -> None:
        while True:
            try:
                await self.maintenance()
            except Exception:
                log.exception("Maintenance pass failed")
            await asyncio.sleep(self.settings.reaper_interval_seconds)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _get_json(url: str) -> dict[str, Any]:
    with urllib.request.urlopen(url, timeout=5) as response:
        return json.load(response)
