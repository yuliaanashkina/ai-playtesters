#!/usr/bin/env python3
"""Compare AI-agent and human ratings for the original vs modified version of each game.

Inputs (defaults):
  results/ai_ratings.csv                AI trials from agent/run_trials.py (single mode)
  human_study/responses/*.csv           one CSV per participant, downloaded from study.html
                                        (or a single filled-in human_study/human_ratings.csv)
  human_study/assignments.csv           play order, used to check the data

Outputs (results/analysis/):
  all_ratings_long.csv     every rating, AI + human, one row per (rater, game, version)
  summary.csv              mean / SD / n per source x game x version x metric
  effects.csv              modified - original per source x game x metric, tests, direction agreement
  order_effects.csv        human deltas split by which version was played first
  results.md               the tables above in Markdown, ready to paste into the report
  fig_totals.png           total score (out of 30) by game, version and source
  fig_metrics.png          each metric separately
"""
import argparse
import glob
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "agent"))
from games import GAMES  # noqa: E402

METRICS = ["engagement", "functionality", "continue_playing"]
LABELS = {"engagement": "Engagement", "functionality": "Functionality", "continue_playing": "Continue", "total": "Total /30"}


def load_ai(path):
    df = pd.read_csv(path)
    df = df.rename(columns={"trial_id": "rater"})
    df["source"] = "AI"
    df["position"] = df.get("position_in_session", 1)
    return df[["source", "rater", "game", "version", "position"] + METRICS]


def load_humans(paths):
    frames = [pd.read_csv(p) for p in paths]
    df = pd.concat(frames, ignore_index=True).dropna(subset=METRICS)
    df = df.drop_duplicates(subset=["player_id", "game", "version"], keep="last")
    df["source"] = "Human"
    df["rater"] = df["player_id"]
    return df[["source", "rater", "game", "version", "position"] + METRICS]


def fmt(m, s, n):
    return f"{m:.2f} ± {s:.2f} (n={n})" if n > 1 else (f"{m:.2f} (n=1)" if n == 1 else "–")


def md_table(df):
    cols = list(df.columns)
    out = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for _, r in df.iterrows():
        out.append("| " + " | ".join(str(r[c]) for c in cols) + " |")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ai", default=str(ROOT / "results" / "ai_ratings.csv"))
    ap.add_argument("--humans", nargs="*", default=None)
    ap.add_argument("--assignments", default=str(ROOT / "human_study" / "assignments.csv"))
    ap.add_argument("--out", default=str(ROOT / "results" / "analysis"))
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    parts, notes = [], []
    if Path(args.ai).exists():
        parts.append(load_ai(args.ai))
    else:
        notes.append(f"No AI ratings found at {args.ai}.")
    hpaths = args.humans
    if hpaths is None:
        hpaths = sorted(glob.glob(str(ROOT / "human_study" / "responses" / "*.csv")))
        single = ROOT / "human_study" / "human_ratings.csv"
        if not hpaths and single.exists():
            hpaths = [str(single)]
    if hpaths:
        parts.append(load_humans(hpaths))
    else:
        notes.append("No human ratings found (human_study/responses/*.csv).")
    if not parts:
        sys.exit("Nothing to analyse. " + " ".join(notes))

    df = pd.concat(parts, ignore_index=True)
    df["total"] = df[METRICS].sum(axis=1)
    df["game"] = pd.Categorical(df["game"], categories=list(GAMES), ordered=True)
    df.to_csv(out / "all_ratings_long.csv", index=False)
    allm = METRICS + ["total"]

    # ---------------- checks
    if "Human" in df.source.values:
        h = df[df.source == "Human"]
        cnt = h.groupby(["rater", "game"], observed=True).version.nunique()
        missing = cnt[cnt < 2]
        if len(missing):
            notes.append("Players missing a version: " + ", ".join(f"{r}/{g}" for r, g in missing.index))
        if Path(args.assignments).exists():
            a = pd.read_csv(args.assignments)
            firsts = h[h.position == 1][["rater", "game", "version"]].astype(str)
            m = firsts.merge(a.astype(str), left_on=["rater", "game"], right_on=["player_id", "game"], how="left")
            bad = m[m.version != m.first_version]
            if len(bad):
                notes.append("Play order differs from assignments.csv for: "
                             + ", ".join(f"{r}/{g}" for r, g in zip(bad.rater, bad.game)))
        n_players = h.rater.nunique()
        if n_players != 6:
            notes.append(f"Expected 6 human players, found {n_players}.")

    # ---------------- summary
    long = df.melt(id_vars=["source", "rater", "game", "version", "position"], value_vars=allm, var_name="metric")
    summ = (long.groupby(["source", "game", "version", "metric"], observed=True).value
            .agg(["mean", "std", "count"]).reset_index())
    summ.to_csv(out / "summary.csv", index=False)

    # ---------------- effects (modified - original)
    rows = []
    for (src, g), sub in df.groupby(["source", "game"], observed=True):
        for m in allm:
            o = sub[sub.version == "original"].set_index("rater")[m]
            d = sub[sub.version == "modified"].set_index("rater")[m]
            row = {"source": src, "game": g, "metric": m, "orig_mean": o.mean(), "mod_mean": d.mean(),
                   "delta": d.mean() - o.mean(), "n_orig": len(o), "n_mod": len(d)}
            if src == "Human":  # within-subject: paired tests
                pair = pd.concat([o, d], axis=1, keys=["o", "d"]).dropna()
                diff = pair.d - pair.o
                row["test"] = "paired t / Wilcoxon"
                row["p_t"] = stats.ttest_rel(pair.d, pair.o).pvalue if len(pair) > 1 and diff.std() > 0 else np.nan
                try:
                    row["p_wilcoxon"] = stats.wilcoxon(diff).pvalue if (diff != 0).any() else np.nan
                except ValueError:
                    row["p_wilcoxon"] = np.nan
                sd = diff.std(ddof=1)
                row["effect_size_dz"] = diff.mean() / sd if sd and sd > 0 else np.nan
            else:  # AI single mode: independent sessions
                row["test"] = "Welch t / Mann-Whitney"
                both = len(o) > 1 and len(d) > 1
                row["p_t"] = stats.ttest_ind(d, o, equal_var=False).pvalue if both and (o.std() > 0 or d.std() > 0) else np.nan
                row["p_wilcoxon"] = stats.mannwhitneyu(d, o).pvalue if both and not (o.nunique() == 1 and d.nunique() == 1 and o.iloc[0] == d.iloc[0]) else np.nan
                pooled = np.sqrt((o.var(ddof=1) + d.var(ddof=1)) / 2) if both else np.nan
                row["effect_size_d"] = (d.mean() - o.mean()) / pooled if pooled and pooled > 0 else np.nan
            rows.append(row)
    eff = pd.DataFrame(rows)
    eff.to_csv(out / "effects.csv", index=False)

    # ---------------- AI vs human agreement
    agree_rows, corr_rows = [], []
    if {"AI", "Human"} <= set(df.source):
        piv = eff.pivot_table(index=["game", "metric"], columns="source", values="delta", observed=True).reset_index()
        piv["mi"] = piv.metric.map(allm.index)
        piv["gi"] = piv.game.astype(str).map(list(GAMES).index)
        piv = piv.sort_values(["gi", "mi"])
        sign = lambda x: "+" if x > 0.25 else ("−" if x < -0.25 else "0")  # |Δ| ≤ 0.25 counts as no change
        for _, r in piv.iterrows():
            agree_rows.append({"Game": GAMES[r.game]["title"], "Metric": LABELS[r.metric],
                               "AI Δ": f"{r.AI:+.2f}", "Human Δ": f"{r.Human:+.2f}",
                               "Same direction?": "yes" if sign(r.AI) == sign(r.Human) else "no",
                               "Gap in Δ": f"{abs(r.AI - r.Human):.2f}"})
        cell = summ.pivot_table(index=["game", "version", "metric"], columns="source", values="mean", observed=True).reset_index()
        for m in allm:
            c = cell[cell.metric == m].dropna()
            if len(c) >= 3:
                pr = stats.pearsonr(c.AI, c.Human)
                sr = stats.spearmanr(c.AI, c.Human)
                corr_rows.append({"Metric": LABELS[m], "cells": len(c), "Pearson r": f"{pr.statistic:.2f}",
                                  "Spearman ρ": f"{sr.statistic:.2f}",
                                  "Mean AI − Human (bias)": f"{(c.AI - c.Human).mean():+.2f}"})

    # ---------------- order effects (humans)
    ord_rows = []
    if "Human" in df.source.values:
        h = df[df.source == "Human"]
        first = h[h.position == 1][["rater", "game", "version"]].rename(columns={"version": "first"})
        hh = h.merge(first, on=["rater", "game"])
        for (g, f), sub in hh.groupby(["game", "first"], observed=True):
            o = sub[sub.version == "original"].set_index("rater").total
            d = sub[sub.version == "modified"].set_index("rater").total
            ord_rows.append({"Game": GAMES[g]["title"], "Played first": f, "n": sub.rater.nunique(),
                             "Original total": f"{o.mean():.2f}", "Modified total": f"{d.mean():.2f}",
                             "Δ (mod − orig)": f"{d.mean() - o.mean():+.2f}"})
        pos = h.groupby("position").total.mean()
        notes.append("Human mean total by position: " + ", ".join(f"played {'1st' if k == 1 else '2nd'} = {v:.2f}" for k, v in pos.items()))
    pd.DataFrame(ord_rows).to_csv(out / "order_effects.csv", index=False)

    # ---------------- markdown
    md = ["# Results\n"]
    if notes:
        md.append("**Data notes:** " + " ".join(notes) + "\n")
    for src in [s for s in ("AI", "Human") if s in df.source.values]:
        tb = []
        for g in GAMES:
            for v in ("original", "modified"):
                rec = {"Game": GAMES[g]["title"], "Version": v}
                for m in allm:
                    s = summ[(summ.source == src) & (summ.game == g) & (summ.version == v) & (summ.metric == m)]
                    rec[LABELS[m]] = fmt(s["mean"].iloc[0], s["std"].fillna(0).iloc[0], int(s["count"].iloc[0])) if len(s) else "–"
                tb.append(rec)
        md += [f"## {src} ratings (mean ± SD)\n", md_table(pd.DataFrame(tb)), ""]
    md.append("## Effect of each modification (modified − original)\n")
    e2 = eff.copy()
    e2["Game"] = e2.game.map(lambda g: GAMES[g]["title"])
    e2["Metric"] = e2.metric.map(LABELS)
    e2["Δ"] = e2.delta.map(lambda x: f"{x:+.2f}")
    e2["p (t)"] = e2.p_t.map(lambda x: "–" if pd.isna(x) else f"{x:.3f}")
    e2["p (rank)"] = e2.p_wilcoxon.map(lambda x: "–" if pd.isna(x) else f"{x:.3f}")
    md += [md_table(e2[["source", "Game", "Metric", "Δ", "p (t)", "p (rank)"]].rename(columns={"source": "Source"})), "",
           "_Humans: paired t-test and Wilcoxon signed-rank (n = 6, within-subject). "
           "AI: Welch t-test and Mann-Whitney U (independent sessions). With samples this small, p-values are indicative only._\n"]
    if agree_rows:
        md += ["## Human–AI agreement on the direction of each effect\n", md_table(pd.DataFrame(agree_rows)),
               "", "_Direction uses a ±0.25 dead-band: smaller changes count as 'no change' (0)._\n"]
        agree = sum(r["Same direction?"] == "yes" for r in agree_rows)
        md.append(f"Directional agreement: **{agree}/{len(agree_rows)}** game × metric comparisons.\n")
    if corr_rows:
        md += ["## Do AI and human averages track each other? (8 game-version cells)\n", md_table(pd.DataFrame(corr_rows)), ""]
    if ord_rows:
        md += ["## Order effects (humans)\n", md_table(pd.DataFrame(ord_rows)), ""]
    md += ["![Total scores](fig_totals.png)\n", "![Per-metric scores](fig_metrics.png)\n"]
    (out / "results.md").write_text("\n".join(md))

    # ---------------- figures
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False})
    colors = {"original": "#9aa5b1", "modified": "#2f5bea"}
    sources = [s for s in ("AI", "Human") if s in df.source.values]

    def bars(ax, metric, src, ylim):
        x = np.arange(len(GAMES))
        for i, v in enumerate(("original", "modified")):
            s = summ[(summ.source == src) & (summ.metric == metric) & (summ.version == v)].set_index("game").reindex(list(GAMES))
            ax.bar(x + (i - 0.5) * 0.38, s["mean"], 0.36, yerr=s["std"], capsize=3, color=colors[v], label=v,
                   error_kw={"elinewidth": 1, "alpha": .7})
        ax.set_xticks(x, [GAMES[g]["title"].split(" (")[0] for g in GAMES])
        ax.set_ylim(0, ylim)
        ax.grid(axis="y", alpha=.25)

    fig, axes = plt.subplots(1, len(sources), figsize=(5.2 * len(sources), 3.6), squeeze=False)
    for ax, src in zip(axes[0], sources):
        bars(ax, "total", src, 30)
        ax.set_title(f"{src}: total score (out of 30)")
    axes[0][0].legend(frameon=False, loc="upper left")
    fig.tight_layout()
    fig.savefig(out / "fig_totals.png", dpi=200)

    fig, axes = plt.subplots(len(sources), 3, figsize=(13, 3.3 * len(sources)), squeeze=False)
    for r, src in enumerate(sources):
        for c, m in enumerate(METRICS):
            bars(axes[r][c], m, src, 10)
            axes[r][c].set_title(f"{src}: {LABELS[m]}")
    axes[0][0].legend(frameon=False, loc="lower left")
    fig.tight_layout()
    fig.savefig(out / "fig_metrics.png", dpi=200)

    print((out / "results.md").read_text())
    print(f"\nWrote outputs to {out}")


if __name__ == "__main__":
    main()
