"""OpenAI, Gemini and Ollama providers against a local fake server."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app import cli
from app.providers import mock
from app.providers.base import AgentRequest, ProviderError, RateLimited
from app.providers.openai_compat import OpenAICompatProvider
from app.registry import Registry
from conftest import ROOT

ENVELOPE = json.dumps({"message": "tamam", "data": {"a": 1}, "files": {}})


class Server(BaseHTTPRequestHandler):
    replies: list = []
    seen: list = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).seen.append((self.path, self.headers.get("Authorization"), body))
        status, headers, payload = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        self.send_response(status)
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(payload if isinstance(payload, bytes) else json.dumps(payload).encode())

    def log_message(self, *args):
        pass


@pytest.fixture(autouse=True)
def clean_env(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # no developer .env
    for name in ("OPENAI_API_KEY", "GEMINI_API_KEY", "CAREER_CREW_API_KEY", "CAREER_CREW_MODEL"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def url():
    Server.replies, Server.seen = [], []
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()
    httpd.server_close()


def chat(content=ENVELOPE, reason="stop"):
    return 200, {}, {"choices": [{"finish_reason": reason, "message": {"content": content}}],
                     "usage": {"prompt_tokens": 3, "completion_tokens": 4}}


def ollama(content=ENVELOPE, reason="stop"):
    return 200, {}, {"done_reason": reason, "message": {"content": content}, "prompt_eval_count": 3, "eval_count": 4}


def request(user="merhaba"):
    return AgentRequest(card=Registry().cards["cv_writer"], skill="tailor_cv", system_prompt="kurallar",
                        user_prompt=user, workdir=ROOT)


def test_openai_envelope_and_key(url, monkeypatch):
    monkeypatch.setenv("CAREER_CREW_API_KEY", "anahtar")
    Server.replies = [chat()]
    result = OpenAICompatProvider("openai", "m1", url).run(request())
    assert (result.message, result.data, result.usage) == ("tamam", {"a": 1}, {"input_tokens": 3, "output_tokens": 4})
    path, auth, body = Server.seen[0]
    assert (path, auth, body["model"]) == ("/chat/completions", "Bearer anahtar", "m1")


@pytest.mark.parametrize("mode, variable", [("openai", "OPENAI_API_KEY"), ("gemini", "GEMINI_API_KEY")])
def test_a_provider_key_never_goes_to_another_address(url, monkeypatch, mode, variable):
    monkeypatch.setenv(variable, "gizli")
    Server.replies = [chat()]
    OpenAICompatProvider(mode, "m1", url).run(request())
    assert Server.seen[0][1] is None


def test_redirects_are_not_followed_with_the_key(url, monkeypatch):
    monkeypatch.setenv("CAREER_CREW_API_KEY", "gizli")
    Server.replies = [(302, {"Location": url + "/baska"}, b""), chat()]
    with pytest.raises(ProviderError, match="HTTP 302"):
        OpenAICompatProvider("openai", "m1", url).run(request())
    assert len(Server.seen) == 1


def test_key_is_not_sent_without_encryption(monkeypatch):
    monkeypatch.setenv("CAREER_CREW_API_KEY", "gizli")
    with pytest.raises(ProviderError, match="şifresiz"):
        OpenAICompatProvider("openai", "m1", "http://ornek.example/v1")


def test_missing_model_and_missing_key():
    with pytest.raises(ProviderError, match="--model"):
        OpenAICompatProvider("openai")
    with pytest.raises(ProviderError, match="OPENAI_API_KEY"):
        OpenAICompatProvider("openai", "m1")
    assert OpenAICompatProvider("ollama", "m1").key == ""


@pytest.mark.parametrize("reply, error", [
    ((429, {}, {"error": "slow down"}), RateLimited),
    ((500, {}, {"error": "You exceeded your current quota"}), RateLimited),
    ((401, {}, {"error": "bad key"}), ProviderError),
    ((500, {}, {"error": "boom"}), ProviderError),
    ((200, {}, b"<html>"), ProviderError),
    ((200, {}, {"choices": []}), ProviderError),
    (chat(reason="length"), ProviderError),
    (chat(content=""), ProviderError),
])
def test_failures(url, reply, error):
    Server.replies = [reply]
    with pytest.raises(error):
        OpenAICompatProvider("openai", "m1", url).run(request())


def test_the_key_is_not_echoed_in_errors(url, monkeypatch):
    monkeypatch.setenv("CAREER_CREW_API_KEY", "cok-gizli")
    Server.replies = [(500, {}, {"error": "key cok-gizli is odd"})]
    with pytest.raises(ProviderError) as e:
        OpenAICompatProvider("openai", "m1", url).run(request())
    assert "cok-gizli" not in str(e.value)


def test_broken_json_is_asked_again_once(url):
    Server.replies = [chat("olmadı"), chat()]
    assert OpenAICompatProvider("openai", "m1", url).run(request()).message == "tamam"
    assert len(Server.seen) == 2
    Server.replies, Server.seen = [chat("olmadı")], []
    with pytest.raises(ProviderError):
        OpenAICompatProvider("openai", "m1", url).run(request())
    assert len(Server.seen) == 2


def test_ollama_context_fits_the_prompt(url):
    Server.replies = [ollama()]
    provider = OpenAICompatProvider("ollama", "m1", url)
    provider.run(request())
    provider.run(request("x" * 100_000))
    assert [b["options"]["num_ctx"] for _, _, b in Server.seen] == [16_384, 58_196]
    assert Server.seen[0][0] == "/api/chat" and Server.seen[0][2]["format"] == "json"
    Server.replies = [ollama(reason="length")]
    with pytest.raises(ProviderError, match="kesildi"):
        provider.run(request())


class Scripted(BaseHTTPRequestHandler):
    """Answers each request with what the mock provider would say, so a whole run goes through."""

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        user = body["messages"][1]["content"]
        skill = user.split("Görev: ", 1)[1].split(".", 1)[0].strip()
        agent = {"analyze_job": "job_analyst", "tailor_cv": "cv_writer", "verify": "verifier", "score": "recruiter",
                 "write_letter": "letter_writer", "revise_letter": "letter_writer",
                 "prepare_interview": "interviewer", "propose_lessons": "recruiter"}[skill]
        self.rounds[skill] = self.rounds.get(skill, 0) + 1
        result = mock.MockProvider().run(AgentRequest(card=Registry().cards[agent], skill=skill, system_prompt="",
                                                      user_prompt=user, workdir=ROOT, iteration=self.rounds[skill]))
        content = json.dumps({"message": result.message, "data": result.data, "files": result.files})
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(ollama(content)[2]).encode())

    def log_message(self, *args):
        pass


def test_a_whole_run_from_the_terminal(tmp_path):
    Scripted.rounds = {}
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Scripted)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        code = cli.main(["--ilan", str(ROOT / "examples/ilan.md"), "--cv", str(ROOT / "examples/cv.md"), "--evet",
                         "--mod", "ollama", "--model", "deneme", "--base-url", f"http://127.0.0.1:{httpd.server_port}",
                         "--runs", str(tmp_path / "runs"), "--hafiza", str(tmp_path / "mem")])
    finally:
        httpd.shutdown()
        httpd.server_close()
    assert code == 0
    assert (next((tmp_path / "runs").iterdir()) / "output/report.md").exists()


def test_model_option_belongs_to_these_modes(capsys):
    assert cli.main(["--ilan", "a.md", "--cv", "b.md", "--model", "x"]) == 2
    assert "yalnızca" in capsys.readouterr().out
