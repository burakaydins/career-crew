"""Fetches a job posting from a web address, using only the standard library.

The address comes from outside, so it must not reach anything private (SSRF): only http and
https on ports 80 and 443, every resolved address has to be public, the connection goes to
the address that was checked (a second DNS answer cannot swap it), and every redirect is
checked again. Proxy environment variables are not used.
"""

from __future__ import annotations

import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
import threading
import time
import zlib
from html import unescape
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlsplit

from app.inputs import MIN_WORDS, InputError

PORTS = (80, 443)
MAX_REDIRECTS = 5
MAX_BYTES = 2 * 1024 * 1024
TIMEOUT = 10.0  # seconds for the whole exchange, redirects included
MAX_TEXT_CHARS = 40_000
SYSTEM_CERTS = "/etc/ssl/cert.pem"
CONTENT_TYPES = ("text/html", "application/xhtml+xml", "text/plain")
PASTE = "İlan metnini kopyalayıp yapıştırın."
_NAT64 = ipaddress.ip_network("64:ff9b::/96")


class FetchError(InputError):
    pass


def is_url(value: str) -> bool:
    return value.strip().lower().startswith(("http://", "https://"))


# ---- where we may connect -------------------------------------------------------

def is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    if ip.version == 6:
        if ip.ipv4_mapped or ip.sixtofour or ip.teredo:  # an IPv4 address in disguise
            return False
        if ip in _NAT64:  # IPv6-only networks reach public IPv4 sites this way
            ip = ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
    return ip.is_global and not (ip.is_multicast or ip.is_reserved)


def _resolve(host: str, port: int) -> list[str]:
    return [info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]


def _connect(address: str, port: int, timeout: float) -> socket.socket:
    return socket.create_connection((address, port), timeout)


def _parse(url: str) -> tuple[str, str, int, str]:
    """(scheme, host, port, path with query) of an address we are willing to open."""
    url = url.strip()
    if any(c.isspace() or ord(c) < 32 for c in url):
        raise FetchError("Adres boşluk ya da geçersiz karakter içeriyor")
    try:
        parts = urlsplit(url)
        port = parts.port
        host = (parts.hostname or "").encode("idna").decode("ascii")
    except (ValueError, UnicodeError) as e:
        raise FetchError("Adres okunamadı") from e
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https") or not host:
        raise FetchError("Yalnızca http:// ve https:// adresleri açılır")
    if parts.username is not None or parts.password is not None:
        raise FetchError("Kullanıcı adı ya da parola içeren adresler açılmaz")
    port = port if port is not None else (443 if scheme == "https" else 80)
    if port not in PORTS:
        raise FetchError("Yalnızca 80 ve 443 numaralı portlar açılır")
    safe = "/:@!$&'()*+,;=-._~%?"
    path = quote(parts.path or "/", safe=safe) + (f"?{quote(parts.query, safe=safe)}" if parts.query else "")
    return scheme, host, port, path


def _checked_addresses(host: str, port: int, resolve) -> list[str]:
    try:
        addresses = resolve(host, port)
    except (OSError, UnicodeError) as e:
        raise FetchError(f"'{host}' adresi bulunamadı") from e
    if not addresses or not all(is_public(a) for a in addresses):
        raise FetchError(f"'{host}' herkese açık bir adres değil, açılmadı")
    return addresses


def _tls_context() -> ssl.SSLContext:
    """Full certificate checking. Some Python installs (python.org on macOS) ship without a list
    of authorities, so the operating system's own list is added where it exists."""
    context = ssl.create_default_context()
    if os.path.isfile(SYSTEM_CERTS):
        context.load_verify_locations(SYSTEM_CERTS)
    return context


class _Pinned(http.client.HTTPConnection):
    """Connects to the given address while Host and the TLS name stay the site's own."""

    def __init__(self, scheme: str, host: str, port: int, address: str, timeout: float, connect) -> None:
        super().__init__(host, port, timeout=timeout)
        self.default_port = 443 if scheme == "https" else 80  # keeps ":443" out of the Host header
        self.scheme, self.address, self.opener = scheme, address, connect

    def connect(self) -> None:
        self.sock = self.opener(self.address, self.port, self.timeout)
        if self.scheme == "https":
            self.sock = _tls_context().wrap_socket(self.sock, server_hostname=self.host)


# ---- the request ----------------------------------------------------------------

def fetch_page(url: str, resolve=_resolve, connect=_connect) -> tuple[str, str]:
    """(content type, decoded text) of the page, after at most MAX_REDIRECTS redirects."""
    deadline = time.monotonic() + TIMEOUT
    for _ in range(MAX_REDIRECTS + 1):
        scheme, host, port, path = _parse(url)
        address = _checked_addresses(host, port, resolve)[0]
        left = deadline - time.monotonic()
        if left <= 0:
            raise FetchError(f"Sayfa {TIMEOUT:.0f} saniyede gelmedi. {PASTE}")
        conn = _Pinned(scheme, host, port, address, left, connect)
        expired = threading.Event()
        watchdog = None
        try:
            conn.connect()
            sock = conn.sock

            def cut() -> None:  # a server sending one byte at a time never trips the socket timeout
                expired.set()
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

            watchdog = threading.Timer(max(0.0, deadline - time.monotonic()), cut)
            watchdog.start()
            conn.request("GET", path, headers={"User-Agent": "career-crew", "Accept": "text/html,text/plain",
                                               "Accept-Encoding": "identity", "Connection": "close"})
            response = conn.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                target = response.headers.get("Location")
                if not target:
                    raise FetchError(f"Sayfa adres vermeden yönlendirdi. {PASTE}")
                url = urljoin(url.strip(), target)
                continue
            if response.status != 200:
                raise FetchError(f"Sayfa açılamadı (HTTP {response.status}). {PASTE}")
            content_type = response.headers.get_content_type()
            if content_type not in CONTENT_TYPES:
                raise FetchError(f"Bu adres bir web sayfası değil ({content_type}). Dosyaysa indirip verin.")
            body = _read_body(response)
            if expired.is_set():
                raise FetchError(f"Sayfa {TIMEOUT:.0f} saniyede gelmedi. {PASTE}")
            return content_type, _decode(body, response.headers.get_content_charset())
        except FetchError:
            raise
        except (OSError, http.client.HTTPException, zlib.error, ValueError) as e:
            if expired.is_set() or isinstance(e, TimeoutError):
                raise FetchError(f"Sayfa {TIMEOUT:.0f} saniyede gelmedi. {PASTE}") from e
            raise FetchError(f"Sayfaya bağlanılamadı ({type(e).__name__}). {PASTE}") from e
        finally:
            if watchdog:
                watchdog.cancel()
            conn.close()
    raise FetchError(f"Sayfa {MAX_REDIRECTS} defadan fazla yönlendirdi. {PASTE}")


def _read_body(response: http.client.HTTPResponse) -> bytes:
    too_big = f"Sayfa {MAX_BYTES // 1024 // 1024} MB sınırından büyük. {PASTE}"
    encoding = (response.headers.get("Content-Encoding") or "identity").lower()
    body = bytearray()
    while chunk := response.read(64 * 1024):
        body += chunk
        if len(body) > MAX_BYTES:
            raise FetchError(too_big)
    if encoding in ("gzip", "deflate"):  # some servers compress although we asked them not to
        unpacker = zlib.decompressobj(wbits=47)
        plain = unpacker.decompress(bytes(body), MAX_BYTES + 1)
        if len(plain) > MAX_BYTES:
            raise FetchError(too_big)
        return plain
    if encoding != "identity":
        raise FetchError(f"Sayfa okunamayan bir sıkıştırmayla geldi ({encoding}). {PASTE}")
    return bytes(body)


def _decode(body: bytes, charset: str | None) -> str:
    if not charset and (m := re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", body[:4096], re.I)):
        charset = m.group(1).decode("ascii")
    try:
        return body.decode(charset or "utf-8", errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


# ---- page to text ---------------------------------------------------------------

class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "template", "svg", "nav", "header", "footer", "aside", "form",
            "button", "select", "iframe"}
    BLOCK = {"p", "div", "br", "section", "article", "main", "ul", "ol", "li", "tr", "table", "h1", "h2",
             "h3", "h4", "h5", "h6"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.all: list[str] = []
        self.main: list[str] = []  # inside <main> or <article>
        self.json_ld: list[str] = []
        self._skip: list[str] = []
        self._main = 0
        self._ld = False

    def _add(self, text: str) -> None:
        self.all.append(text)
        if self._main:
            self.main.append(text)

    def handle_starttag(self, tag, attrs) -> None:
        if tag == "script" and (dict(attrs).get("type") or "").lower() == "application/ld+json":
            self._ld = True
            self.json_ld.append("")
        if tag in self.SKIP:
            self._skip.append(tag)
        if tag in ("main", "article"):
            self._main += 1
        if tag in self.BLOCK and not self._skip:
            self._add("\n- " if tag == "li" else "\n## " if tag in ("h1", "h2", "h3") else "\n")

    def handle_endtag(self, tag) -> None:
        if tag == "script":
            self._ld = False
        if tag in self._skip:
            del self._skip[len(self._skip) - 1 - self._skip[::-1].index(tag):]
        if tag in self.BLOCK and not self._skip:
            self._add("\n")
        if tag in ("main", "article") and self._main:
            self._main -= 1

    def handle_data(self, data) -> None:
        if self._ld:
            self.json_ld[-1] += data
        elif not self._skip:
            self._add(re.sub(r"\s+", " ", data))


def _tidy(parts: list[str]) -> str:
    lines = [line.strip() for line in "".join(parts).splitlines()]
    return "\n".join(line for line in lines if line not in ("", "-", "##"))


def _find_posting(data, depth: int = 0) -> dict | None:
    if depth > 6:
        return None
    if isinstance(data, list):
        return next((found for item in data if (found := _find_posting(item, depth + 1))), None)
    if not isinstance(data, dict):
        return None
    kind = data.get("@type")
    if "JobPosting" in (kind if isinstance(kind, list) else [kind]):
        return data
    return _find_posting(data.get("@graph"), depth + 1)


def _plain(value) -> str:
    """Text of a JSON-LD field that may hold HTML, sometimes escaped a second time."""
    if isinstance(value, list):
        return "\n".join(filter(None, map(_plain, value)))
    if not isinstance(value, str):
        return ""
    if "<" not in value:
        value = unescape(value)
    parser = _Text()
    parser.feed(value)
    parser.close()
    return _tidy(parser.all)


def _name(value) -> str:
    """The name of a company, or the town of a place, however deeply it is wrapped."""
    for _ in range(4):
        if isinstance(value, list):
            value = value[0] if value else None
        elif isinstance(value, dict):
            value = value.get("name") or value.get("addressLocality") or value.get("address")
    return value.strip() if isinstance(value, str) else ""


def _from_json_ld(blocks: list[str]) -> str:
    for block in blocks:
        try:
            posting = _find_posting(json.loads(block, strict=False))
        except (ValueError, RecursionError):
            continue
        if not posting or len(_plain(posting.get("description")).split()) < MIN_WORDS:
            continue
        lines = [f"# {_plain(posting.get('title'))}"]
        for label, value in (("Şirket", _name(posting.get("hiringOrganization"))),
                             ("Konum", _name(posting.get("jobLocation")))):
            if value:
                lines.append(f"{label}: {value}")
        lines.append(_plain(posting.get("description")))
        for field in ("responsibilities", "qualifications", "skills", "experienceRequirements"):
            if extra := _plain(posting.get(field)):
                lines.append(extra)
        return "\n".join(lines)
    return ""


def page_to_text(content_type: str, page: str) -> str:
    """The posting on the page: its structured JobPosting data first, else the readable text."""
    if content_type == "text/plain":
        text = page.strip()
    else:
        parser = _Text()
        parser.feed(page)
        parser.close()
        text = _from_json_ld(parser.json_ld)
        if not text:
            main = _tidy(parser.main)
            text = main if len(main.split()) >= MIN_WORDS else _tidy(parser.all)
    if len(text.split()) < MIN_WORDS:
        raise FetchError(f"Sayfada ilan metni bulunamadı (giriş isteyen ya da JavaScript ile kurulan sayfalar okunamıyor). {PASTE}")
    if len(text) > MAX_TEXT_CHARS:
        raise FetchError(f"Sayfada bir ilandan çok daha fazla metin var. {PASTE}")
    return text + "\n"


def fetch_job(url: str, resolve=_resolve, connect=_connect) -> str:
    return page_to_text(*fetch_page(url, resolve, connect))
