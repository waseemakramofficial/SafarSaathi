"""Small JSON GET helper with timeout and one retry, shared by the OSM integrations."""
from __future__ import annotations

USER_AGENT = "SafarSaathi/1.0 (university project; Islamabad-Rawalpindi)"


class UpstreamError(Exception):
    pass


def get_json(url: str, params: dict, timeout: float = 5.0, retries: int = 1, client=None) -> dict:
    """GET url and return parsed JSON. Retries once on network errors and 5xx (NFR-REL-02).
    `client` may be any object with .get(url, params=, timeout=, headers=) – used by tests."""
    transport_errors: tuple = (OSError, ValueError)
    if client is None:
        import httpx

        client = httpx
        transport_errors = (httpx.HTTPError, OSError, ValueError)
    else:
        try:
            import httpx

            transport_errors = (httpx.HTTPError, OSError, ValueError)
        except ImportError:
            pass
    last: Exception | None = None
    for _ in range(retries + 1):
        try:
            resp = client.get(url, params=params, timeout=timeout, headers={"User-Agent": USER_AGENT})
            if resp.status_code >= 500 or resp.status_code == 429:
                last = UpstreamError(f"HTTP {resp.status_code}")
                continue
            if resp.status_code >= 400:
                # Many APIs (e.g. OSRM "NoRoute") explain 4xx in a JSON body: let the caller read it.
                try:
                    return resp.json()
                except ValueError:
                    raise UpstreamError(f"HTTP {resp.status_code}")
            return resp.json()
        except transport_errors as exc:
            last = exc
    raise UpstreamError(str(last))
