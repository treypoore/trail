"""SSRF-safe URL fetching (SECURITY §3). Every rule here has a test in tests/unit/test_fetch.py.

1. Only ``http``/``https``; no userinfo; only ports 80 and 443.
2. DNS is resolved **before** connecting (injectable resolver), and **every** resolved address
   must be globally routable. IPv4-mapped IPv6 is unwrapped first; 6to4 and Teredo are refused.
3. The request goes to the **resolved IP literal**, with the original ``Host`` header and, for
   HTTPS, ``sni_hostname`` set to the hostname, so the certificate is still verified against the
   hostname and a DNS rebind between check and connect cannot redirect the connection.
4. Redirects are never followed automatically: at most 3 hops, each re-checked by rules 1-3.
5. Timeouts: 5 s connect, 15 s total. Body streamed and aborted above 5 MB. Content type must be
   ``text/html``, ``application/xhtml+xml`` or ``text/plain``.
6. User-Agent ``TrailBot/1.0 (+<FETCH_BOT_URL>)``. 429/503 fail as ``fetch_blocked``.
7. Callers only ever see :class:`FetchError` ``code`` values, never fetched bytes or error bodies.

Proxies from the environment are ignored (``trust_env=False``): a proxy would defeat rule 3.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx

USER_AGENT = "TrailBot/1.0"
DEFAULT_BOT_URL = "https://trail.invalid/bot"
ALLOWED_SCHEMES = frozenset({"http", "https"})
ALLOWED_PORTS = frozenset({80, 443})
DEFAULT_PORTS = {"http": 80, "https": 443}
MAX_REDIRECTS = 3
MAX_BYTES = 5 * 1024 * 1024
CONNECT_TIMEOUT_S = 5.0
TOTAL_TIMEOUT_S = 15.0
ALLOWED_CONTENT_TYPES = frozenset({"text/html", "application/xhtml+xml", "text/plain"})
REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})

FETCH_BLOCKED = "fetch_blocked"
FETCH_FAILED = "fetch_failed"
UNSUPPORTED_CONTENT = "unsupported_content"
TOO_LARGE = "too_large"

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address
Resolver = Callable[[str, int], Awaitable[list[str]]]


class FetchError(Exception):
    """A fetch that did not produce a usable document.

    ``code`` is the machine code stored on the source; ``reason`` is for server logs only.
    ``retryable`` marks transient failures (timeouts, connection errors, 5xx).
    """

    def __init__(self, code: str, reason: str, *, retryable: bool = False) -> None:
        super().__init__(f"{code}: {reason}")
        self.code = code
        self.reason = reason
        self.retryable = retryable


def _blocked(reason: str) -> FetchError:
    return FetchError(FETCH_BLOCKED, reason)


@dataclass(frozen=True, slots=True)
class Target:
    scheme: str
    host: str  # lower-case hostname or IP literal (no brackets)
    port: int
    request_target: str  # path + query

    @property
    def host_header(self) -> str:
        host = f"[{self.host}]" if ":" in self.host else self.host
        return host if self.port == DEFAULT_PORTS[self.scheme] else f"{host}:{self.port}"


@dataclass(frozen=True, slots=True)
class FetchResult:
    url: str  # the final URL after redirects (hostname form, not the IP)
    status_code: int
    content_type: str
    charset: str | None
    body: bytes

    def text(self) -> str:
        try:
            return self.body.decode(self.charset or "utf-8", errors="replace")
        except LookupError:  # unknown charset label
            return self.body.decode("utf-8", errors="replace")


# ------------------------------------------------------------------------------- rule checks
def validate_url(url: str) -> Target:
    """Rule 1. Raises ``FetchError(fetch_blocked)`` for anything but http(s) on 80/443."""
    try:
        parts = urlsplit(url.strip())
        port = parts.port
    except ValueError as exc:
        raise _blocked("unparseable URL") from exc
    scheme = parts.scheme.lower()
    if scheme not in ALLOWED_SCHEMES:
        raise _blocked(f"scheme not allowed: {scheme!r}")
    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        raise _blocked("userinfo in URL")
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        raise _blocked("no host")
    port = port if port is not None else DEFAULT_PORTS[scheme]
    if port not in ALLOWED_PORTS:
        raise _blocked(f"port not allowed: {port}")
    request_target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    return Target(scheme=scheme, host=host, port=port, request_target=request_target)


def is_public_ip(ip: IPAddress) -> bool:
    """Rule 2: only globally routable unicast addresses."""
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return is_public_ip(ip.ipv4_mapped)
        if ip.sixtofour is not None or ip.teredo is not None:
            return False  # tunnelled IPv4; refuse rather than reason about the embedded address
        if ip.scope_id:
            return False
    return bool(
        ip.is_global
        and not (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or ip.is_unspecified
        )
    )


def _parse_ip(value: str) -> IPAddress | None:
    try:
        return ipaddress.ip_address(value)
    except ValueError:
        return None


async def system_resolver(host: str, port: int) -> list[str]:
    loop = asyncio.get_running_loop()
    infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(str(info[4][0]) for info in infos))


async def resolve_public_ip(target: Target, resolver: Resolver) -> IPAddress:
    """Rule 2: resolve, and require that EVERY address is public. Returns the one to use."""
    literal = _parse_ip(target.host)
    if literal is not None:
        addresses: list[IPAddress] = [literal]
    else:
        try:
            raw = await resolver(target.host, target.port)
        except (OSError, UnicodeError) as exc:
            raise FetchError(FETCH_FAILED, f"DNS lookup failed: {type(exc).__name__}") from exc
        parsed = [_parse_ip(a.split("%", 1)[0]) for a in raw]
        if not parsed:
            raise FetchError(FETCH_FAILED, "DNS returned no addresses")
        if any(a is None for a in parsed):
            raise _blocked("resolver returned a non-IP value")
        addresses = [a for a in parsed if a is not None]
    for address in addresses:
        if not is_public_ip(address):
            raise _blocked(f"non-public address {address}")
    return addresses[0]


def user_agent(bot_url: str) -> str:
    return f"{USER_AGENT} (+{bot_url})" if bot_url else USER_AGENT


def build_pinned_request(
    client: httpx.AsyncClient, target: Target, ip: IPAddress, *, bot_url: str = DEFAULT_BOT_URL
) -> httpx.Request:
    """Rule 3: a GET to the IP literal with the original Host header and SNI."""
    ip_host = f"[{ip}]" if isinstance(ip, ipaddress.IPv6Address) else str(ip)
    url = f"{target.scheme}://{ip_host}:{target.port}{target.request_target}"
    extensions = {"sni_hostname": target.host} if target.scheme == "https" else {}
    return client.build_request(
        "GET",
        url,
        headers={
            "Host": target.host_header,
            "User-Agent": user_agent(bot_url),
            "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9",
        },
        extensions=extensions,
    )


def _content_type(response: httpx.Response) -> tuple[str, str | None]:
    raw = response.headers.get("content-type", "")
    mime, _, params = raw.partition(";")
    charset = None
    for param in params.split(";"):
        key, _, value = param.strip().partition("=")
        if key.lower() == "charset" and value:
            charset = value.strip().strip('"')
    return mime.strip().lower(), charset


async def _read_capped(response: httpx.Response, max_bytes: int) -> bytes:
    declared = response.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > max_bytes:
        raise FetchError(TOO_LARGE, f"content-length {declared} over cap")
    chunks: list[bytes] = []
    total = 0
    async for chunk in response.aiter_bytes():
        total += len(chunk)
        if total > max_bytes:
            raise FetchError(TOO_LARGE, "body over cap")
        chunks.append(chunk)
    return b"".join(chunks)


# ------------------------------------------------------------------------------------- fetch
async def fetch_url(
    url: str,
    *,
    resolver: Resolver = system_resolver,
    transport: httpx.AsyncBaseTransport | None = None,
    max_bytes: int = MAX_BYTES,
    total_timeout_s: float = TOTAL_TIMEOUT_S,
    bot_url: str = DEFAULT_BOT_URL,
) -> FetchResult:
    """Fetch ``url`` under every SECURITY §3 rule. Raises :class:`FetchError` on any failure."""
    try:
        async with asyncio.timeout(total_timeout_s):
            return await _fetch(
                url, resolver=resolver, transport=transport, max_bytes=max_bytes, bot_url=bot_url
            )
    except TimeoutError as exc:
        raise FetchError(FETCH_FAILED, "timed out", retryable=True) from exc


async def _fetch(
    url: str,
    *,
    resolver: Resolver,
    transport: httpx.AsyncBaseTransport | None,
    max_bytes: int,
    bot_url: str,
) -> FetchResult:
    timeout = httpx.Timeout(TOTAL_TIMEOUT_S, connect=CONNECT_TIMEOUT_S)
    async with httpx.AsyncClient(
        transport=transport, timeout=timeout, follow_redirects=False, trust_env=False
    ) as client:
        current = url
        for _hop in range(MAX_REDIRECTS + 1):
            target = validate_url(current)
            ip = await resolve_public_ip(target, resolver)
            request = build_pinned_request(client, target, ip, bot_url=bot_url)
            try:
                response = await client.send(request, stream=True)
            except httpx.HTTPError as exc:
                raise FetchError(
                    FETCH_FAILED, f"transport error: {type(exc).__name__}", retryable=True
                ) from exc
            try:
                status = response.status_code
                if status in REDIRECT_STATUSES:
                    location = response.headers.get("location")
                    if not location:
                        raise FetchError(FETCH_FAILED, f"redirect {status} without Location")
                    current = urljoin(current, location)
                    continue
                if status in (429, 503):
                    raise _blocked(f"site refused the request ({status})")
                if status >= 500:
                    raise FetchError(FETCH_FAILED, f"upstream status {status}", retryable=True)
                if status >= 400:
                    raise FetchError(FETCH_FAILED, f"upstream status {status}")
                mime, charset = _content_type(response)
                if mime not in ALLOWED_CONTENT_TYPES:
                    raise FetchError(UNSUPPORTED_CONTENT, f"content type {mime!r}")
                try:
                    body = await _read_capped(response, max_bytes)
                except httpx.HTTPError as exc:
                    raise FetchError(
                        FETCH_FAILED, f"read error: {type(exc).__name__}", retryable=True
                    ) from exc
                return FetchResult(
                    url=current,
                    status_code=status,
                    content_type=mime,
                    charset=charset,
                    body=body,
                )
            finally:
                await response.aclose()
        raise _blocked(f"more than {MAX_REDIRECTS} redirects")
