#!/usr/bin/env python3
"""Figures for the report. Reads results/ai_ratings.csv and human_study/responses/*.csv."""
import glob
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "report" / "figures"
OUT.mkdir(parents=True, exist_ok=True)
GAMES = ["water-sort", "gem-match", "2048", "retroban"]
TITLES = {"water-sort": "Water Sort", "gem-match": "Gem Match", "2048": "2048", "retroban": "Retroban"}
COL = {"original": "#257de0", "modified": "#f47230"}  # validated categorical slots 1 and 2
INK, MUTED, GRID = "#1d1d1f", "#6b6b70", "#e7e7e7"

fam = "Inter" if any("Inter" in f.name for f in font_manager.fontManager.ttflist) else "DejaVu Sans"
plt.rcParams.update({"font.family": fam, "font.size": 9, "axes.edgecolor": "#c9c9c9", "axes.labelcolor": INK,
                     "xtick.color": MUTED, "ytick.color": MUTED, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.titleweight": "semibold", "axes.titlesize": 10})


def load():
    ai = pd.read_csv(ROOT / "results" / "ai_ratings.csv")
    hu = pd.concat([pd.read_csv(f) for f in sorted(glob.glob(str(ROOT / "human_study" / "responses" / "*.csv")))])
    for d in (ai, hu):
        d["total"] = d.engagement + d.functionality + d.continue_playing
    return ai, hu


def dots(ax, df, title):
    """Raw totals as dots (stacked sideways when tied) with a mean tick, per game and version."""
    for gi, g in enumerate(GAMES):
        for vi, v in enumerate(("original", "modified")):
            vals = df[(df.game == g) & (df.version == v)].total.sort_values().tolist()
            x0 = gi + (-0.2 if vi == 0 else 0.2)
            seen = {}
            for val in vals:  # tied scores fan out sideways so every rating stays visible
                k = seen.get(val, 0)
                seen[val] = k + 1
                off = 0.055 * ((k + 1) // 2) * (1 if k % 2 else -1)
                ax.scatter(x0 + off, val, s=30, color=COL[v], edgecolor="white", linewidth=1.2, zorder=3)
            if vals:
                m = float(np.mean(vals))
                ax.plot([x0 - 0.15, x0 + 0.15], [m, m], color=INK, lw=2, solid_capstyle="round", zorder=4)
            n = len(vals)
            ax.text(x0, 0.6, f"n={n}", ha="center", va="bottom", fontsize=7, color=MUTED)
    ax.set_xticks(range(len(GAMES)), [TITLES[g] for g in GAMES])
    ax.set_ylim(0, 31)
    ax.set_yticks([0, 5, 10, 15, 20, 25, 30])
    ax.set_xlim(-0.6, len(GAMES) - 0.4)
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    ax.set_title(title, loc="left")
    ax.tick_params(axis="x", length=0)


def fig_totals(ai, hu):
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.1), sharey=True)
    dots(axes[0], hu, "Human players")
    dots(axes[1], ai, "AI agent (gpt-4o-mini)")
    axes[0].set_ylabel("Total score (out of 30)")
    handles = [plt.Line2D([], [], marker="o", ls="", color=COL[v], markeredgecolor="white", markersize=7, label=v.capitalize())
               for v in ("original", "modified")]
    handles.append(plt.Line2D([], [], color=INK, lw=2, label="Mean"))
    fig.legend(handles=handles, loc="upper right", ncol=3, frameon=False, bbox_to_anchor=(0.99, 1.02), fontsize=8.5)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig.savefig(OUT / "fig_totals.png", dpi=220)
    plt.close(fig)


def fig_slopes(hu):
    fig, axes = plt.subplots(1, 4, figsize=(7.2, 2.5), sharey=True)
    for ax, g in zip(axes, GAMES):
        p = hu[hu.game == g].pivot_table(index="player_id", values="total", columns="version")
        first = hu[(hu.game == g) & (hu.position == 1)].set_index("player_id").version
        for pid, r in p.iterrows():
            ax.plot([0, 1], [r.original, r.modified], color="#9a9aa0", lw=1.4, zorder=2)
            ax.scatter([0], [r.original], s=22, color=COL["original"], edgecolor="white", linewidth=1, zorder=3)
            ax.scatter([1], [r.modified], s=22, color=COL["modified"], edgecolor="white", linewidth=1, zorder=3)
        # label players at the right end; players with identical scores share one label
        groups = {}
        for pid, r in p.iterrows():
            groups.setdefault(r.modified, []).append(pid)
        last = -99
        for y in sorted(groups):
            yy = max(y, last + 1.5)
            last = yy
            ax.text(1.08, yy, " ".join(sorted(groups[y])), fontsize=6.5, color=MUTED, va="center")
        ax.set_xticks([0, 1], ["Orig.", "Mod."])
        ax.set_xlim(-0.25, 1.55)
        ax.set_ylim(0, 31)
        ax.set_title(TITLES[g], loc="left")
        ax.grid(axis="y", color=GRID, lw=0.8)
        ax.set_axisbelow(True)
        ax.tick_params(axis="x", length=0)
    axes[0].set_ylabel("Total (out of 30)")
    fig.tight_layout()
    fig.savefig(OUT / "fig_slopes.png", dpi=220)
    plt.close(fig)


def crops():
    """Tighter crops of the Retroban start screens for the modifications figure."""
    for v, box in (("original", (300, 600, 1700, 1100)), ("modified", (240, 20, 1760, 1460))):
        src = OUT / f"retroban_{v}.png"
        if src.exists():
            Image.open(src).crop(box).save(OUT / f"retroban_{v}_crop.png")


if __name__ == "__main__":
    ai, hu = load()
    fig_totals(ai, hu)
    fig_slopes(hu)
    crops()
    print("figures written to", OUT)
