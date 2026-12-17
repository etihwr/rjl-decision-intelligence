"""Re-check external sources: fetch a registered public URL and confirm the claim's excerpt is still there.

RJL-owned replacement for upstream's verify step. Security rule: a re-check opens only https URLs on public hosts.
It refuses file://, http://, any other scheme, bare local paths, localhost, and any host that resolves to a
private, loopback, link-local, multicast or reserved address. Redirects are not followed blindly: each hop is
checked by the same rule. Client documents are never fetched; they are checked against their registered SHA-256.
"""
import ipaddress
import re
import socket
import urllib.parse
import urllib.request

MAX_BYTES = 2_000_000
TIMEOUT = 15


class RecheckRefused(ValueError):
    pass


def _resolve(host):
    return {ai[4][0] for ai in socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)}


def assert_public_https(url, resolve=_resolve):
    """Raise RecheckRefused unless url is https on a public host. `resolve` is injectable for offline tests."""
    if not isinstance(url, str) or not url.strip():
        raise RecheckRefused("no URL")
    u = urllib.parse.urlsplit(url.strip())
    if u.scheme.lower() != "https":
        raise RecheckRefused(f"only https URLs are re-checked, not {u.scheme or 'a local path'!r}")
    host = (u.hostname or "").rstrip(".").lower()
    if not host or u.username or u.password:
        raise RecheckRefused("URL needs a host and no credentials")
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".lan", ".home")):
        raise RecheckRefused(f"local host {host!r} refused")
    try:
        addrs = {host} if ipaddress.ip_address(host) else set()
    except ValueError:
        try:
            addrs = resolve(host)
        except OSError as e:
            raise RecheckRefused(f"cannot resolve {host}: {e}") from None
    if not addrs:
        raise RecheckRefused(f"{host} does not resolve")
    for a in addrs:
        ip = ipaddress.ip_address(a.split("%")[0])
        if not ip.is_global or ip.is_multicast or ip.is_reserved:
            raise RecheckRefused(f"{host} resolves to a non-public address {ip}")
    return url


class _CheckedRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        assert_public_https(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_text(url):
    assert_public_https(url)
    # an opener with https only: no file, ftp, data or plain http handlers at all
    opener = urllib.request.OpenerDirector()
    for h in (urllib.request.ProxyHandler(), urllib.request.HTTPSHandler(), _CheckedRedirect(),
              urllib.request.HTTPDefaultErrorHandler(), urllib.request.HTTPErrorProcessor()):
        opener.add_handler(h)
    req = urllib.request.Request(url, headers={"User-Agent": "rjl-di-recheck/0.1"})
    with opener.open(req, timeout=TIMEOUT) as r:
        assert_public_https(r.geturl())
        data = r.read(MAX_BYTES + 1)[:MAX_BYTES]
        charset = r.headers.get_content_charset() or "utf-8"
    text = data.decode(charset, "replace")
    return re.sub(r"<[^>]+>", " ", text)


def recheck(spec, fetch=fetch_text):
    """For every claim whose source has a URL: is the excerpt still on the page? Returns rows; never raises for one source."""
    sources = {s["id"]: s for s in spec["sources"]}
    rows = []
    for c in spec["claims"]:
        s = sources.get(c.get("source_id"))
        if not s or not s.get("url") or not c.get("excerpt"):
            continue
        try:
            page = re.sub(r"\s+", " ", fetch(s["url"]))
            found = re.sub(r"\s+", " ", c["excerpt"]).strip() in page
            rows.append({"claim": c["id"], "source": s["id"], "url": s["url"], "result": "found" if found else "not found"})
        except RecheckRefused as e:
            rows.append({"claim": c["id"], "source": s["id"], "url": s["url"], "result": f"refused: {e}"})
        except Exception as e:  # network errors are reported, not fatal
            rows.append({"claim": c["id"], "source": s["id"], "url": s["url"], "result": f"error: {type(e).__name__}"})
    return rows
