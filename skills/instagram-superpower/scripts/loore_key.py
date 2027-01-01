"""Requests that carry the Loore key, for download.sh and analyze.sh."""
from __future__ import annotations

import re
import urllib.parse
import urllib.request

# The Loore key goes only to Loore: https loore.ai hosts, or this machine when the key is
# a test fake. Same block in every skill that calls Loore (skills are installed one by one).
_LOORE_NETLOC = re.compile(r"(?:[a-z0-9-]+\.)*loore\.ai(?::443)?")
_LOCAL_NETLOC = re.compile(r"(?:127\.0\.0\.1|localhost)(?::[0-9]{1,5})?")


def keyed_request(url: str, key: str, *, data: bytes | None = None,
                  headers: dict[str, str] | None = None) -> urllib.request.Request:
    """Build a request with the key, refusing any address that is not Loore.

    The key is an unredirected header: urllib does not repeat it after a redirect.

    Raises:
        ValueError: the key must not be sent to `url`.
    """
    parts = urllib.parse.urlsplit(url)
    netloc = parts.netloc.lower()
    loore = parts.scheme == "https" and _LOORE_NETLOC.fullmatch(netloc)
    local_test = parts.scheme == "http" and key.startswith("test-") and _LOCAL_NETLOC.fullmatch(netloc)
    if not (loore or local_test):
        raise ValueError(f"the Loore key is not sent to {parts.scheme}://{parts.hostname}: "
                         "only https loore.ai is allowed (check LOORE_API_BASE)")
    request = urllib.request.Request(url, data=data, headers=headers or {})
    request.add_unredirected_header("Authorization", f"Bearer {key}")
    return request
