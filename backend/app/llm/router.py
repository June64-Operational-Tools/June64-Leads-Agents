"""LLM router: one `complete()` for all agents, with provider fallback, JSON mode, caching and concurrency limits.

Providers (all via plain HTTPS, no heavy SDKs): gemini | groq | anthropic | ollama | fake (tests).
Order comes from LLM_PROVIDERS (first = preferred). `tier` is one of fast (default) | smart (client-facing, judgement) | cheap (bulk labels); each provider maps tiers to its models.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable

import httpx

from ..config import get_settings

log = logging.getLogger("llm")


class LLMError(Exception):
    pass


@dataclass
class LLMResult:
    text: str
    provider: str
    model: str
    latency_ms: int
    input_tokens: int = 0
    output_tokens: int = 0
    cached: bool = False
    data: Any = None  # parsed JSON when json=True


@dataclass
class Usage:
    calls: int = 0
    cached: int = 0
    errors: int = 0
    by_provider: dict[str, int] = field(default_factory=dict)


_JSON_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


def coerce_shape(data: Any, schema_hint: str | None) -> Any:
    """Models occasionally wrap a single object in a list (or vice versa). Match the shape the caller asked for."""
    if not schema_hint:
        return data
    wants_object = schema_hint.lstrip().startswith("{")
    if wants_object and isinstance(data, list):
        for item in data:
            if isinstance(item, dict):
                return item
        return {}
    if not wants_object and isinstance(data, dict):
        return [data]
    return data


def extract_json(text: str) -> Any:
    """Best-effort JSON extraction from a model response."""
    t = _JSON_FENCE.sub("", text.strip()).strip()
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        pass
    # find first {...} or [...] block
    for opener, closer in (("{", "}"), ("[", "]")):
        i, j = t.find(opener), t.rfind(closer)
        if i != -1 and j > i:
            try:
                return json.loads(t[i:j + 1])
            except json.JSONDecodeError:
                continue
    raise LLMError(f"model did not return valid JSON: {text[:200]!r}")


class LLM:
    def __init__(self, providers: list[str] | None = None, cache_get: Callable | None = None, cache_set: Callable | None = None):
        s = get_settings()
        self.s = s
        self.providers = providers or s.provider_order
        self._sem = asyncio.Semaphore(s.llm_concurrency)
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(90.0, connect=15.0))
        self.usage = Usage()
        self._cache_get = cache_get
        self._cache_set = cache_set
        self._fake_handler: Callable[[str, str], str] | None = None
        self._disabled_until: dict[str, float] = {}

    def set_fake(self, handler: Callable[[str, str], str]) -> None:
        """Tests: deterministic responses. handler(system, user) -> text."""
        self._fake_handler = handler
        self.providers = ["fake"]

    async def aclose(self) -> None:
        await self._client.aclose()

    # ---------- public ----------
    async def complete(self, system: str, user: str, *, json_mode: bool = True, tier: str = "fast",
                       max_tokens: int = 1500, temperature: float = 0.3, schema_hint: str | None = None,
                       cache: bool = True) -> LLMResult:
        if json_mode and schema_hint:
            user = f"{user}\n\nReturn ONLY valid JSON matching this shape:\n{schema_hint}"
        key = None
        if cache and self.s.llm_cache and self._cache_get:
            key = hashlib.sha256(f"{tier}|{system}|{user}".encode()).hexdigest()
            hit = await self._cache_get(key)
            if hit:
                self.usage.cached += 1
                return LLMResult(text=hit.get("text", ""), provider=hit.get("provider", "cache"), model=hit.get("model", ""),
                                 latency_ms=0, cached=True, data=coerce_shape(hit.get("data"), schema_hint) if json_mode else hit.get("data"))

        last_err: Exception | None = None
        for provider in self.providers:
            if self._disabled_until.get(provider, 0) > time.time():
                continue
            try:
                async with self._sem:
                    res = await self._call(provider, system, user, json_mode, tier, max_tokens, temperature)
                if json_mode:
                    try:
                        res.data = coerce_shape(extract_json(res.text), schema_hint)
                    except LLMError:
                        # one repair attempt with the same provider
                        async with self._sem:
                            res = await self._call(provider, system, user + "\n\nYour previous answer was not valid JSON. Return only the JSON.",
                                                   json_mode, tier, max_tokens, 0.0)
                        res.data = coerce_shape(extract_json(res.text), schema_hint)
                self.usage.calls += 1
                self.usage.by_provider[provider] = self.usage.by_provider.get(provider, 0) + 1
                if key and self._cache_set:
                    await self._cache_set(key, {"text": res.text, "provider": res.provider, "model": res.model, "data": res.data})
                return res
            except (httpx.HTTPError, LLMError, KeyError, ValueError) as e:  # fall through to the next provider
                last_err = e
                self.usage.errors += 1
                msg = str(e)
                # rate-limited / quota -> park this provider for a while
                if "429" in msg or "RESOURCE_EXHAUSTED" in msg or "rate" in msg.lower():
                    self._disabled_until[provider] = time.time() + 120
                log.warning("llm provider %s failed: %s", provider, msg[:300])
                continue
        raise LLMError(f"all providers failed: {last_err}")

    # ---------- providers ----------
    async def _call(self, provider: str, system: str, user: str, json_mode: bool, tier: str, max_tokens: int, temperature: float) -> LLMResult:
        t0 = time.time()
        if provider == "fake":
            if not self._fake_handler:
                raise LLMError("fake provider has no handler")
            text = self._fake_handler(system, user)
            return LLMResult(text=text, provider="fake", model="fake", latency_ms=int((time.time() - t0) * 1000))
        if provider == "gemini":
            return await self._gemini(system, user, json_mode, tier, max_tokens, temperature, t0)
        if provider == "groq":
            return await self._openai_compat("groq", "https://api.groq.com/openai/v1/chat/completions", self.s.groq_api_key,
                                             self.s.groq_model, system, user, json_mode, max_tokens, temperature, t0)
        if provider == "anthropic":
            return await self._anthropic(system, user, json_mode, tier, max_tokens, temperature, t0)
        if provider == "ollama":
            return await self._ollama(system, user, json_mode, max_tokens, temperature, t0)
        raise LLMError(f"unknown provider {provider}")

    async def _gemini(self, system, user, json_mode, tier, max_tokens, temperature, t0) -> LLMResult:
        if not self.s.gemini_api_key:
            raise LLMError("GEMINI_API_KEY missing")
        model = self.s.gemini_smart_model if tier == "smart" else self.s.gemini_model
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        body: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
        }
        if json_mode:
            body["generationConfig"]["responseMimeType"] = "application/json"
        r = await self._client.post(url, params={"key": self.s.gemini_api_key}, json=body)
        if r.status_code >= 400:
            raise LLMError(f"gemini {r.status_code}: {r.text[:300]}")
        j = r.json()
        try:
            text = "".join(p.get("text", "") for p in j["candidates"][0]["content"]["parts"])
        except (KeyError, IndexError) as e:
            raise LLMError(f"gemini bad response: {json.dumps(j)[:300]}") from e
        um = j.get("usageMetadata", {})
        return LLMResult(text=text, provider="gemini", model=model, latency_ms=int((time.time() - t0) * 1000),
                         input_tokens=um.get("promptTokenCount", 0), output_tokens=um.get("candidatesTokenCount", 0))

    async def _openai_compat(self, name, url, api_key, model, system, user, json_mode, max_tokens, temperature, t0) -> LLMResult:
        if not api_key:
            raise LLMError(f"{name} api key missing")
        body: dict[str, Any] = {
            "model": model, "temperature": temperature, "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        r = await self._client.post(url, headers={"Authorization": f"Bearer {api_key}"}, json=body)
        if r.status_code >= 400:
            raise LLMError(f"{name} {r.status_code}: {r.text[:300]}")
        j = r.json()
        text = j["choices"][0]["message"]["content"]
        u = j.get("usage", {})
        return LLMResult(text=text, provider=name, model=model, latency_ms=int((time.time() - t0) * 1000),
                         input_tokens=u.get("prompt_tokens", 0), output_tokens=u.get("completion_tokens", 0))

    async def _anthropic(self, system, user, json_mode, tier, max_tokens, temperature, t0) -> LLMResult:
        """Claude Messages API. Current models (Opus 5 / Sonnet 5 / Haiku 4.5): no assistant prefill, no temperature.
        JSON is requested via the system prompt; `extract_json` tolerates fences."""
        if not self.s.anthropic_api_key:
            raise LLMError("ANTHROPIC_API_KEY missing")
        model = {"smart": self.s.anthropic_smart_model, "cheap": self.s.anthropic_cheap_model}.get(tier, self.s.anthropic_model)
        sys_prompt = system + ("\n\nRespond with a single valid JSON object and nothing else: no prose, no markdown fences." if json_mode else "")
        body: dict[str, Any] = {"model": model, "max_tokens": max_tokens, "system": sys_prompt,
                                "messages": [{"role": "user", "content": user}]}
        if "haiku" not in model and self.s.anthropic_effort:
            body["output_config"] = {"effort": self.s.anthropic_effort}
        r = await self._client.post("https://api.anthropic.com/v1/messages", json=body,
                                    headers={"x-api-key": self.s.anthropic_api_key, "anthropic-version": "2023-06-01"})
        if r.status_code >= 400:
            raise LLMError(f"anthropic {r.status_code}: {r.text[:300]}")
        j = r.json()
        if j.get("stop_reason") == "refusal":
            raise LLMError("anthropic refusal")
        text = "".join(b.get("text", "") for b in j.get("content", []) if b.get("type") == "text")
        u = j.get("usage", {})
        return LLMResult(text=text, provider="anthropic", model=model, latency_ms=int((time.time() - t0) * 1000),
                         input_tokens=u.get("input_tokens", 0), output_tokens=u.get("output_tokens", 0))

    async def _ollama(self, system, user, json_mode, max_tokens, temperature, t0) -> LLMResult:
        body: dict[str, Any] = {"model": self.s.ollama_model, "stream": False,
                                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                                "options": {"temperature": temperature, "num_predict": max_tokens}}
        if json_mode:
            body["format"] = "json"
        r = await self._client.post(f"{self.s.ollama_base_url}/api/chat", json=body, timeout=180)
        if r.status_code >= 400:
            raise LLMError(f"ollama {r.status_code}: {r.text[:300]}")
        j = r.json()
        return LLMResult(text=j["message"]["content"], provider="ollama", model=self.s.ollama_model,
                         latency_ms=int((time.time() - t0) * 1000))


_llm: LLM | None = None


def get_llm() -> LLM:
    global _llm
    if _llm is None:
        from .. import db

        async def _get(key: str):
            try:
                return await db.fetchval("select response from llm_cache where prompt_hash=$1", key)
            except Exception:
                return None

        async def _set(key: str, value: dict):
            try:
                await db.execute("insert into llm_cache(prompt_hash, provider, model, response) values($1,$2,$3,$4) on conflict do nothing",
                                 key, value.get("provider"), value.get("model"), value)
            except Exception:
                pass

        _llm = LLM(cache_get=_get, cache_set=_set)
    return _llm


def set_llm(instance: LLM) -> None:
    global _llm
    _llm = instance
