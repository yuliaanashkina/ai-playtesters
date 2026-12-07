"""LLM playtester: plays a browser mini-game through screenshots + mouse/keyboard, then rates it.

One PlaytestSession = one fresh agent (no memory of earlier trials). In "single" mode the session
plays one version; in "paired" mode it plays both versions back to back (like the human players)
and rates each one right after playing it.

The agent is never told which version is the original or the modified one, never sees URLs or
folder names, and is never told what was changed.
"""
import base64
import io
import json
import time
from pathlib import Path
from urllib.parse import urlparse

from PIL import Image

from llm import make_agent

VIEWPORT = {"width": 1000, "height": 800}
SHOT_SCALE = 0.8  # screenshots sent to the model are 800x640 JPEG

SYSTEM_PROMPT = """You are a playtester taking part in a game user-experience study. You will play a short \
browser mini-game exactly as a first-time human player would, then rate your experience honestly.

How you interact:
- After every action you receive a fresh screenshot of the browser window (1000x800 CSS pixels; the image \
you see is scaled to 80%, so multiply image coordinates by 1.25 to get click coordinates).
- Use the tools to click, press keys, scroll, or wait. Read any on-screen instructions you come across, \
just as a person would. You may open in-game help or menus if you want.
- Actually try to play and make progress (solve puzzles, score points, clear levels). Notice what is fun, \
frustrating, confusing, clear, buggy, or polished.
- Stay inside the game; links that leave the game are blocked.
- When you have formed a solid opinion (or you run out of actions), call finish_playing.

Be a candid, discerning player: do not default to high or middling scores. Base every judgement on what \
actually happened while you played, not on what you know about this kind of game in general."""

ACTION_TOOLS = [
    {"name": "click", "description": "Left-click at a point on the page (CSS pixel coordinates, 1000x800 viewport).",
     "parameters": {"type": "object", "properties": {
         "x": {"type": "integer"}, "y": {"type": "integer"},
         "note": {"type": "string", "description": "Optional: what you are trying to do."}},
         "required": ["x", "y"]}},
    {"name": "press_keys", "description": "Press one or more keys in sequence, e.g. [\"ArrowLeft\",\"ArrowUp\"]. "
                                          "Use Playwright key names (ArrowLeft, Enter, Escape, KeyZ, a, ...). Max 8 keys.",
     "parameters": {"type": "object", "properties": {
         "keys": {"type": "array", "items": {"type": "string"}, "maxItems": 8},
         "note": {"type": "string"}}, "required": ["keys"]}},
    {"name": "scroll", "description": "Scroll the page vertically by dy pixels (positive = down).",
     "parameters": {"type": "object", "properties": {"dy": {"type": "integer"}}, "required": ["dy"]}},
    {"name": "wait", "description": "Wait for animations to finish (milliseconds, max 3000).",
     "parameters": {"type": "object", "properties": {"ms": {"type": "integer"}}, "required": ["ms"]}},
    {"name": "finish_playing", "description": "Stop playing this game because you have formed your opinion.",
     "parameters": {"type": "object", "properties": {"reason": {"type": "string"}}, "required": ["reason"]}},
]

RATING_TOOL = {
    "name": "submit_ratings",
    "description": "Submit your three 1-10 ratings for the game you just played.",
    "parameters": {"type": "object", "properties": {
        "gameplay_summary": {"type": "string", "description": "2-4 sentences on what you actually did and what happened."},
        "engagement": {"type": "integer", "minimum": 1, "maximum": 10,
                       "description": "How engaging you found the game (1 = boring, 10 = extremely engaging)."},
        "engagement_reason": {"type": "string"},
        "functionality_pros": {"type": "string", "description": "What worked well (controls, feedback, clarity, UI, stability)."},
        "functionality_cons": {"type": "string", "description": "Problems: bugs, confusing UI, unclear rules, unresponsive controls."},
        "functionality": {"type": "integer", "minimum": 1, "maximum": 10,
                          "description": "Overall functionality, weighing the pros and cons (1 = broken/confusing, 10 = flawless)."},
        "continue_playing": {"type": "integer", "minimum": 1, "maximum": 10,
                             "description": "How willing you are to keep playing (1 = would quit now, 10 = eager to keep going)."},
        "continue_reason": {"type": "string"},
    }, "required": ["gameplay_summary", "engagement", "engagement_reason", "functionality_pros",
                    "functionality_cons", "functionality", "continue_playing", "continue_reason"]},
}

RATING_PROMPT = """You have finished playing "{title}". Now rate it, based only on your actual play session, \
by calling submit_ratings. Use the full 1-10 range where justified:
(i) engagement - how engaging you found the game;
(ii) functionality - list the functional pros and cons you noticed, then give one 1-10 score weighing them;
(iii) continue_playing - how willing you are to continue playing this game."""


class PlaytestSession:
    def __init__(self, provider, model, base_url, out_dir, max_actions=40, headless=True, log=print):
        self.provider, self.model = provider, model
        self.base_url = base_url.rstrip("/")
        self.out_dir = Path(out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.max_actions = max_actions
        self.headless = headless
        self.log = log
        self.agent = make_agent(provider, model, ACTION_TOOLS + [RATING_TOOL])
        self.transcript = []
        self.shot_i = 0

    # ------------------------------------------------------------------ browser helpers
    def _shot(self, page, label):
        """Full-res PNG to disk for the log; downscaled JPEG (base64) for the model."""
        self.shot_i += 1
        png_path = self.out_dir / f"shot_{self.shot_i:03d}_{label}.png"
        page.screenshot(path=str(png_path))
        im = Image.open(png_path).convert("RGB")
        im = im.resize((int(im.width * SHOT_SCALE), int(im.height * SHOT_SCALE)))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=75)
        return base64.b64encode(buf.getvalue()).decode(), png_path.name

    def _guard_network(self, context):
        """Only the local game server is reachable (no analytics, no outbound links)."""
        host = urlparse(self.base_url).netloc

        def route(r):
            u = r.request.url
            if u.startswith("data:") or u.startswith("blob:") or urlparse(u).netloc == host:
                return r.continue_()
            return r.abort()
        context.route("**/*", route)

    def _do(self, page, call, allowed_prefix):
        a = call.args
        try:
            if call.name == "click":
                x, y = int(a.get("x", 0)), int(a.get("y", 0))
                if not (0 <= x <= VIEWPORT["width"] and 0 <= y <= VIEWPORT["height"]):
                    return f"Click ({x},{y}) is outside the 1000x800 viewport; nothing happened."
                page.mouse.click(x, y)
                page.wait_for_timeout(450)
                out = f"Clicked at ({x},{y})."
            elif call.name == "press_keys":
                keys = [str(k) for k in list(a.get("keys", []))[:8]]
                for k in keys:
                    page.keyboard.press(k)
                    page.wait_for_timeout(220)
                page.wait_for_timeout(250)
                out = f"Pressed {keys}."
            elif call.name == "scroll":
                page.mouse.wheel(0, int(a.get("dy", 0)))
                page.wait_for_timeout(300)
                out = f"Scrolled {a.get('dy')}px."
            elif call.name == "wait":
                page.wait_for_timeout(max(0, min(int(a.get("ms", 500)), 3000)))
                out = "Waited."
            else:
                return f"Unknown tool {call.name}."
        except Exception as e:
            return f"Action failed: {type(e).__name__}: {str(e)[:200]}"
        if not page.url.startswith(allowed_prefix):  # e.g. a 'Home' / 'More games' link
            try:
                page.go_back()
                page.wait_for_timeout(800)
            except Exception:
                pass
            out += " (That link leads outside the game, so you were returned to the game.)"
        return out

    def _open(self, page, url, label):
        page.goto("about:blank")
        page.goto(url)
        page.wait_for_timeout(2500)
        return self._shot(page, label)

    # ------------------------------------------------------------------ play loop + rating
    def _play(self, page, allowed_prefix, tag):
        actions, finished, reason = 0, False, "action budget used up"
        while actions < self.max_actions and not finished:
            text, calls = self.agent.step()
            self.transcript.append({"role": "assistant", "text": text,
                                    "tool_calls": [{"name": c.name, "args": c.args} for c in calls]})
            if text and text.strip():
                self.log(f"      agent: {text.strip()[:140]}")
            if not calls:
                actions += 1
                img, name = self._shot(page, f"{tag}_a{actions:02d}")
                self.agent.add_results([], "Please continue by calling one of the tools.", img)
                self.transcript.append({"role": "user", "text": "(nudge: call a tool)", "screenshot": name})
                continue
            results = []
            for c in calls:
                if c.name == "submit_ratings":
                    results.append((c, "Not yet - keep playing, or call finish_playing first."))
                elif c.name == "finish_playing":
                    finished, reason = True, str(c.args.get("reason", ""))
                    results.append((c, "OK, play session ended."))
                elif actions >= self.max_actions:
                    results.append((c, "Action budget used up; action not performed."))
                else:
                    actions += 1
                    results.append((c, self._do(page, c, allowed_prefix)))
            status = f"Actions used: {actions}/{self.max_actions}."
            if finished:
                self.agent.add_results(results, status)
                self.transcript.append({"role": "tool", "results": [r for _, r in results]})
            else:
                img, name = self._shot(page, f"{tag}_a{actions:02d}")
                self.agent.add_results(results, status + " Current screen:", img)
                self.transcript.append({"role": "tool", "results": [r for _, r in results], "screenshot": name})
        return actions, reason

    def _rate(self, title):
        text, calls = self.agent.force_tool("submit_ratings", RATING_PROMPT.format(title=title))
        self.transcript.append({"role": "assistant", "text": text,
                                "tool_calls": [{"name": c.name, "args": c.args} for c in calls]})
        call = next((c for c in calls if c.name == "submit_ratings"), None)
        if call is None:
            raise RuntimeError("Model did not return ratings")
        r = dict(call.args)
        for k in ("engagement", "functionality", "continue_playing"):
            r[k] = max(1, min(10, int(r.get(k) or 1)))
        return call, r

    # ------------------------------------------------------------------ public API
    def run(self, plays):
        """plays: list of (url, title, tag). One fresh agent + fresh browser profile for the whole list.
        Returns (list of rating dicts in order, meta)."""
        from playwright.sync_api import sync_playwright
        t0 = time.time()
        out, pending = [], None
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=self.headless)
            for i, (url, title, tag) in enumerate(plays):
                # Fresh browser profile for every play, so no saved board / best score leaks between
                # versions (both versions share one origin and the same localStorage keys).
                context = browser.new_context(viewport=VIEWPORT)
                self._guard_network(context)
                page = context.new_page()
                img, name = self._open(page, url, f"{tag}_start")
                if i == 0:
                    intro = (f'Here is the game "{title}". It has just loaded in the browser. '
                             f"You have a budget of {self.max_actions} actions. Start playing.")
                    self.agent.start(SYSTEM_PROMPT, intro, img)
                else:
                    intro = (f'Ratings recorded. Next, here is another version of "{title}". It has just loaded. '
                             f"You have a fresh budget of {self.max_actions} actions. Start playing.")
                    self.agent.add_results([(pending, "Ratings recorded.")], intro, img)
                self.transcript.append({"role": "user", "text": intro, "screenshot": name})
                actions, reason = self._play(page, url.rsplit("/", 1)[0], tag)
                pending, r = self._rate(title)
                r.update({"tag": tag, "actions_used": actions, "finish_reason": reason})
                out.append(r)
                context.close()
            browser.close()
        meta = {"provider": self.provider, "model": getattr(self.agent, "model", self.model),
                "usage": self.agent.usage, "seconds": round(time.time() - t0, 1)}
        (self.out_dir / "transcript.json").write_text(json.dumps(
            {"meta": meta, "system_prompt": SYSTEM_PROMPT, "transcript": self.transcript, "ratings": out},
            indent=2))
        return out, meta
