"""Which models the shared AI server offers; only workflow services talk to the models themselves."""

import time

import httpx

from modeling_api.core.config import settings
from modeling_api.core.errors import ApiError

KEEP_SECONDS = 60

_offer: tuple[float, set[str]] = (0, set())


async def offered(names: str) -> list[str]:
    """Those of the comma-separated models that the server offers now, asked at most once a minute."""
    global _offer
    if not (settings.ai_server_url and settings.ai_server_token):
        raise ApiError(503, "AI_SERVER_MISSING", "The AI server is not set up.")
    until, models = _offer
    if time.monotonic() >= until:
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                response = await client.get(f"{settings.ai_server_url.rstrip('/')}/models", headers={"Authorization": f"Bearer {settings.ai_server_token}"})
                response.raise_for_status()
                models = {model["id"] for model in response.json()["data"]}
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
            raise ApiError(503, "AI_SERVER_UNAVAILABLE", "The AI server does not answer at the moment. Try again later.") from error
        _offer = (time.monotonic() + KEEP_SECONDS, models)
    if not (found := [name for name in (item.strip() for item in names.split(",")) if name in models]):
        raise ApiError(503, "MODEL_NOT_AVAILABLE", "The AI server does not offer the chosen models at the moment.")
    return found
