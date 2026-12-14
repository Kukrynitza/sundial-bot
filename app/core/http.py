from __future__ import annotations

import asyncio
import logging

import httpx

log = logging.getLogger(__name__)

RETRY_STATUS = {429, 500, 502, 503, 504}


async def request_json(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    params: dict | None = None,
    json: dict | None = None,
    timeout: float = 60,
    attempts: int = 3,
) -> httpx.Response:
    """HTTP-запрос с повтором при 429/5xx и сетевых ошибках."""
    delay = 1.0
    last_error: Exception | None = None

    for attempt in range(1, attempts + 1):
        try:
            async with httpx.AsyncClient(
                timeout=timeout, follow_redirects=True
            ) as client:
                response = await client.request(
                    method,
                    url,
                    headers=headers,
                    params=params,
                    json=json,
                )
                if response.status_code in RETRY_STATUS and attempt < attempts:
                    log.warning(
                        "HTTP %s от %s, повтор %s/%s",
                        response.status_code,
                        url,
                        attempt,
                        attempts,
                    )
                    await asyncio.sleep(delay)
                    delay *= 2
                    continue
                response.raise_for_status()
                return response
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last_error = exc
            if attempt >= attempts:
                raise
            log.warning(
                "Ошибка %s, повтор %s/%s",
                type(exc).__name__,
                attempt,
                attempts,
            )
            await asyncio.sleep(delay)
            delay *= 2

    if last_error is not None:
        raise last_error
    raise RuntimeError("HTTP-запрос не выполнен")


async def get_json(url: str, **kwargs) -> httpx.Response:
    return await request_json("GET", url, **kwargs)


async def post_json(url: str, **kwargs) -> httpx.Response:
    return await request_json("POST", url, **kwargs)


async def delete_json(url: str, **kwargs) -> httpx.Response:
    return await request_json("DELETE", url, **kwargs)
