"""Thin provider adapters so the playtester can run on OpenAI, Anthropic, or a mock.

Each adapter keeps its own message history in the provider's native format and exposes:
    start(system, text, image_b64)           -> None
    step()                                   -> (assistant_text, [ToolCall])
    add_results(results, text, image_b64)    -> None   (results: list of (ToolCall, str))
    force_tool(tool_name, text)              -> (assistant_text, [ToolCall])
Only the most recent KEEP_IMAGES screenshots are kept in context, to bound cost.
"""
import json
import os
import random
import time
from dataclasses import dataclass, field

KEEP_IMAGES = 3


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict = field(default_factory=dict)


def _retry(fn, tries=5):
    for i in range(tries):
        try:
            return fn()
        except Exception as e:  # rate limits / transient network errors
            msg = str(e).lower()
            if "insufficient_quota" in msg or "no credits" in msg or "invalid_api_key" in msg:
                raise  # billing / auth problem: retrying won't help
            if i == tries - 1:
                raise
            wait = 2 ** i * 3
            print(f"    [llm] {type(e).__name__}: {str(e)[:120]} - retrying in {wait}s")
            time.sleep(wait)


# --------------------------------------------------------------------------- OpenAI
class OpenAIAgent:
    def __init__(self, model, tools, max_tokens=1200):
        from openai import OpenAI
        self.client = OpenAI()  # reads OPENAI_API_KEY
        self.model = model
        self.max_tokens = max_tokens
        self.tools = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                        "parameters": t["parameters"]}} for t in tools]
        self.messages = []
        self.usage = {"input_tokens": 0, "output_tokens": 0}

    def _user(self, text, image_b64=None):
        content = [{"type": "text", "text": text}]
        if image_b64:
            content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}})
        self.messages.append({"role": "user", "content": content})
        self._prune()

    def _prune(self):
        seen = 0
        for m in reversed(self.messages):
            if m["role"] != "user" or not isinstance(m["content"], list):
                continue
            for part in m["content"]:
                if part.get("type") == "image_url":
                    seen += 1
                    if seen > KEEP_IMAGES:
                        part.clear()
                        part.update({"type": "text", "text": "[older screenshot removed]"})

    def start(self, system, text, image_b64):
        self.messages = [{"role": "system", "content": system}]
        self._user(text, image_b64)

    def _call(self, tool_choice="auto"):
        resp = _retry(lambda: self.client.chat.completions.create(
            model=self.model, messages=self.messages, tools=self.tools, tool_choice=tool_choice,
            max_completion_tokens=self.max_tokens))
        if resp.usage:
            self.usage["input_tokens"] += resp.usage.prompt_tokens or 0
            self.usage["output_tokens"] += resp.usage.completion_tokens or 0
        msg = resp.choices[0].message
        entry = {"role": "assistant", "content": msg.content or ""}
        calls = []
        if msg.tool_calls:
            entry["tool_calls"] = [{"id": tc.id, "type": "function",
                                    "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
                                   for tc in msg.tool_calls]
            for tc in msg.tool_calls:
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {}
                calls.append(ToolCall(tc.id, tc.function.name, args))
        self.messages.append(entry)
        return msg.content or "", calls

    def step(self):
        return self._call("auto")

    def add_results(self, results, text, image_b64=None):
        for call, out in results:
            self.messages.append({"role": "tool", "tool_call_id": call.id, "content": out})
        self._user(text, image_b64)

    def force_tool(self, tool_name, text):
        self._user(text)
        return self._call({"type": "function", "function": {"name": tool_name}})


# --------------------------------------------------------------------------- Anthropic
class AnthropicAgent:
    def __init__(self, model, tools, max_tokens=1200):
        import anthropic
        self.client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY
        self.model = model
        self.max_tokens = max_tokens
        self.tools = [{"name": t["name"], "description": t["description"], "input_schema": t["parameters"]}
                      for t in tools]
        self.system = ""
        self.messages = []
        self.usage = {"input_tokens": 0, "output_tokens": 0}

    @staticmethod
    def _img(b64):
        return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b64}}

    def _prune(self):
        seen = 0
        for m in reversed(self.messages):
            if m["role"] != "user" or not isinstance(m["content"], list):
                continue
            for part in m["content"]:
                if part.get("type") == "image":
                    seen += 1
                    if seen > KEEP_IMAGES:
                        part.clear()
                        part.update({"type": "text", "text": "[older screenshot removed]"})

    def start(self, system, text, image_b64):
        self.system = system
        content = [{"type": "text", "text": text}]
        if image_b64:
            content.append(self._img(image_b64))
        self.messages = [{"role": "user", "content": content}]

    def _call(self, tool_choice=None):
        kw = dict(model=self.model, max_tokens=self.max_tokens, system=self.system,
                  messages=self.messages, tools=self.tools)
        if tool_choice:
            kw["tool_choice"] = tool_choice
        resp = _retry(lambda: self.client.messages.create(**kw))
        self.usage["input_tokens"] += resp.usage.input_tokens
        self.usage["output_tokens"] += resp.usage.output_tokens
        self.messages.append({"role": "assistant", "content": [b.model_dump(exclude_none=True) for b in resp.content]})
        text = "".join(b.text for b in resp.content if b.type == "text")
        calls = [ToolCall(b.id, b.name, dict(b.input)) for b in resp.content if b.type == "tool_use"]
        return text, calls

    def step(self):
        return self._call()

    def add_results(self, results, text, image_b64=None):
        content = [{"type": "tool_result", "tool_use_id": c.id, "content": out} for c, out in results]
        content.append({"type": "text", "text": text})
        if image_b64:
            content.append(self._img(image_b64))
        self.messages.append({"role": "user", "content": content})
        self._prune()

    def force_tool(self, tool_name, text):
        last = self.messages[-1]
        if last["role"] == "user":
            last["content"].append({"type": "text", "text": text})
        else:
            self.messages.append({"role": "user", "content": [{"type": "text", "text": text}]})
        return self._call({"type": "tool", "name": tool_name})


# --------------------------------------------------------------------------- Mock (no API key)
class MockAgent:
    """Random actions + random ratings. Only for testing the harness end to end."""

    def __init__(self, model, tools, max_tokens=0):
        self.rng = random.Random()
        self.n = 0
        self.usage = {"input_tokens": 0, "output_tokens": 0}

    def start(self, system, text, image_b64):
        self.n = 0

    def step(self):
        self.n += 1
        if self.n > 6:
            return "Mock: done.", [ToolCall(f"m{self.n}", "finish_playing", {"reason": "mock budget"})]
        if self.rng.random() < 0.5:
            return "Mock click.", [ToolCall(f"m{self.n}", "click", {"x": self.rng.randint(300, 700),
                                                                      "y": self.rng.randint(150, 650)})]
        key = self.rng.choice(["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"])
        return "Mock keys.", [ToolCall(f"m{self.n}", "press_keys", {"keys": [key, key]})]

    def add_results(self, results, text, image_b64=None):
        if "Start playing" in text:
            self.n = 0

    def force_tool(self, tool_name, text):
        r = lambda: self.rng.randint(3, 9)
        return "Mock ratings.", [ToolCall("mr", tool_name, {
            "engagement": r(), "engagement_reason": "mock",
            "functionality": r(), "functionality_pros": "mock", "functionality_cons": "mock",
            "continue_playing": r(), "continue_reason": "mock", "gameplay_summary": "mock"})]


def make_agent(provider, model, tools):
    if provider == "openai":
        return OpenAIAgent(model or os.environ.get("PLAYTEST_MODEL") or os.environ.get("OPENAI_MODEL") or "gpt-5.4-mini", tools)
    if provider == "anthropic":
        return AnthropicAgent(model or os.environ.get("PLAYTEST_MODEL", "claude-sonnet-5-5"), tools)
    if provider == "mock":
        return MockAgent(model, tools)
    raise ValueError(f"unknown provider {provider}")
