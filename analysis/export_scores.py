#!/usr/bin/env python3
"""Write the clearly labelled score tables in data/ from the raw results.

  data/human_scores.csv  one row per participant x game x version (anonymous IDs P1-P6)
  data/ai_scores.csv     one row per AI trial (Trial 1 ... Trial 5 per game and version)

Re-run after adding AI trials:  python3 analysis/export_scores.py
"""
import csv
import glob
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GAMES = ["water-sort", "gem-match", "2048", "retroban"]
TITLE = {"water-sort": "Water Sort", "gem-match": "Gem Match", "2048": "2048", "retroban": "Retroban"}
VORDER = {"original": 0, "modified": 1}
OUT = ROOT / "data"
OUT.mkdir(exist_ok=True)

# ---------------- humans
rows = []
for f in sorted(glob.glob(str(ROOT / "human_study" / "responses" / "*.csv"))):
    with open(f, newline="") as fh:
        rows += list(csv.DictReader(fh))
first = {(r["player_id"], r["game"]): r["version"] for r in rows if r["position"] == "1"}
human = []
for r in rows:
    e, fn, c = int(r["engagement"]), int(r["functionality"]), int(r["continue_playing"])
    human.append({
        "participant_id": r["player_id"], "game": TITLE[r["game"]], "version": r["version"],
        "version_played_first": first[(r["player_id"], r["game"])],
        "played_this_version": "first" if r["position"] == "1" else "second",
        "engagement_1to10": e, "functionality_1to10": fn, "willingness_to_continue_1to10": c,
        "total_out_of_30": e + fn + c, "play_seconds": r.get("play_seconds", ""),
        "functionality_pros_cons_comment": r.get("comment", ""),
    })
human.sort(key=lambda r: (GAMES.index(next(k for k, v in TITLE.items() if v == r["game"])),
                          int(r["participant_id"][1:]), VORDER[r["version"]]))
with (OUT / "human_scores.csv").open("w", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=list(human[0]))
    w.writeheader()
    w.writerows(human)

# ---------------- AI
with (ROOT / "results" / "ai_ratings.csv").open(newline="") as fh:
    ai_raw = list(csv.DictReader(fh))
ai = []
for r in ai_raw:
    ai.append({
        "game": TITLE[r["game"]], "version": r["version"], "trial": f"Trial {r['trial_index']}",
        "model": r["model"],
        "engagement_1to10": int(r["engagement"]), "functionality_1to10": int(r["functionality"]),
        "willingness_to_continue_1to10": int(r["continue_playing"]), "total_out_of_30": int(r["total"]),
        "actions_used": r["actions_used"], "engagement_reason": r["engagement_reason"],
        "functionality_pros": r["functionality_pros"], "functionality_cons": r["functionality_cons"],
        "continue_reason": r["continue_reason"], "gameplay_summary": r["gameplay_summary"],
        "log_folder": f"results/ai_sessions/{r['trial_id']}/", "run_timestamp": r["timestamp"],
    })
ai.sort(key=lambda r: (GAMES.index(next(k for k, v in TITLE.items() if v == r["game"])),
                       VORDER[r["version"]], int(r["trial"].split()[1])))
with (OUT / "ai_scores.csv").open("w", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=list(ai[0]))
    w.writeheader()
    w.writerows(ai)

# ---------------- coverage check
print(f"data/human_scores.csv: {len(human)} rows, {len({r['participant_id'] for r in human})} participants")
print(f"data/ai_scores.csv: {len(ai)} rows")
for g in GAMES:
    for v in VORDER:
        n = sum(1 for r in ai if r["game"] == TITLE[g] and r["version"] == v)
        flag = "" if n >= 5 else f"   <-- needs {5 - n} more"
        print(f"  {TITLE[g]:10s} {v:9s} {n} AI trials{flag}")
