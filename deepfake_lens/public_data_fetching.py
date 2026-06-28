from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request

from .public_data_types import (
    PUBLIC_FETCH_ALLOWED_HOST_SUFFIXES,
    PUBLIC_FETCH_ALLOWED_HOSTS,
    PUBLIC_FETCH_ALLOWED_SCHEMES,
    PUBLIC_FETCH_LOCAL_FIXTURE_SCHEMES,
    PublicDataJsonValue,
)


def _read_url(url: str, timeout_seconds: float, *, allow_local_urls: bool = False) -> bytes:
    last_error: OSError | None = None
    for attempt in range(3):
        try:
            data, _ = _download_bytes(url, timeout_seconds, allow_local_urls=allow_local_urls)
            return data
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code not in {429, 500, 502, 503, 504} or attempt == 2:
                raise
            time.sleep(2.0 * (attempt + 1))
        except OSError as exc:
            last_error = exc
            if attempt == 2:
                raise
            time.sleep(1.0 * (attempt + 1))
    if last_error:
        raise last_error
    raise OSError("failed to read URL")


def _read_json_url(url: str, timeout_seconds: float, *, allow_local_urls: bool = False) -> PublicDataJsonValue:
    return json.loads(_read_url(url, timeout_seconds, allow_local_urls=allow_local_urls).decode("utf-8"))


def _download_bytes(url: str, timeout_seconds: float, *, allow_local_urls: bool = False) -> tuple[bytes, str]:
    _validate_public_fetch_url(url, allow_local_urls=allow_local_urls)
    request: urllib.request.Request | str
    if url.startswith("https://"):
        request = urllib.request.Request(url, headers={"User-Agent": "deepfake-lens/0.1 public-data-fetch"})
    else:
        request = url
    with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
        content_type = response.headers.get("content-type", "")
        return response.read(), content_type


def _validate_public_fetch_url(url: str, *, allow_local_urls: bool = False) -> None:
    parsed = urllib.parse.urlparse(url)
    scheme = parsed.scheme.lower()
    allowed_schemes = PUBLIC_FETCH_ALLOWED_SCHEMES
    if allow_local_urls:
        allowed_schemes = PUBLIC_FETCH_ALLOWED_SCHEMES | PUBLIC_FETCH_LOCAL_FIXTURE_SCHEMES
    if scheme not in allowed_schemes:
        raise OSError(f"unsupported URL scheme for public dataset fetch: {scheme or '<missing>'}")
    if scheme == "https" and not parsed.netloc:
        raise OSError("public dataset fetch URL must include a host")
    if scheme == "https" and not _is_allowed_public_fetch_host(parsed.hostname or ""):
        raise OSError(f"untrusted URL host for public dataset fetch: {parsed.hostname or '<missing>'}")
    if scheme == "file" and not parsed.path:
        raise OSError("local fixture URL must include a file path")


def _is_allowed_public_fetch_host(host: str) -> bool:
    lowered = host.lower().rstrip(".")
    return lowered in PUBLIC_FETCH_ALLOWED_HOSTS or lowered.endswith(PUBLIC_FETCH_ALLOWED_HOST_SUFFIXES)
