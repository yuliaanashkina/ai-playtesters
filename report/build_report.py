#!/usr/bin/env python3
"""Build the (short) project report PDF from the data in this repository.

    python3 report/build_report.py      # writes report/report.html and report/<name>.pdf
"""
import glob
from pathlib import Path

import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent
AUTHOR = "Yulia Anashkina"
PDF_NAME = "Anashkina_Yulia_Bonus_Report.pdf"
G = ["water-sort", "gem-match", "2048", "retroban"]
T = {"water-sort": "Water Sort", "gem-match": "Gem Match", "2048": "2048", "retroban": "Retroban"}
M = ["engagement", "functionality", "continue_playing"]

ai = pd.read_csv(ROOT / "results" / "ai_ratings.csv")
hu = pd.concat([pd.read_csv(f) for f in sorted(glob.glob(str(ROOT / "human_study" / "responses" / "*.csv")))])
asg = pd.read_csv(ROOT / "human_study" / "assignments.csv")
cod = pd.read_csv(ROOT / "results" / "analysis" / "ai_progress_coding.csv")
for d in (ai, hu):
    d["total"] = d[M].sum(axis=1)


def mean(d, g, v, m="total"):
    return d[(d.game == g) & (d.version == v)][m].mean()


def dl(d, g):
    return mean(d, g, "modified") - mean(d, g, "original")


def f(x):
    return f"{x:+.1f}".replace("-", "−")


def p_h(g):
    p = hu[hu.game == g].pivot_table(index="player_id", columns="version", values="total")
    return stats.ttest_rel(p["modified"], p["original"]).pvalue


def p_ai(g):
    o, m = (ai[(ai.game == g) & (ai.version == v)].total for v in ("original", "modified"))
    return stats.ttest_ind(m, o, equal_var=False).pvalue


def prefs(g):
    p = hu[hu.game == g].pivot_table(index="player_id", columns="version", values="total")
    d = p["modified"] - p["original"]
    return f"{(d > 0).sum()} higher, {(d < 0).sum()} lower, {(d == 0).sum()} same"


def got_in(g, v):
    c = cod[(cod.game == g) & (cod.version == v)]
    return (c.got_into_game == "yes").sum()


first = {g: ", ".join(sorted(asg[(asg.game == g) & (asg.first_version == "original")].player_id)) for g in G}
same = sum((dl(hu, g) > 0) == (dl(ai, g) > 0) for g in G)
rb_in = ai[(ai.game == "retroban") & (ai.version == "modified")].merge(cod[["trial_id", "got_into_game"]], on="trial_id")
rb_in_tot = ", ".join(str(x) for x in sorted(rb_in[rb_in.got_into_game == "yes"].total))
rb_out_tot = ", ".join(str(x) for x in sorted(rb_in[rb_in.got_into_game == "no"].total))
med = hu.play_seconds.median()

rows = ""
for g in G:
    for v in ("original", "modified"):
        h = [mean(hu, g, v, m) for m in M + ["total"]]
        a = [mean(ai, g, v, m) for m in M + ["total"]]
        rows += (f"<tr><td>{T[g] if v == 'original' else ''}</td><td>{v}</td>"
                 + "".join(f"<td>{x:.1f}</td>" for x in h[:3]) + f"<td class='tot'>{h[3]:.1f}</td>"
                 + "".join(f"<td>{x:.1f}</td>" for x in a[:3]) + f"<td class='tot'>{a[3]:.1f}</td></tr>")

HTML = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>AI Agents as Playtesters</title>
<style>
@page {{ size: Letter; margin: 0.8in 0.9in; }}
html {{ font-family: "Bitstream Charter", Charter, Georgia, serif; font-size: 10.8pt; line-height: 1.45; color: #1d1d1f; }}
body {{ margin: 0; background: #fff; }}
h1, h2, table, .meta {{ font-family: Inter, "Helvetica Neue", Arial, sans-serif; }}
h1 {{ font-size: 16pt; line-height: 1.25; margin: 0 0 4px; }}
.meta {{ color: #6b6b70; font-size: 9pt; margin-bottom: 14px; }}
h2 {{ font-size: 11.5pt; margin: 16px 0 5px; break-after: avoid; }}
p {{ margin: 0 0 7px; }}
ul {{ margin: 0 0 8px; padding-left: 18px; }} li {{ margin-bottom: 3px; }}
table {{ border-collapse: collapse; width: 100%; font-size: 8.6pt; margin: 6px 0 4px; break-inside: avoid; font-variant-numeric: tabular-nums; }}
th {{ font-weight: 600; text-align: right; border-bottom: 1.2px solid #1d1d1f; padding: 3px 5px; }}
th.grp {{ text-align: center; border-bottom: 1px solid #b8b8bd; }}
td {{ text-align: right; border-bottom: 1px solid #e2e2e5; padding: 2.5px 5px; }}
td:nth-child(-n+2), th:nth-child(-n+2) {{ text-align: left; }}
td.tot {{ font-weight: 600; }}
.note {{ font-family: Inter, Arial, sans-serif; font-size: 8.2pt; color: #6b6b70; margin: 2px 0 10px; }}
code {{ font-family: "DejaVu Sans Mono", monospace; font-size: 8.6pt; }}
</style></head><body>

<h1>AI Agents as Playtesters: Comparing an LLM Agent with Human A/B Testers on Four Browser Games</h1>
<div class="meta">{AUTHOR} · December 2026</div>

<p><b>Summary.</b> I changed one design element in each of four browser games. Six human players and an LLM agent (GPT-4o-mini, 5 trials per version) then rated the original and modified versions. The changes moved human ratings only slightly (at most 1.8 points out of 30, none statistically reliable). The agent's preferred version matched the humans' in {same} of 4 games, but its logs show the agreement was not based on the design changes. It rarely got past start screens, never made a successful swap in the modified Gem Match, and never saw the new 2048 instructions. Its ratings mainly reflected whether it could operate the game.</p>

<h2>1. Game modifications</h2>
<ul>
<li><b>Water Sort (visual feedback):</b> the selected tube gets a thick yellow outline, tint and pulsing glow, instead of a 10-pixel lift with a faint border.</li>
<li><b>Gem Match (difficulty):</b> 30 moves per board instead of 20.</li>
<li><b>2048 (instructions):</b> the one-sentence “How to play” is replaced by numbered rules, a worked merge example and a tip, in the same place below the board.</li>
<li><b>Retroban, a Sokoban game (instructions):</b> the start screen, which said only “Welcome to Retroban!”, now explains the goal, shows a picture legend (player, box, goal, wall) and states the push-only and undo rules. The help screen was updated the same way.</li>
</ul>
<p>Everything else is identical between versions. Code changes are marked <code>A/B MODIFICATION</code> in the repository.</p>

<h2>2. Experimental procedure</h2>
<p><b>AI tools and models.</b> The modified games and the agent were built with Claude (Anthropic, Claude Opus 5.5) in a separate session. The A/B tester was my own agent (<code>agent/playtester.py</code>) running OpenAI's <b>GPT-4o-mini</b> through the Chat Completions API, a different model from a different company. A Playwright-controlled Chromium browser (1000×800) showed it the game. After each screenshot it chose one action (click, key press, scroll or wait), and it stopped when it chose to or after 40 actions. Every trial was a new agent session in a new browser profile, so nothing carried over between trials. The agent was told only the game's name, never which version it was playing or that anything had changed. Its system prompt asked it to <i>“play … exactly as a first-time human player would, then rate your experience honestly”</i> and to <i>“be a candid, discerning player”</i> who bases every judgement on what actually happened. It then had to rate (i) engagement, (ii) functionality, listing pros and cons first, and (iii) willingness to continue, each from 1 to 10 with a reason. The full prompts are in <code>agent/playtester.py</code> and every session's log is in <code>results/ai_sessions/</code>. I ran 5 trials per version of each game (40 in total) in a random order.</p>
<p><b>Human A/B test.</b> Six players (P1–P6) from my own contacts, not including me, none of whom had played either version of any game, took part on December 5–7, 2026. Each played both versions of all four games on a study page that labelled the versions only “Version 1” and “Version 2”. They rated each version on the same three 1–10 questions immediately after playing it, and saved game progress was cleared between versions. For each game, three players were randomly assigned (seed 42) to play the original first. These were Water Sort {first['water-sort']}; Gem Match {first['gem-match']}; 2048 {first['2048']}; Retroban {first['retroban']}. The others played the modified version first.</p>

<h2>3. Results</h2>
<table>
<tr><th></th><th></th><th class="grp" colspan="4">Humans (n = 6 each)</th><th class="grp" colspan="4">AI agent (n = 5 each)</th></tr>
<tr><th>Game</th><th>Version</th><th>Eng.</th><th>Func.</th><th>Cont.</th><th>Total</th><th>Eng.</th><th>Func.</th><th>Cont.</th><th>Total</th></tr>
{rows}
</table>
<div class="note">Mean ratings (1–10) for engagement, functionality and willingness to continue, and the total out of 30. Every individual score, labelled by game, version, participant or trial, and order played, is in <code>data/human_scores.csv</code> and <code>data/ai_scores.csv</code> in the repository.</div>
<p>For humans, the modified version scored higher only in Retroban ({f(dl(hu, 'retroban'))}). It scored lower in Gem Match ({f(dl(hu, 'gem-match'))}), Water Sort ({f(dl(hu, 'water-sort'))}) and 2048 ({f(dl(hu, '2048'))}). No difference was statistically reliable (paired t-tests, p ≥ {min(p_h(g) for g in G):.2f}). Most players (18 of 24 player-game pairs) rated the two versions within 3 points of each other, and each average shift is driven by one or two players. The agent rated every game lower than the humans did ({abs((ai.total.mean() - hu.total.mean())):.1f} points lower on average). The gap was largest in Water Sort, where it rarely got past the start screen. On functionality, the agent's pros were generic (“responsive controls”, “clear interface”). Its cons described its own failures: an “unresponsive” start button in Water Sort and Retroban, and “no feedback when matches were made” in Gem Match. No human used the optional pros/cons comment box.</p>

<h2>4. Human–AI comparison</h2>
<p>The agent preferred the same version as the humans in {same} of 4 games. Its game logs and final screenshots, however, show that this agreement does not come from noticing the design changes:</p>
<p><b>Water Sort.</b> Humans had essentially no preference ({f(dl(hu, 'water-sort'))}; {prefs('water-sort')}), so the original selection cue was probably already clear enough. The agent also showed no preference ({f(dl(ai, 'water-sort'))}), but only because {10 - got_in('water-sort', 'original') - got_in('water-sort', 'modified')} of its 10 sessions never got past the START screen, and the other two never poured. It clicked the same wrong spot over and over, usually 120–270 pixels below the button. Only one modified-version session reached the tubes, and it never completed a pour, so the highlight could not have shaped its ratings.</p>
<p><b>Gem Match.</b> Humans slightly preferred 20 moves ({f(dl(hu, 'gem-match'))}; {prefs('gem-match')}), mostly because of one player's 10-point drop. The agent agreed in direction ({f(dl(ai, 'gem-match'))}), but it made a successful swap in only 2 of 10 sessions and none in the modified version. The size of the move budget never affected its play.</p>
<p><b>2048.</b> Humans were indifferent ({f(dl(hu, '2048'))}; {prefs('2048')}), which fits a familiar game whose new instructions sit below the board, where they are easy to miss. The agent played this game competently and preferred the original ({f(dl(ai, '2048'))}, p = {p_ai('2048'):.2f}). It never scrolled down, so it never saw the new instructions. In two modified-version sessions it even complained of “no hints” and “no tutorial or help for new players.” The difference reflects session-to-session variation, not the change.</p>
<p><b>Retroban.</b> Both groups preferred the revised instructions: humans by {f(dl(hu, 'retroban'))} ({prefs('retroban')}) and the agent by {f(dl(ai, 'retroban'))}. For the humans, the gain was largest among players who struggled with the unexplained original first. For the agent, the gap comes almost entirely from getting past the start screen. On the original screen it clicked just above “Click to start” in all 5 sessions and never got in. On the larger modified screen, where the button sits lower, it got in {got_in('retroban', 'modified')} of 5 times. Sessions that got in scored {rb_in_tot}; those that didn't scored {rb_out_tot}. Even the sessions that got in never solved level 1, though two of them claimed to have completed levels. This is the closest the agent came to responding to a design change, but the deciding factor was where the button was, not what the instructions said.</p>
<p><b>Conclusion.</b> The agent could not stand in for human testers here. Where it could not operate a game, it rated its own failure. Where it could (2048), it never encountered the change. Human effects of single-element changes were small, so a useful AI tester would need to experience each change reliably and rate consistently, and this agent did neither.</p>

<h2>5. Limitations</h2>
<ul>
<li><b>Weak agent.</b> GPT-4o-mini is a small model that often misjudged where to click. My harness also sent it screenshots scaled to 80% and asked it to convert coordinates, which probably added to the errors. A stronger computer-use model, or clicking on-screen elements directly, could produce very different AI results.</li>
<li><b>Small samples.</b> With 6 humans and 5 AI trials per version, no effect was statistically reliable, and single players drive the human averages.</li>
<li><b>Short human play.</b> Players were asked to play for about 3 minutes, but most stopped soon after the 90-second minimum (median {med:.0f} s), which may hide effects that appear later, such as running out of moves.</li>
<li><b>Different designs.</b> Humans played both versions back to back, so order effects are possible (order was counterbalanced). Each AI trial saw only one version.</li>
<li><b>Easy-to-miss changes.</b> The 2048 instructions sit below the board, and the agent sees still screenshots, so animations such as Water Sort's pulsing glow are invisible to it.</li>
</ul>
</body></html>"""

out = ROOT / "report" / "report.html"
out.write_text(HTML)
from playwright.sync_api import sync_playwright  # noqa: E402

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page()
    pg.goto(out.as_uri())
    pg.pdf(path=str(ROOT / "report" / PDF_NAME), format="Letter", print_background=True,
           margin={"top": "0.8in", "bottom": "0.8in", "left": "0.9in", "right": "0.9in"},
           display_header_footer=True, header_template="<span></span>",
           footer_template='<div style="width:100%;font:8px Arial,sans-serif;color:#8a8a90;text-align:center">'
                           '<span class="pageNumber"></span> / <span class="totalPages"></span></div>')
    b.close()
print("wrote", ROOT / "report" / PDF_NAME)
