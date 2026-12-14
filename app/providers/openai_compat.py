"""Runs agents on OpenAI, Gemini or a local Ollama, using only the standard library.

OpenAI and Gemini speak the same chat completions format. Ollama is called through its own
API, because only that one lets the context window be set: with a short default window it
cuts the beginning of a long prompt without saying so.

A provider's key only ever goes to that provider's own address. Redirects are not followed,
so a key cannot be carried to another host.
"""

from __future__ import annotations

import http.client
import json
import os
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from app.providers.api import _load_dotenv
from app.providers.base import (
    AgentRequest, AgentResult, ProviderError, RateLimited, looks_like_limit, parse_envelope,
)

PRESETS = {  # mode: (base address, environment variable of the key)
    "openai": ("https://api.openai.com/v1", "OPENAI_API_KEY"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY"),
    "ollama": ("http://127.0.0.1:11434", None),
}
CUSTOM_KEY = "CAREER_CREW_API_KEY"  # the only key sent to an address given with --base-url
TIMEOUT_SECONDS = 600
MIN_CONTEXT = 16_384
REPLY_ROOM = 8_192
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")
RETRY_NOTE = "\n\nYour previous reply was not a valid JSON object. Reply with the JSON object only."


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class OpenAICompatProvider:
    def __init__(self, mode: str, model: str | None = None, base_url: str | None = None) -> None:
        _load_dotenv()
        self.name = mode
        default_url, key_env = PRESETS[mode]
        self.model = model or os.environ.get("CAREER_CREW_MODEL", "")
        if not self.model:
            raise ProviderError(f"{mode} modu için model adı gerekli: --model ADI (ya da CAREER_CREW_MODEL)")
        self.base_url = (base_url or default_url).rstrip("/")
        parts = urlsplit(self.base_url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ProviderError("--base-url http:// ya da https:// ile başlamalı")
        local = parts.hostname in LOCAL_HOSTS
        if base_url:
            self.key = os.environ.get(CUSTOM_KEY, "")
        else:
            self.key = os.environ.get(key_env, "") if key_env else ""
            if key_env and not self.key:
                raise ProviderError(f"{mode} modu için {key_env} tanımlı değil (ortam değişkeni ya da .env)")
        if self.key and parts.scheme == "http" and not local:
            raise ProviderError("Anahtar şifresiz bağlantıyla gönderilmez, https adresi verin")
        handlers: list = [_NoRedirect()]
        if local:
            handlers.append(urllib.request.ProxyHandler({}))  # a proxy has no business with localhost
        self._opener = urllib.request.build_opener(*handlers)

    def _post(self, path: str, payload: dict) -> dict:
        headers = {"Content-Type": "application/json", "User-Agent": "career-crew"}
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
        request = urllib.request.Request(self.base_url + path, json.dumps(payload).encode(), headers, method="POST")
        try:
            with self._opener.open(request, timeout=TIMEOUT_SECONDS) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as e:
            detail = e.read(2000).decode("utf-8", errors="replace")
            if self.key:
                detail = detail.replace(self.key, "***")
            if e.code == 429 or looks_like_limit(detail):
                raise RateLimited(f"{self.name} kullanım ya da hız limiti aşıldı") from e
            if e.code in (401, 403):
                raise ProviderError(f"{self.name} anahtarı kabul etmedi (HTTP {e.code})") from e
            hint = f" Model indirilmiş mi (ollama pull {self.model})?" if self.name == "ollama" and e.code == 404 else ""
            raise ProviderError(f"{self.name} hatası (HTTP {e.code}): {detail[:300]}{hint}") from e
        except (urllib.error.URLError, http.client.HTTPException, OSError) as e:
            hint = " Ollama çalışıyor mu (ollama serve)?" if self.name == "ollama" else ""
            raise ProviderError(f"{self.base_url} adresine bağlanılamadı.{hint}") from e
        except ValueError as e:
            raise ProviderError(f"{self.name} JSON olmayan bir cevap döndürdü") from e

    def _chat(self, system: str, user: str) -> tuple[str, dict]:
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        try:
            if self.name == "ollama":
                # Two characters per token overestimates the prompt, so it always fits.
                context = max(MIN_CONTEXT, (len(system) + len(user)) // 2 + REPLY_ROOM)
                body = self._post("/api/chat", {"model": self.model, "messages": messages, "stream": False,
                                                "format": "json", "options": {"num_ctx": context}})
                reason, text = body.get("done_reason"), body["message"]["content"]
                usage = {"input_tokens": body.get("prompt_eval_count"), "output_tokens": body.get("eval_count")}
            else:
                body = self._post("/chat/completions", {"model": self.model, "messages": messages,
                                                        "response_format": {"type": "json_object"}})
                choice = body["choices"][0]
                reason, text = choice.get("finish_reason"), choice["message"].get("content")
                used = body.get("usage") or {}
                usage = {"input_tokens": used.get("prompt_tokens"), "output_tokens": used.get("completion_tokens")}
        except (KeyError, IndexError, TypeError, AttributeError) as e:
            raise ProviderError(f"{self.name} beklenmeyen biçimde cevap verdi") from e
        if reason == "length":
            raise ProviderError("Yanıt token sınırında kesildi")
        if reason == "content_filter" or not text:
            raise ProviderError("Model isteği reddetti ya da boş cevap verdi")
        return text, usage

    def run(self, request: AgentRequest) -> AgentResult:
        text, usage = self._chat(request.system_prompt, request.user_prompt)
        try:
            result = parse_envelope(text)
        except ProviderError:  # small models slip now and then: ask once more
            text, usage = self._chat(request.system_prompt, request.user_prompt + RETRY_NOTE)
            result = parse_envelope(text)
        result.usage = usage
        return result
