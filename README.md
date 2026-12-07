# AI Agents as Playtesters

Can an LLM agent stand in for human A/B testers? Each of four browser mini-games has an **original** and a **modified** version that differ in exactly one design element. Six human players and an LLM agent (OpenAI `gpt-4o-mini`) rated both versions on engagement, functionality and willingness to continue playing (1–10 each, total out of 30). The report compares the two.

**Report:** [`report/Anashkina_Yulia_Bonus_Report.pdf`](report/Anashkina_Yulia_Bonus_Report.pdf)

## Repository layout

```
games/                       the four games, each with original/ and modified/ (self-contained)
  water-sort/  gem-match/  2048/  retroban/
agent/                       the AI playtesting agent (Python + Playwright + OpenAI API)
  playtester.py              one agent session: screenshot -> LLM -> click/keys loop, then ratings; holds all prompts
  llm.py                     model adapters (OpenAI, Anthropic, offline mock)
  run_trials.py              runs every trial in a fresh session; writes results/
  games.py                   game registry
data/                        ALL SCORES, clearly labelled (start here)
  human_scores.csv           6 participants (P1–P6) x 4 games x 2 versions, with which version each played first
  ai_scores.csv              AI trials (Trial 1–5) per game and version, all three ratings + the agent's reasons
results/
  ai_ratings.csv             raw AI output from run_trials.py
  ai_sessions/<trial>/       full log of every AI session (transcript.json: prompts, every action, ratings)
  analysis/                  summary tables, statistical tests, per-trial coding of what the agent did
human_study/
  make_assignments.py        random counterbalanced play order (seed 42)
  assignments.csv            play order per participant and game (anonymous IDs)
  responses/ratings_P*.csv   raw rating files exported by the study page
study.html                   page the human participants used (versions shown only as "Version 1 / 2")
analysis/
  analyze.py                 human vs AI tables, tests, agreement, order effects
  export_scores.py           builds data/*.csv from the raw results
report/                      report PDF and the scripts/figures that build it
index.html                   links to every game version (for the experimenter)
```

## The four modifications

Each change is marked `A/B MODIFICATION` in the code; `diff -r games/<game>/original games/<game>/modified` shows it in full.

| Game | Element changed | Original | Modified |
|---|---|---|---|
| Water Sort | Visual feedback / usability | Selected tube lifts 10 px with a faint white border | Thick yellow outline, yellow tint and pulsing glow on the selected tube |
| Gem Match | Difficulty / resources | 20 moves per board | 30 moves per board |
| 2048 | Instructions | One-sentence "How to play" | Numbered rules (goal, move, merge, new tile, game over), worked example row, tip |
| Retroban (Sokoban) | Instructions / tutorial | Start screen says only "Welcome to Retroban!"; short help behind the H key | Start screen and help explain the goal, show a sprite legend, and state the push-only / one-box / undo rules |

Two things were changed in **both** versions: Water Sort's third-party analytics call was disabled, and Retroban's level archive was trimmed to the two collections it uses (`Novoban`, the default, and `LearningSokoban`).

Upstream sources (commit used): Water Sort `mashukui/web-games@b718ed3`, Gem Match `gamelabz/html5-game-match-3@54013e7`, 2048 `Hanazar-Games/2048-Original@d562362`, Retroban `607011/Retroban@4769498`.

## Models, tools and prompts

| Role | Model / tool |
|---|---|
| Building the modified games, the agent and the analysis code | Claude (Anthropic, Claude Opus 5.5), in a separate session from the A/B testing |
| AI A/B tester | OpenAI **gpt-4o-mini** via the Chat Completions API with function calling |
| Browser automation | Playwright + headless Chromium, 1000×800 viewport |
| Analysis | Python (pandas, SciPy, matplotlib) |

**How the agent plays.** Each trial is a brand-new agent session and a brand-new browser profile, so no memory, ratings or saved game state carry over. The agent receives a neutral system prompt and a screenshot (scaled to 800×640). It is told only the game's name: never that it is in an A/B test, which version it is playing, or what changed, and it never sees URLs or folder names. It acts with the tools `click(x, y)`, `press_keys([...])`, `scroll(dy)` and `wait(ms)`, receives a new screenshot after each action, and stops when it calls `finish_playing` or after 40 actions. A forced `submit_ratings` call then collects engagement (1–10), functionality pros, cons and score (1–10), and willingness to continue (1–10), each with reasons.

**Prompts.** The exact prompts are defined in [`agent/playtester.py`](agent/playtester.py) (`SYSTEM_PROMPT`, `RATING_PROMPT`, `RATING_TOOL`) and reproduced in Appendix A of the report. Every message sent to and received from the model is stored per trial in `results/ai_sessions/<trial>/transcript.json`.

## Data

- **Human scores:** `data/human_scores.csv`. Participants are identified only by anonymous IDs (P1–P6). Every participant played both versions of all four games. For each game, three were randomly assigned to play the original first and three the modified first (`human_study/assignments.csv`, seed 42). The column `version_played_first` records this.
- **AI scores:** `data/ai_scores.csv`. One row per trial (labelled Trial 1 to Trial 5 for each game and version) with all three 1–10 ratings, the total, the agent's stated reasons, and the folder holding that trial's full log.
- The agent's screenshots (about 1,000 PNGs, 130 MB) are not stored in the repository. The logs keep every action and response, and the report includes the relevant final screenshots' findings (`results/analysis/ai_progress_coding.csv`).

## Reproducing the experiments

Requires Python 3.10+.

```bash
pip install -r requirements.txt
python3 -m playwright install chromium
```

**1. AI trials.** Create a file named `.env` in the repository root (it is git-ignored; no API key is stored in this repository):

```
OPENAI_API_KEY=<your key>
OPENAI_MODEL=gpt-4o-mini
```

```bash
python3 agent/run_trials.py --provider openai --trials 5
```

This runs 4 games × 2 versions × 5 trials = 40 sessions in a shuffled order (seed 2026), writing `results/ai_ratings.csv` and `results/ai_sessions/`. Finished trials are skipped, so the command is safe to re-run. `--headed` shows the browser; `--provider mock` is a free offline test of the harness.

**2. Human study.**

```bash
python3 human_study/make_assignments.py --players P1 P2 P3 P4 P5 P6 --seed 42
python3 -m http.server 8000          # then open http://localhost:8000/study.html
```

Each participant selects their ID, plays every version in their assigned order (at least 90 s each, about 3 minutes suggested), rates it immediately, and downloads a CSV at the end, which goes into `human_study/responses/`. The page clears saved boards and best scores between versions.

**3. Analysis, data tables and report.**

```bash
python3 analysis/export_scores.py     # data/human_scores.csv, data/ai_scores.csv
python3 analysis/analyze.py           # results/analysis/
python3 report/make_figures.py && python3 report/build_report.py
```
