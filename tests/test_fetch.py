"""Fetching a posting by address, and refusing addresses that lead somewhere private.
No real network: names are resolved by a fake resolver and connections go to a local server."""

import gzip
import socket
import ssl
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from app import cli, fetch
from app.providers.mock import MockProvider
from app.web import server
from conftest import ROOT

PUBLIC = "93.184.216.34"
BODY = " ".join(["Python ve Django bilen bir geliştirici arıyoruz."] * 5)
POSTING = f"""<html><head><script type="application/ld+json">
{{"@context": "https://schema.org", "@graph": [{{"@type": "JobPosting", "title": "Backend Developer",
"hiringOrganization": {{"name": "Hayali Teknoloji"}},
"jobLocation": {{"address": {{"addressLocality": "İstanbul"}}}},
"description": "&lt;p&gt;{BODY}&lt;/p&gt;&lt;ul&gt;&lt;li&gt;Docker&lt;/li&gt;&lt;/ul&gt;"}}]}}
</script></head><body><nav>Giriş yap</nav><p>başka yazı</p></body></html>"""
PLAIN = (f"<html><body><header>Menü</header><main><h1>Backend Developer</h1><p>{BODY}</p><ul><li>Docker</li></ul></main>"
         "<footer>Çerezler</footer><script>var x = 'gizli'</script></body></html>")


class Site(BaseHTTPRequestHandler):
    pages: dict = {}
    seen: list = []

    def do_GET(self):
        type(self).seen.append((self.path, self.headers["Host"]))
        status, headers, body = self.pages.get(self.path, (404, {}, b""))
        if callable(body):
            return body(self)
        self.send_response(status)
        for k, v in {"Content-Type": "text/html; charset=utf-8", **headers}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def site():
    Site.pages, Site.seen = {}, []
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    connected = []

    def connect(address, port, timeout):
        connected.append((address, port))
        return socket.create_connection(("127.0.0.1", httpd.server_port), timeout)

    Site.connected = connected
    Site.net = {"resolve": lambda host, port: [PUBLIC], "connect": connect}
    yield Site
    httpd.shutdown()
    httpd.server_close()


def page(text, status=200, **headers):
    return status, {k.replace("_", "-"): v for k, v in headers.items()}, text.encode() if isinstance(text, str) else text


@pytest.mark.parametrize("address", [
    "127.0.0.1", "0.0.0.0", "10.1.2.3", "172.16.0.1", "192.168.1.1", "169.254.169.254", "100.64.0.1",
    "224.0.0.1", "255.255.255.255", "::1", "::", "fe80::1%en0", "fc00::1", "ff02::1",
    "::ffff:127.0.0.1", "::ffff:93.184.216.34", "2002:7f00:1::", "64:ff9b::7f00:1",
])
def test_private_addresses_are_not_public(address):
    assert not fetch.is_public(address)


@pytest.mark.parametrize("address", [PUBLIC, "8.8.8.8", "2606:4700:4700::1111", "64:ff9b::5db8:d822"])
def test_public_addresses(address):
    assert fetch.is_public(address)


@pytest.mark.parametrize("url", [
    "file:///etc/passwd", "ftp://example.com/", "gopher://example.com/", "http://", "http://user:pw@example.com/",
    "http://example.com:8765/", "http://example.com:0/", "http://exa mple.com/", "http://example.com/a\r\nHost: x",
])
def test_addresses_we_never_open(url, site):
    with pytest.raises(fetch.FetchError):
        fetch.fetch_job(url, **site.net)
    assert site.connected == []


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/", "http://2130706433/", "http://0x7f.0.0.1/", "http://[::1]/", "http://localhost/",
    "http://169.254.169.254/latest/meta-data/", "http://[::ffff:127.0.0.1]/",
])
def test_local_targets_are_refused_with_the_real_resolver(url, site):
    with pytest.raises(fetch.FetchError):
        fetch.fetch_job(url, connect=site.net["connect"])
    assert site.connected == []


def test_one_private_answer_among_public_ones_is_enough_to_refuse(site):
    with pytest.raises(fetch.FetchError, match="herkese açık"):
        fetch.fetch_job("http://ilan.example/", resolve=lambda h, p: [PUBLIC, "10.0.0.5"], connect=site.net["connect"])
    assert site.connected == []


def test_connects_to_the_checked_address_and_keeps_the_host_name(site):
    site.pages["/ilan?id=1&q=%C5%9F"] = page(PLAIN)
    answers = iter([[PUBLIC], ["127.0.0.1"]])  # a rebinding name: a second lookup would be private
    fetch.fetch_job("http://ilan.example/ilan?id=1&q=ş", resolve=lambda h, p: next(answers), connect=site.net["connect"])
    assert site.connected == [(PUBLIC, 80)]
    assert site.seen == [("/ilan?id=1&q=%C5%9F", "ilan.example")]


def test_https_uses_the_site_name_for_the_certificate(site, monkeypatch):
    names = []

    class Context:
        def wrap_socket(self, sock, server_hostname):
            names.append(server_hostname)
            return sock

    monkeypatch.setattr(fetch, "_tls_context", Context)
    site.pages["/"] = page(PLAIN)
    fetch.fetch_job("https://ilan.example/", **site.net)
    assert names == ["ilan.example"] and site.connected == [(PUBLIC, 443)] and site.seen[0][1] == "ilan.example"


def test_certificates_are_always_checked():
    context = fetch._tls_context()
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname


def test_every_redirect_is_checked_again(site):
    site.pages["/a"] = page("", 302, Location="http://ic.example/b")
    with pytest.raises(fetch.FetchError, match="herkese açık"):
        fetch.fetch_job("http://ilan.example/a", resolve=lambda h, p: ["10.0.0.1" if h == "ic.example" else PUBLIC],
                        connect=site.net["connect"])
    assert len(site.connected) == 1


def test_redirects_are_followed_but_not_forever(site):
    site.pages["/a"] = page("", 301, Location="/b")
    site.pages["/b"] = page(PLAIN)
    assert "Backend Developer" in fetch.fetch_job("http://ilan.example/a", **site.net)
    site.pages["/loop"] = page("", 302, Location="/loop")
    with pytest.raises(fetch.FetchError, match="yönlendirdi"):
        fetch.fetch_job("http://ilan.example/loop", **site.net)


@pytest.mark.parametrize("answer, message", [
    (page("x" * (fetch.MAX_BYTES + 1)), "sınırından büyük"),
    (page(gzip.compress(b"x" * (fetch.MAX_BYTES * 4)), Content_Encoding="gzip"), "sınırından büyük"),
    (page("%PDF", Content_Type="application/pdf"), "web sayfası değil"),
    (page("yok", 403), "HTTP 403"),
    (page("<html><body><div id='app'></div></body></html>"), "bulunamadı"),
    (page("kelime " * 10_000), "çok daha fazla"),
])
def test_unusable_pages(answer, message, site):
    site.pages["/"] = answer
    with pytest.raises(fetch.FetchError, match=message):
        fetch.fetch_job("http://ilan.example/", **site.net)


def test_slow_drip_is_cut_at_the_total_time_limit(site, monkeypatch):
    def drip(handler):
        try:
            handler.wfile.write(b"HTTP/1.0 200 OK\r\nContent-Type: text/html\r\n\r\n")
            for _ in range(100):
                handler.wfile.write(b"a")
                handler.wfile.flush()
                time.sleep(0.05)
        except OSError:
            pass

    monkeypatch.setattr(fetch, "TIMEOUT", 0.4)
    site.pages["/"] = (200, {}, drip)
    start = time.monotonic()
    with pytest.raises(fetch.FetchError, match="gelmedi"):
        fetch.fetch_job("http://ilan.example/", **site.net)
    assert time.monotonic() - start < 2


def test_structured_job_data_comes_first(site):
    site.pages["/"] = page(POSTING)
    text = fetch.fetch_job("http://ilan.example/", **site.net)
    assert text.startswith("# Backend Developer\nŞirket: Hayali Teknoloji\nKonum: İstanbul\n")
    assert "- Docker" in text and "<" not in text and "başka yazı" not in text


def test_without_structured_data_the_main_text_is_read():
    text = fetch.page_to_text("text/html", PLAIN)
    assert text.startswith("## Backend Developer") and "- Docker" in text
    assert not any(x in text for x in ("Menü", "Çerezler", "gizli"))


def test_broken_structured_data_falls_back_to_the_page():
    broken = '<script type="application/ld+json">{oops</script>' + PLAIN
    assert "Backend Developer" in fetch.page_to_text("text/html", broken)


def test_gzip_and_turkish_charset(site):
    site.pages["/z"] = page(gzip.compress(PLAIN.encode()), Content_Encoding="gzip")
    site.pages["/c"] = page(PLAIN.encode("cp1254"), Content_Type="text/html; charset=windows-1254")
    for path in ("/z", "/c"):
        assert "geliştirici" in fetch.fetch_job(f"http://ilan.example{path}", **site.net)


def test_terminal_run_from_an_address(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "fetch_job", lambda url: BODY + "\n")
    code = cli.main(["--ilan", "https://ilan.example/1", "--cv", str(ROOT / "examples/cv.md"), "--evet", "--hizli",
                     "--runs", str(tmp_path / "runs"), "--hafiza", str(tmp_path / "mem")])
    assert code == 0
    inputs = next((tmp_path / "runs").iterdir()) / "inputs"
    assert (inputs / "ilan_metin.md").read_text(encoding="utf-8") == BODY + "\n"
    assert (inputs / "ilan.url").read_text() == "https://ilan.example/1\n"
    assert "İlan sayfadan okundu" in capsys.readouterr().out


def test_terminal_replays_the_event_a_web_run_records(capsys):
    cli.Renderer(cli.Registry())(cli.Event("job_fetched", None, {"url": "https://ilan.example/1", "text": "a b c"}))
    assert "3 kelime" in capsys.readouterr().out


def test_terminal_refuses_a_local_address(tmp_path):
    assert cli.main(["--ilan", "http://127.0.0.1/", "--cv", str(ROOT / "examples/cv.md"),
                     "--runs", str(tmp_path / "runs")]) == 2
    assert not (tmp_path / "runs").exists()


def test_web_run_from_an_address(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "fetch_job", lambda url: BODY + "\n")
    client = TestClient(server.create_app(MockProvider(), tmp_path / "runs"), base_url="http://127.0.0.1")
    form = {"ilan_url": "https://ilan.example/1", "cv_text": (ROOT / "examples/cv.md").read_text(encoding="utf-8"),
            "auto_yes": "1"}
    run_id = client.post("/api/runs", data=form).json()["id"]
    stream = client.get(f"/api/runs/{run_id}/events").text
    assert "job_fetched" in stream and "run_finished" in stream


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "file:///etc/passwd"])
def test_web_keeps_the_form_when_the_address_is_refused(tmp_path, url):
    client = TestClient(server.create_app(MockProvider(), tmp_path / "runs"), base_url="http://127.0.0.1")
    res = client.post("/api/runs", data={"ilan_url": url, "cv_text": "x " * 30})
    assert res.status_code == 400 and res.json()["detail"]
