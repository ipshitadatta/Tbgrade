"""LLM access (stdlib urllib only). Providers: Gemini (GEMINI_API_KEY) or Anthropic (ANTHROPIC_API_KEY).
StubLLM is a scripted stand-in used ONLY for tests/dry runs - its output is never an LLM result."""
import json
import os
import re
import time
import urllib.error
import urllib.request


class LLMError(Exception):
    pass


def extract_json(text):
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    body = m.group(1) if m else text
    i = min([x for x in (body.find("{"), body.find("[")) if x >= 0] or [0])
    for end in range(len(body), i, -1):
        try:
            return json.loads(body[i:end])
        except ValueError:
            continue
    raise LLMError("no JSON found in LLM reply")


class GeminiLLM(object):
    name = "gemini"

    def __init__(self, model=None, key=None):
        self.model = model or os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
        self.key = key or os.environ.get("GEMINI_API_KEY")
        if not self.key:
            raise LLMError("GEMINI_API_KEY not set")

    def ask(self, prompt, system=""):
        url = "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent?key=%s" % (
            self.model, self.key)
        body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.2}}
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
        try:
            for _i in range(6):
                try:
                    r = json.loads(urllib.request.urlopen(req, timeout=400).read().decode())
                    break
                except urllib.error.HTTPError as he:
                    if he.code not in (429, 500, 503) or _i == 5:
                        raise
                    time.sleep(10 * (_i + 1))
            return r["candidates"][0]["content"]["parts"][0]["text"]
        except Exception as e:
            raise LLMError("gemini call failed: %s" % e)


class AnthropicLLM(object):
    name = "anthropic"

    def __init__(self, model=None, key=None):
        self.model = model or os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-5")
        self.key = key or os.environ.get("ANTHROPIC_API_KEY")
        if not self.key:
            raise LLMError("ANTHROPIC_API_KEY not set")

    def ask(self, prompt, system=""):
        body = {"model": self.model, "max_tokens": 4096, "temperature": 0.2,
                "messages": [{"role": "user", "content": prompt}]}
        if system:
            body["system"] = system
        req = urllib.request.Request("https://api.anthropic.com/v1/messages", json.dumps(body).encode(),
                                     {"Content-Type": "application/json", "x-api-key": self.key,
                                      "anthropic-version": "2023-06-01"})
        try:
            r = json.loads(urllib.request.urlopen(req, timeout=400).read().decode())
            return r["content"][0]["text"]
        except Exception as e:
            raise LLMError("anthropic call failed: %s" % e)


class StubLLM(object):
    """Scripted replies keyed by task. NOT an LLM: used to test the loop mechanics offline."""
    name = "stub"

    def __init__(self, fixes_by_keyword=None, hunt_programs=None):
        self.fixes = fixes_by_keyword or {}
        self.hunt = hunt_programs or []
        self.calls = 0

    def ask(self, prompt, system=""):
        self.calls += 1
        if "TASK: FIX" in prompt:
            for kw, edits in self.fixes.items():
                if kw in prompt:
                    return json.dumps({"root_cause": "scripted: " + kw, "edits": edits})
            return json.dumps({"root_cause": "scripted: unknown", "edits": []})
        if "TASK: HUNT" in prompt:
            return json.dumps({"tests": self.hunt})
        return "{}"


def get_llm(kind=None):
    kind = kind or ("gemini" if os.environ.get("GEMINI_API_KEY") else
                    "anthropic" if os.environ.get("ANTHROPIC_API_KEY") else None)
    if kind == "gemini":
        return GeminiLLM()
    if kind == "anthropic":
        return AnthropicLLM()
    raise LLMError("no LLM configured: set GEMINI_API_KEY or ANTHROPIC_API_KEY")
