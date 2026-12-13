"""SSRF-guarded fetching for vault link curation.

A student-supplied URL is fetched only when every check passes:

- http/https only, no embedded credentials, default ports only;
- the hostname is not localhost or a private suffix, and *every* address
  it resolves to is a globally routable IP (private, loopback, link-local,
  multicast, reserved, and unspecified addresses are refused);
- the connection is pinned to a validated IP address (with TLS SNI and
  certificate verification against the original hostname), so DNS
  rebinding between validation and connect cannot redirect the fetch to
  an internal address;
- redirects are followed manually (at most ``link_fetch_max_redirects``)
  and every hop is revalidated the same way;
- a short timeout, a hard response-size cap, and an HTML/plain-text
  content-type allowlist bound the cost;
- no cookies or credentials are sent, ever.

Any failure leaves the link explicitly reference-only instead of guessing.
"""

import hashlib
import http.client
import ipaddress
import re
import socket
import ssl
from html.parser import HTMLParser
from typing import Any, Callable, Optional
from urllib.parse import urljoin, urlparse

from app.config import get_settings

MAX_EXTRACTED_CHARS = 20_000
_BLOCKED_SUFFIXES = (".local", ".internal", ".intranet", ".home", ".lan", ".corp")
_ALLOWED_CONTENT_TYPES = ("text/html", "application/xhtml+xml", "text/plain")
_USER_AGENT = "lockedin-link-curator/1.0 (+https://lockedin-khi.vercel.app)"


class LinkFetchError(Exception):
    """Fetch refused or failed; ``reason`` is safe to show the student."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _resolve(hostname: str) -> list[str]:
    infos = socket.getaddrinfo(hostname, None, proto=socket.IPPROTO_TCP)
    addresses: list[str] = []
    for info in infos:
        address = info[4][0]
        if address not in addresses:
            addresses.append(address)
    return addresses


def validate_url(
    url: str, resolver: Callable[[str], list[str]] = _resolve
) -> tuple[Any, list[str]]:
    """Validate one URL hop and return (parsed, validated IP addresses)."""
    parsed = urlparse((url or "").strip())
    if parsed.scheme not in ("http", "https"):
        raise LinkFetchError("Only http and https links can be curated.")
    if parsed.username or parsed.password:
        raise LinkFetchError("Links with embedded credentials cannot be curated.")
    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise LinkFetchError("That link has no host name.")
    if hostname in ("localhost",) or hostname.endswith(_BLOCKED_SUFFIXES):
        raise LinkFetchError("That link points to a private address.")
    default_port = 443 if parsed.scheme == "https" else 80
    try:
        port = parsed.port
    except ValueError as exc:
        raise LinkFetchError("That link has an invalid port.") from exc
    if port is not None and port != default_port:
        raise LinkFetchError("Links on non-standard ports cannot be curated.")

    literal: Optional[ipaddress.IPv4Address | ipaddress.IPv6Address] = None
    try:
        literal = ipaddress.ip_address(hostname)
    except ValueError:
        literal = None
    if literal is not None:
        addresses = [str(literal)]
    else:
        try:
            addresses = resolver(hostname)
        except Exception as exc:  # noqa: BLE001 - DNS failure is a fetch failure
            raise LinkFetchError("That link's host could not be found.") from exc
    if not addresses:
        raise LinkFetchError("That link's host could not be found.")
    for address in addresses:
        ip = ipaddress.ip_address(address)
        # is_global is False for private, loopback, link-local, multicast,
        # reserved, unspecified, and shared address space.
        if not ip.is_global:
            raise LinkFetchError("That link points to a private address.")
    return parsed, addresses


def _fetch_pinned(
    parsed: Any, addresses: list[str], *, timeout: float, max_bytes: int
) -> tuple[int, dict[str, str], bytes]:
    """One HTTP request to a validated IP; TLS verifies the real hostname."""
    hostname = parsed.hostname
    is_https = parsed.scheme == "https"
    port = 443 if is_https else 80
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"
    last_error: Optional[Exception] = None
    for address in addresses:
        connection: Optional[http.client.HTTPConnection] = None
        try:
            if is_https:
                context = ssl.create_default_context()
                raw = socket.create_connection((address, port), timeout=timeout)
                wrapped = context.wrap_socket(raw, server_hostname=hostname)
                connection = http.client.HTTPSConnection(
                    hostname, port, timeout=timeout, context=context
                )
                connection.sock = wrapped
            else:
                connection = http.client.HTTPConnection(address, port, timeout=timeout)
            connection.request(
                "GET",
                path,
                headers={
                    "Host": hostname,
                    "User-Agent": _USER_AGENT,
                    "Accept": "text/html,application/xhtml+xml,text/plain",
                    "Accept-Encoding": "identity",
                    "Connection": "close",
                },
            )
            response = connection.getresponse()
            headers = {k.lower(): v for k, v in response.getheaders()}
            body = response.read(max_bytes + 1)
            if len(body) > max_bytes:
                raise LinkFetchError("That page is too large to curate.")
            return response.status, headers, body
        except LinkFetchError:
            raise
        except Exception as exc:  # noqa: BLE001 - try the next validated IP
            last_error = exc
        finally:
            if connection is not None:
                try:
                    connection.close()
                except Exception:  # noqa: BLE001
                    pass
    raise LinkFetchError("That link could not be fetched.") from last_error


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: list[str] = []
        self.description = ""
        self.parts: list[str] = []
        self._skip_depth = 0
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        if tag in ("script", "style", "noscript", "svg", "iframe"):
            self._skip_depth += 1
        if tag == "title":
            self._in_title = True
        if tag == "meta":
            attr = dict(attrs)
            name = (attr.get("name") or attr.get("property") or "").lower()
            if name in ("description", "og:description") and attr.get("content"):
                self.description = attr["content"].strip()
        if tag in ("p", "div", "section", "article", "li", "h1", "h2", "h3", "br"):
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "noscript", "svg", "iframe") and self._skip_depth:
            self._skip_depth -= 1
        if tag == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        if self._in_title:
            self.title_parts.append(data)
        elif data.strip():
            self.parts.append(data.strip())


def extract_text(body: bytes, content_type: str) -> dict[str, str]:
    charset = "utf-8"
    match = re.search(r"charset=([\w.-]+)", content_type or "")
    if match:
        charset = match.group(1)
    try:
        raw = body.decode(charset, errors="replace")
    except LookupError:
        raw = body.decode("utf-8", errors="replace")
    if "text/plain" in (content_type or ""):
        text = re.sub(r"\n{3,}", "\n\n", raw).strip()
        return {"title": "", "description": "", "text": text[:MAX_EXTRACTED_CHARS]}
    parser = _TextExtractor()
    try:
        parser.feed(raw)
    except Exception:  # noqa: BLE001 - malformed HTML still yields what parsed
        pass
    text = "\n".join(part.strip() for part in parser.parts if part.strip())
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return {
        "title": " ".join("".join(parser.title_parts).split())[:200],
        "description": parser.description[:500],
        "text": text[:MAX_EXTRACTED_CHARS],
    }


def fetch_link(
    url: str,
    *,
    resolver: Callable[[str], list[str]] = _resolve,
    opener: Optional[Callable[..., tuple[int, dict[str, str], bytes]]] = None,
) -> dict[str, Any]:
    """Fetch and extract one link, or raise LinkFetchError.

    ``resolver`` and ``opener`` are injectable for tests; production uses
    DNS resolution plus the pinned-IP fetch above.
    """
    settings = get_settings()
    if not settings.link_fetch_enabled:
        raise LinkFetchError("Link curation is turned off right now.")
    current = (url or "").strip()
    for hop in range(settings.link_fetch_max_redirects + 1):
        parsed, addresses = validate_url(current, resolver=resolver)
        fetch = opener or _fetch_pinned
        status_code, headers, body = fetch(
            parsed,
            addresses,
            timeout=settings.link_fetch_timeout_seconds,
            max_bytes=settings.link_fetch_max_bytes,
        )
        if status_code in (301, 302, 303, 307, 308):
            location = headers.get("location") or ""
            if not location or hop == settings.link_fetch_max_redirects:
                raise LinkFetchError("That link redirects too many times.")
            current = urljoin(current, location)
            continue
        if status_code != 200:
            raise LinkFetchError(f"That link returned HTTP {status_code}.")
        content_type = (headers.get("content-type") or "").lower()
        if not any(content_type.startswith(allowed) for allowed in _ALLOWED_CONTENT_TYPES):
            raise LinkFetchError("Only web pages and plain text can be curated.")
        extracted = extract_text(body, content_type)
        if len(extracted["text"]) < 40 and not extracted["description"]:
            raise LinkFetchError("That page had no readable text to curate.")
        summary_source = extracted["description"] or extracted["text"]
        summary = " ".join(summary_source.split())[:600]
        return {
            "finalUrl": current,
            "title": extracted["title"],
            "description": extracted["description"],
            "text": extracted["text"],
            "summary": summary,
            "contentHash": hashlib.sha256(extracted["text"].encode("utf-8")).hexdigest(),
        }
    raise LinkFetchError("That link redirects too many times.")
