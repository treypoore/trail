"""pipeline/fetch.py: every SECURITY §3 rule, the AC2.3 targets, and DNS rebinding.

No test touches the network: a fake resolver stands in for DNS and an ``httpx.MockTransport``
records every request that would have left the process. Blocked targets assert that the
transport saw **zero** requests (and, for the default transport, that ``AsyncClient.send`` was
never called).
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field

import httpx
import pytest

from trail.pipeline import fetch as fetch_mod
from trail.pipeline.fetch import (
    FETCH_BLOCKED,
    FETCH_FAILED,
    TOO_LARGE,
    UNSUPPORTED_CONTENT,
    FetchError,
    fetch_url,
    is_public_ip,
)

PUBLIC = "93.184.216.34"
PUBLIC_2 = "93.184.216.35"
HTML = b"<html><body><p>hello</p></body></html>"


@dataclass
class FakeDNS:
    table: dict[str, list[list[str]]] = field(default_factory=dict)
    calls: list[str] = field(default_factory=list)

    def add(self, host: str, *answers: list[str]) -> None:
        self.table[host] = list(answers)

    async def __call__(self, host: str, port: int) -> list[str]:
        self.calls.append(host)
        answers = self.table[host]
        return answers.pop(0) if len(answers) > 1 else answers[0]


@dataclass
class Recorder:
    handler: Callable[[httpx.Request], httpx.Response]
    requests: list[httpx.Request] = field(default_factory=list)

    def transport(self) -> httpx.MockTransport:
        def _handle(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            return self.handler(request)

        return httpx.MockTransport(_handle)


def ok_html(_request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, content=HTML)


@pytest.fixture
def dns() -> FakeDNS:
    d = FakeDNS()
    d.add("example.com", [PUBLIC])
    return d


async def _blocked(url: str, dns: FakeDNS, recorder: Recorder | None = None) -> FetchError:
    recorder = recorder or Recorder(ok_html)
    with pytest.raises(FetchError) as err:
        await fetch_url(url, resolver=dns, transport=recorder.transport())
    assert recorder.requests == [], "a blocked URL must never produce a request"
    return err.value


# ------------------------------------------------------------------------------ happy path
async def test_fetches_through_the_pinned_ip(dns: FakeDNS) -> None:
    rec = Recorder(ok_html)
    result = await fetch_url("https://example.com/a/b?q=1", resolver=dns, transport=rec.transport())
    assert result.body == HTML
    assert result.content_type == "text/html"
    assert result.charset == "utf-8"
    assert result.url == "https://example.com/a/b?q=1"
    [req] = rec.requests
    assert req.url.host == PUBLIC  # rule 3: connect to the resolved IP literal...
    assert req.url.port in (None, 443)  # httpx normalizes the default port away
    assert req.url.raw_path == b"/a/b?q=1"
    assert req.headers["host"] == "example.com"  # ...with the original Host header
    assert req.extensions["sni_hostname"] == "example.com"  # ...and SNI for cert checks
    assert req.headers["user-agent"].startswith("TrailBot/1.0")


async def test_http_has_no_sni_and_ipv6_is_bracketed(dns: FakeDNS) -> None:
    dns.add("v6.example.com", ["2606:2800:220:1:248:1893:25c8:1946"])
    rec = Recorder(ok_html)
    await fetch_url("http://v6.example.com/", resolver=dns, transport=rec.transport())
    [req] = rec.requests
    assert req.url.host == "2606:2800:220:1:248:1893:25c8:1946"
    assert "sni_hostname" not in req.extensions
    assert req.headers["host"] == "v6.example.com"


def test_user_agent_carries_bot_url() -> None:
    assert fetch_mod.user_agent("https://x.example/bot") == "TrailBot/1.0 (+https://x.example/bot)"


# ------------------------------------------------------------------------ rule 1: URL shape
@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.com/x",
        "gopher://example.com/",
        "javascript:alert(1)",
        "data:text/html,hi",
        "https://user:pass@example.com/",
        "https://user@example.com/",
        "http://example.com:8000/",
        "https://example.com:8443/",
        "http://example.com:22/",
        "https:///nohost",
    ],
)
async def test_rule1_scheme_userinfo_port(url: str, dns: FakeDNS) -> None:
    err = await _blocked(url, dns)
    assert err.code == FETCH_BLOCKED
    assert dns.calls == []  # rejected before DNS


async def test_rule1_explicit_default_ports_allowed(dns: FakeDNS) -> None:
    for url in ("http://example.com:80/", "https://example.com:443/", "http://example.com:443/"):
        await fetch_url(url, resolver=dns, transport=Recorder(ok_html).transport())


# ------------------------------------------------------------------- rule 2: resolved IPs
@pytest.mark.parametrize(
    "ip",
    [
        "127.0.0.1",
        "10.0.0.1",
        "172.16.5.4",
        "192.168.1.1",
        "169.254.169.254",  # cloud metadata
        "169.254.170.2",  # ECS task metadata
        "100.64.0.1",  # carrier-grade NAT
        "0.0.0.0",
        "224.0.0.1",
        "240.0.0.1",
        "255.255.255.255",
        "::1",
        "::",
        "fe80::1",
        "fd00::1",  # ULA
        "ff02::1",
        "::ffff:127.0.0.1",  # IPv4-mapped loopback
        "::ffff:169.254.169.254",
        "::ffff:10.0.0.1",
        "2002:7f00:1::1",  # 6to4 wrapping 127.0.0.1
        "2001:0:4136:e378:8000:63bf:3fff:fdd2",  # Teredo
        "64:ff9b::7f00:1",  # NAT64 of 127.0.0.1
    ],
)
async def test_rule2_non_public_addresses_blocked(ip: str, dns: FakeDNS) -> None:
    dns.add("evil.example", [ip])
    err = await _blocked("https://evil.example/", dns)
    assert err.code == FETCH_BLOCKED


@pytest.mark.parametrize("ip", [PUBLIC, "8.8.8.8", "2606:4700:4700::1111"])
def test_public_addresses_allowed(ip: str) -> None:
    import ipaddress

    assert is_public_ip(ipaddress.ip_address(ip))


async def test_rule2_any_private_answer_blocks(dns: FakeDNS) -> None:
    dns.add("mixed.example", [PUBLIC, "10.0.0.7"])
    err = await _blocked("https://mixed.example/", dns)
    assert err.code == FETCH_BLOCKED


async def test_rule2_ip_literal_hosts_checked_without_dns(dns: FakeDNS) -> None:
    for url in ("http://127.0.0.1/", "http://[::1]/", "http://[::ffff:7f00:1]/"):
        await _blocked(url, dns)
    assert dns.calls == []


async def test_dns_failure_is_fetch_failed() -> None:
    async def broken(host: str, port: int) -> list[str]:
        raise OSError("nxdomain")

    rec = Recorder(ok_html)
    with pytest.raises(FetchError) as err:
        await fetch_url("https://nope.example/", resolver=broken, transport=rec.transport())
    assert err.value.code == FETCH_FAILED
    assert rec.requests == []


# ---------------------------------------------------------------- AC2.3 named targets
async def test_ac23_metadata_endpoint(dns: FakeDNS) -> None:
    assert (await _blocked("http://169.254.169.254/latest/meta-data/", dns)).code == FETCH_BLOCKED


async def test_ac23_localhost_8000(dns: FakeDNS) -> None:
    assert (await _blocked("http://localhost:8000", dns)).code == FETCH_BLOCKED


async def test_ac23_localhost_default_port_with_real_resolver() -> None:
    # The system resolver maps localhost to loopback locally, without network access.
    rec = Recorder(ok_html)
    with pytest.raises(FetchError) as err:
        await fetch_url("http://localhost/", transport=rec.transport())
    assert err.value.code == FETCH_BLOCKED
    assert rec.requests == []


async def test_ac23_private_10(dns: FakeDNS) -> None:
    assert (await _blocked("http://10.0.0.1", dns)).code == FETCH_BLOCKED


async def test_ac23_file_scheme(dns: FakeDNS) -> None:
    assert (await _blocked("file:///etc/passwd", dns)).code == FETCH_BLOCKED


async def test_ac23_redirect_to_private_chain(dns: FakeDNS) -> None:
    dns.add("hop.example", [PUBLIC_2])

    def handler(request: httpx.Request) -> httpx.Response:
        if request.headers["host"] == "example.com":
            return httpx.Response(302, headers={"location": "https://hop.example/next"})
        return httpx.Response(301, headers={"location": "http://169.254.169.254/latest/"})

    rec = Recorder(handler)
    with pytest.raises(FetchError) as err:
        await fetch_url("https://example.com/start", resolver=dns, transport=rec.transport())
    assert err.value.code == FETCH_BLOCKED
    # Two public hops were requested; the private target never was.
    assert [r.url.host for r in rec.requests] == [PUBLIC, PUBLIC_2]


async def test_blocked_targets_never_reach_the_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Default transport (real sockets): AsyncClient.send must never be called."""
    sent: list[httpx.Request] = []

    async def guard(self: httpx.AsyncClient, request: httpx.Request, **kw: object) -> None:
        sent.append(request)
        raise AssertionError("network send attempted")

    monkeypatch.setattr(httpx.AsyncClient, "send", guard)
    for url in (
        "http://169.254.169.254/latest/meta-data/",
        "http://localhost:8000",
        "http://localhost/",
        "http://10.0.0.1",
        "file:///etc/passwd",
        "http://[::1]/",
    ):
        with pytest.raises(FetchError) as err:
            await fetch_url(url)
        assert err.value.code == FETCH_BLOCKED, url
    assert sent == []


# ------------------------------------------------------------------ rule 3: DNS rebinding
async def test_dns_rebinding_connects_to_the_checked_ip(dns: FakeDNS) -> None:
    # First answer public, later answers private: the request still goes to the checked IP.
    dns.add("rebind.example", [PUBLIC], ["127.0.0.1"])
    rec = Recorder(ok_html)
    await fetch_url("https://rebind.example/", resolver=dns, transport=rec.transport())
    assert dns.calls == ["rebind.example"]  # resolved exactly once per hop
    [req] = rec.requests
    assert req.url.host == PUBLIC
    assert req.headers["host"] == "rebind.example"


async def test_dns_rebinding_on_redirect_is_rechecked(dns: FakeDNS) -> None:
    dns.add("rebind.example", [PUBLIC], ["127.0.0.1"])

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "/again"})

    rec = Recorder(handler)
    with pytest.raises(FetchError) as err:
        await fetch_url("https://rebind.example/", resolver=dns, transport=rec.transport())
    assert err.value.code == FETCH_BLOCKED
    assert len(rec.requests) == 1


# ------------------------------------------------------------------------ rule 4: redirects
async def test_relative_redirect_followed(dns: FakeDNS) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/old":
            return httpx.Response(301, headers={"location": "/new"})
        return ok_html(request)

    rec = Recorder(handler)
    result = await fetch_url("https://example.com/old", resolver=dns, transport=rec.transport())
    assert result.url == "https://example.com/new"
    assert [r.url.path for r in rec.requests] == ["/old", "/new"]


async def test_three_redirects_ok_fourth_blocked(dns: FakeDNS) -> None:
    def chain(limit: int) -> Callable[[httpx.Request], httpx.Response]:
        def handler(request: httpx.Request) -> httpx.Response:
            n = int(request.url.path.strip("/") or 0)
            if n < limit:
                return httpx.Response(302, headers={"location": f"/{n + 1}"})
            return ok_html(request)

        return handler

    await fetch_url("https://example.com/0", resolver=dns, transport=Recorder(chain(3)).transport())
    rec = Recorder(chain(4))
    with pytest.raises(FetchError) as err:
        await fetch_url("https://example.com/0", resolver=dns, transport=rec.transport())
    assert err.value.code == FETCH_BLOCKED
    assert len(rec.requests) == 4  # the original + 3 redirects; the 4th hop is not requested


@pytest.mark.parametrize(
    "location",
    [
        "file:///etc/passwd",
        "http://example.com:8080/",
        "https://u:p@example.com/",
        "http://10.1.1.1/",
    ],
)
async def test_every_hop_rechecks_rule1_and_rule2(dns: FakeDNS, location: str) -> None:
    rec = Recorder(lambda r: httpx.Response(302, headers={"location": location}))
    with pytest.raises(FetchError) as err:
        await fetch_url("https://example.com/", resolver=dns, transport=rec.transport())
    assert err.value.code == FETCH_BLOCKED
    assert len(rec.requests) == 1


async def test_redirect_without_location(dns: FakeDNS) -> None:
    rec = Recorder(lambda r: httpx.Response(302))
    with pytest.raises(FetchError) as err:
        await fetch_url("https://example.com/", resolver=dns, transport=rec.transport())
    assert err.value.code == FETCH_FAILED


# ------------------------------------------------------- rule 5: content type, size, time
@pytest.mark.parametrize(
    "ctype", ["text/html", "application/xhtml+xml", "text/plain; charset=latin-1", "TEXT/HTML"]
)
async def test_allowed_content_types(dns: FakeDNS, ctype: str) -> None:
    rec = Recorder(lambda r: httpx.Response(200, headers={"content-type": ctype}, content=b"x"))
    await fetch_url("https://example.com/", resolver=dns, transport=rec.transport())


@pytest.mark.parametrize(
    "ctype", ["application/pdf", "image/png", "application/json", "application/octet-stream", ""]
)
async def test_disallowed_content_types(dns: FakeDNS, ctype: str) -> None:
    headers = {"content-type": ctype} if ctype else {}
    rec = Recorder(lambda r: httpx.Response(200, headers=headers, content=b"x"))
    with pytest.raises(FetchError) as err:
        await fetch_url("https://example.com/", resolver=dns, transport=rec.transport())
    assert err.value.code == UNSUPPORTED_CONTENT


async def test_declared_content_length_over_cap(dns: FakeDNS) -> None:
    rec = Recorder(
        lambda r: httpx.Response(
            200, headers={"content-type": "text/html", "content-length": "6000000"}, content=b"x"
        )
    )
    with pytest.raises(FetchError) as err:
        await fetch_url("https://example.com/", resolver=dns, transport=rec.transport())
    assert err.value.code == TOO_LARGE


async def test_streamed_body_over_cap_aborts(dns: FakeDNS) -> None:
    async def body() -> object:
        for _ in range(100):
            yield b"x" * 1024

    rec = Recorder(
        lambda r: httpx.Response(200, headers={"content-type": "text/html"}, content=body())
    )
    with pytest.raises(FetchError) as err:
        await fetch_url(
            "https://example.com/", resolver=dns, transport=rec.transport(), max_bytes=10 * 1024
        )
    assert err.value.code == TOO_LARGE


def test_limits_match_security_spec() -> None:
    assert fetch_mod.MAX_BYTES == 5 * 1024 * 1024
    assert fetch_mod.CONNECT_TIMEOUT_S == 5
    assert fetch_mod.TOTAL_TIMEOUT_S == 15
    assert fetch_mod.MAX_REDIRECTS == 3


async def test_total_timeout(dns: FakeDNS) -> None:
    async def slow(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(5)
        return ok_html(request)

    with pytest.raises(FetchError) as err:
        await fetch_url(
            "https://example.com/",
            resolver=dns,
            transport=httpx.MockTransport(slow),
            total_timeout_s=0.05,
        )
    assert err.value.code == FETCH_FAILED
    assert err.value.retryable


# ------------------------------------------------------------- rule 6: status handling
@pytest.mark.parametrize(
    ("status", "code", "retryable"),
    [
        (429, FETCH_BLOCKED, False),
        (503, FETCH_BLOCKED, False),
        (404, FETCH_FAILED, False),
        (403, FETCH_FAILED, False),
        (500, FETCH_FAILED, True),
        (502, FETCH_FAILED, True),
    ],
)
async def test_status_codes(dns: FakeDNS, status: int, code: str, retryable: bool) -> None:
    rec = Recorder(lambda r: httpx.Response(status, text="secret upstream body"))
    with pytest.raises(FetchError) as err:
        await fetch_url("https://example.com/", resolver=dns, transport=rec.transport())
    assert err.value.code == code
    assert err.value.retryable is retryable
    assert "secret upstream body" not in str(err.value)  # rule 7


async def test_transport_error_is_retryable(dns: FakeDNS) -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(FetchError) as err:
        await fetch_url("https://example.com/", resolver=dns, transport=httpx.MockTransport(boom))
    assert err.value.code == FETCH_FAILED
    assert err.value.retryable
