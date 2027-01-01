"""Links from API answers that may go into the generated HTML."""
from __future__ import annotations

from urllib.parse import urlsplit


def instagram_url(url: object) -> str:
    """Return `url` if it is an https link to Instagram, else an empty string."""
    text = str(url or "")
    try:
        parts = urlsplit(text)
    except ValueError:
        return ""
    if parts.scheme != "https" or parts.netloc.lower() not in ("instagram.com", "www.instagram.com"):
        return ""
    return text
