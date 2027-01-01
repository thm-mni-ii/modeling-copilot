import asyncio
import time
from typing import Any

from kubernetes import client, config
from kubernetes.client.rest import ApiException

from ..settings import Settings

SESSION_LABEL = "agents.modeling-copilot/session"
SESSION_SELECTOR = "app.kubernetes.io/component=session"


def pod_name(session_id: str) -> str:
    return f"agent-session-{session_id}"


class PodDriver:
    """Creates and deletes one pod per session; the sync kubernetes client runs in worker threads."""

    def __init__(self, settings: Settings) -> None:
        config.load_incluster_config()
        self._api = client.CoreV1Api()
        self._ns = settings.namespace
        self._image = settings.agents_image

    def _spec(self, session_id: str) -> client.V1Pod:
        return client.V1Pod(
            metadata=client.V1ObjectMeta(
                name=pod_name(session_id),
                labels={
                    "app.kubernetes.io/component": "session",
                    "app.kubernetes.io/part-of": "agents",
                    SESSION_LABEL: session_id,
                },
            ),
            spec=client.V1PodSpec(
                service_account_name="agent-session",
                automount_service_account_token=False,
                restart_policy="Never",
                termination_grace_period_seconds=15,
                security_context=client.V1PodSecurityContext(run_as_non_root=True),
                containers=[
                    client.V1Container(
                        name="session",
                        image=self._image,
                        image_pull_policy="IfNotPresent",
                        command=["python", "-m", "modeling_agents.runtime"],
                        env_from=[
                            client.V1EnvFromSource(config_map_ref=client.V1ConfigMapEnvSource(name="agent-config")),
                            client.V1EnvFromSource(secret_ref=client.V1SecretEnvSource(name="agent-secrets")),
                            client.V1EnvFromSource(secret_ref=client.V1SecretEnvSource(name="agent-mcp-secrets", optional=True)),
                        ],
                        env=[client.V1EnvVar(name="SESSION_ID", value=session_id)],
                        ports=[client.V1ContainerPort(name="http", container_port=8080)],
                        readiness_probe=client.V1Probe(
                            http_get=client.V1HTTPGetAction(path="/healthz", port="http"), period_seconds=2
                        ),
                        resources=client.V1ResourceRequirements(
                            requests={"cpu": "50m", "memory": "192Mi"}, limits={"cpu": "1", "memory": "512Mi"}
                        ),
                    )
                ],
            ),
        )

    async def create(self, session_id: str) -> str:
        await asyncio.to_thread(self._api.create_namespaced_pod, self._ns, self._spec(session_id))
        return pod_name(session_id)

    async def delete(self, name: str) -> None:
        try:
            await asyncio.to_thread(self._api.delete_namespaced_pod, name, self._ns)
        except ApiException as error:
            if error.status != 404:
                raise

    @staticmethod
    def _summary(pod: client.V1Pod) -> dict[str, Any]:
        status = pod.status
        ready = any(c.type == "Ready" and c.status == "True" for c in status.conditions or [])
        return {"phase": status.phase, "ready": ready, "ip": status.pod_ip}

    async def get(self, name: str) -> dict[str, Any] | None:
        try:
            pod = await asyncio.to_thread(self._api.read_namespaced_pod, name, self._ns)
        except ApiException as error:
            if error.status == 404:
                return None
            raise
        return self._summary(pod)

    async def list_session_pods(self) -> list[dict[str, Any]]:
        pods = await asyncio.to_thread(self._api.list_namespaced_pod, self._ns, label_selector=SESSION_SELECTOR)
        return [
            {"name": p.metadata.name, "session_id": (p.metadata.labels or {}).get(SESSION_LABEL), **self._summary(p)}
            for p in pods.items
        ]

    async def wait_ready(self, name: str, timeout: float = 120) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            pod = await self.get(name)
            if pod is None or pod["phase"] in ("Failed", "Succeeded"):
                raise RuntimeError(f"Pod {name} ended before it was ready ({pod['phase'] if pod else 'gone'})")
            if pod["ready"] and pod["ip"]:
                return pod
            await asyncio.sleep(1)
        raise TimeoutError(f"Pod {name} not ready after {timeout:.0f}s")

    async def wait_gone(self, name: str, timeout: float = 60) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if await self.get(name) is None:
                return
            await asyncio.sleep(1)
        raise TimeoutError(f"Pod {name} still present after {timeout:.0f}s")
