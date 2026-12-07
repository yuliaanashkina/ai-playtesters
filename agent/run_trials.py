#!/usr/bin/env python3
"""Run the AI A/B playtests.

Default ("single" mode): for every game and every version, run N independent trials. Each trial is a
brand-new agent session and a brand-new browser profile, so nothing carries over between trials.

"paired" mode mirrors the human protocol: each session plays both versions of one game back to back
(order counterbalanced across sessions) and rates each right after playing it.

Examples
    python agent/run_trials.py --provider openai --trials 5
    python agent/run_trials.py --provider anthropic --model claude-sonnet-5-5 --games 2048 retroban
    python agent/run_trials.py --provider mock --trials 1          # offline smoke test, no API key
"""
import argparse
import csv
import functools
import http.server
import json
import random
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from games import GAMES, VERSIONS  # noqa: E402


def load_dotenv(path=ROOT / ".env"):
    """Read KEY=VALUE lines from .env (e.g. OPENAI_API_KEY, OPENAI_MODEL) without overriding real env vars."""
    import os
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip().removeprefix("export ").strip(), v.strip().strip('"').strip("'"))


load_dotenv()
from playtester import PlaytestSession  # noqa: E402

CSV_FIELDS = ["trial_id", "mode", "game", "version", "position_in_session", "trial_index", "provider", "model",
              "engagement", "functionality", "continue_playing", "total",
              "actions_used", "finish_reason", "engagement_reason", "functionality_pros",
              "functionality_cons", "continue_reason", "gameplay_summary", "timestamp"]


def start_server(port):
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    handler = functools.partial(Quiet, directory=str(ROOT))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--provider", choices=["openai", "anthropic", "mock"], default="openai")
    ap.add_argument("--model", default=None, help="model id (default: $OPENAI_MODEL, else gpt-5.4-mini / claude-sonnet-5-5)")
    ap.add_argument("--games", nargs="+", default=list(GAMES), choices=list(GAMES))
    ap.add_argument("--trials", type=int, default=5, help="trials per version (single) or sessions per order (paired)")
    ap.add_argument("--mode", choices=["single", "paired"], default="single")
    ap.add_argument("--max-actions", type=int, default=40, help="action budget per game play")
    ap.add_argument("--port", type=int, default=8777)
    ap.add_argument("--out", default=str(ROOT / "results"))
    ap.add_argument("--seed", type=int, default=2026, help="seed for the (shuffled) trial schedule")
    ap.add_argument("--headed", action="store_true", help="show the browser window")
    args = ap.parse_args()

    out = Path(args.out)
    sessions_dir = out / "ai_sessions"
    sessions_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out / ("ai_ratings.csv" if args.mode == "single" else "ai_ratings_paired.csv")

    # Build the schedule. Shuffled so that time-of-run / API drift is not confounded with version.
    schedule = []
    for g in args.games:
        for t in range(1, args.trials + 1):
            if args.mode == "single":
                for v in VERSIONS:
                    schedule.append((g, [v], t))
            else:
                schedule.append((g, ["original", "modified"], t))
                schedule.append((g, ["modified", "original"], t))
    random.Random(args.seed).shuffle(schedule)

    done = set()
    if csv_path.exists():
        with csv_path.open() as f:
            done = {r["trial_id"] for r in csv.DictReader(f)}

    srv = start_server(args.port)
    base = f"http://127.0.0.1:{args.port}"
    print(f"Serving {ROOT} at {base}; {len(schedule)} sessions scheduled -> {csv_path}")

    new_file = not csv_path.exists()
    with csv_path.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        if new_file:
            w.writeheader()
        for n, (g, order, t) in enumerate(schedule, 1):
            trial_id = f"{args.mode}-{g}-{'-'.join(order)}-t{t}"
            if trial_id in done:
                print(f"[{n}/{len(schedule)}] {trial_id}: already done, skipping")
                continue
            print(f"[{n}/{len(schedule)}] {trial_id}")
            info = GAMES[g]
            plays = [(f"{base}/{info['path'].format(version=v)}", info["title"], f"p{i + 1}")
                     for i, v in enumerate(order)]
            session = PlaytestSession(args.provider, args.model, base, sessions_dir / trial_id,
                                      max_actions=args.max_actions, headless=not args.headed)
            try:
                ratings, meta = session.run(plays)
            except Exception as e:
                msg = str(e).lower()
                if "insufficient_quota" in msg or "no credits" in msg or "invalid_api_key" in msg:
                    print(f"    STOPPED: {e}\n    Fix billing/key, then re-run the same command; "
                          "finished trials are kept and skipped.")
                    break
                print(f"    FAILED: {type(e).__name__}: {e}  (re-run the command to retry)")
                continue
            (sessions_dir / trial_id / "session.json").write_text(json.dumps(
                {"trial_id": trial_id, "game": g, "order": order, "meta": meta}, indent=2))
            for pos, (v, r) in enumerate(zip(order, ratings), 1):
                row = {k: r.get(k, "") for k in CSV_FIELDS}
                row.update(trial_id=trial_id, mode=args.mode, game=g, version=v, position_in_session=pos,
                           trial_index=t, provider=args.provider, model=meta["model"],
                           total=r["engagement"] + r["functionality"] + r["continue_playing"],
                           timestamp=datetime.now().isoformat(timespec="seconds"))
                w.writerow(row)
                print(f"    {v:9s} E={r['engagement']} F={r['functionality']} C={r['continue_playing']}"
                      f"  ({r['actions_used']} actions, {meta['seconds']}s)")
            f.flush()
    srv.shutdown()
    print("Done.")


if __name__ == "__main__":
    main()
