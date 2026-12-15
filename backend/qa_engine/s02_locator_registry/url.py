"""https://host/Some/Page/ -> https://host (tests build addresses as BASE_URL + path, so only the site address is kept)."""
from urllib.parse import urlparse


def origin_of(url: str) -> str:
    try:
        u = urlparse(url or "")
        if u.scheme and u.netloc:
            return f"{u.scheme}://{u.netloc}"
    except ValueError:
        pass
    return (url or "").rstrip("/")
