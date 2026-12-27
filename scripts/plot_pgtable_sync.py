"""Mean us per munmap, with the slowdown over vanilla Linux."""

import glob
import os
import re

import matplotlib.pyplot as plt
import matplotlib.ticker as mtick
import pandas as pd
from matplotlib.patches import Patch

import config
import plotting
from plotting import shade

VANILLA = "pgtable_sync_baseline"
SHARED = "pgtable_sync_norepl"
DIVERGED = "pgtable_sync_repl"
LABELS = {
    VANILLA: "Linux Vanilla",
    SHARED: "SPARe PT shared",
    DIVERGED: "SPARe PT diverged",
}
COLORS = {
    VANILLA: config.VANILLA_COLOR,
    SHARED: shade(config.SPARE_COLOR, 3),
    DIVERGED: shade(config.SPARE_COLOR, 7),
}

BAR_WIDTH = 0.22
BAR_STEP = 0.25
SPARE_X = 0.4  # vanilla stands apart from the SPARe bars


def load(directory: str) -> pd.DataFrame:
    """Mean and std of each tag over every run, in us."""
    paths = glob.glob(os.path.join(directory, "run*", "*.csv"))
    if not paths:
        return pd.DataFrame()
    df = pd.concat([pd.read_csv(path) for path in paths], ignore_index=True)
    return df.groupby("tag")["elapsed_ms"].agg(["mean", "std"]) * 1000


def bars_of(df: pd.DataFrame) -> list:
    """(tag, tick label, x): the shared area, then the diverged one swept over
    the nodes running threads, all of them last."""
    bars = [(VANILLA, "shared", 0.0), (SHARED, "shared", SPARE_X)]
    nodes = sorted(
        int(tag.removeprefix(f"{DIVERGED}_")[:-1])
        for tag in df.index
        if re.fullmatch(rf"{DIVERGED}_\d+n", tag)
    )
    swept = [
        (f"{DIVERGED}_{n}n", f"{n}-nd{'s' if n > 1 else ''}") for n in nodes
    ]
    for i, (tag, label) in enumerate([*swept, (DIVERGED, "all")]):
        bars.append((tag, label, SPARE_X + BAR_STEP * (i + 1)))
    return bars


def draw_bar(ax, df, tag: str, x: float, width: float, value_y, size: float):
    """One bar, with its slowdown at value_y(mean, std)."""
    mean, std = df.loc[tag]
    color = COLORS[re.sub(r"_\d+n$", "", tag)]
    ax.bar(
        *(x, mean),
        width=width,
        yerr=std,
        capsize=1.5,
        color=color,
        edgecolor=color,
        error_kw=dict(lw=0.4, capthick=0.4),
        zorder=2,
    )
    if tag != VANILLA:
        ax.text(
            *(x, value_y(mean, std), f"x{mean / df.loc[VANILLA, 'mean']:.2f}"),
            ha="center",
            va="bottom",
            fontsize=size,
            zorder=3,
        )


def draw(ax, df: pd.DataFrame, ylabel: str, tick_size: float):
    bars = bars_of(df)
    tallest = df.loc[[tag for tag, _, _ in bars]].sum(axis=1).max()
    for tag, _, x in bars:
        draw_bar(
            *(ax, df, tag, x, BAR_WIDTH),
            lambda mean, std: mean + std + tallest * 0.04,
            6,
        )
    plotting.dotted_grid(ax)
    ax.set_xticks([x for _, _, x in bars])
    ax.set_xticklabels([label for _, label, _ in bars], fontsize=tick_size)
    ax.tick_params(axis="x", length=2, pad=1)
    if ylabel:
        ax.set_ylabel(ylabel, fontsize=7, labelpad=1)
    ax.tick_params(axis="y", labelsize=6, length=2, pad=1)
    ax.yaxis.set_major_locator(mtick.MaxNLocator(nbins=3))
    ax.set_ylim(0, tallest * 1.25)
    ax.set_xlim(-BAR_STEP, bars[-1][2] + BAR_STEP)


def save(fig, name: str):
    plotting.save(fig, os.path.join(config.PLOT_DIR_PGTABLE_SYNC, name))


def plot(arch: str, df: pd.DataFrame):
    fig, ax = plt.subplots(figsize=(0.34 * len(bars_of(df)) + 0.75, 0.75))
    # side by side in the paper, only silver carries the unit
    draw(ax, df, "µs" if arch == "silver" else "", 6)
    save(fig, f"{arch}.pdf")


def plot_both(frames: dict):
    """Both machines side by side, each with its own y axis."""
    # a panel with few bars still gets room for its labels
    widths = [max(len(bars_of(df)), 5) for df in frames.values()]
    fig, axes = plt.subplots(
        *(1, 2),
        figsize=(0.36 * sum(widths) + 0.7, 0.75),
        gridspec_kw=dict(width_ratios=widths, wspace=0.15),
    )
    titles = ("Silver x2", "Gold x4")
    for ax, title, df in zip(axes, titles, frames.values()):
        draw(ax, df, "µs" if ax is axes[0] else "", 5.5)
        ax.text(
            *(sum(ax.get_xlim()) / 2, -0.28, title),
            transform=ax.get_xaxis_transform(),
            ha="center",
            va="top",
            fontsize=7,
        )
    save(fig, "silver_gold.pdf")


def make_legend():
    """Its own file, placed once over both machines."""
    fig = plt.figure(figsize=(3.3, 0.2))
    fig.legend(
        handles=[
            Patch(facecolor=COLORS[tag], edgecolor=COLORS[tag], label=label)
            for tag, label in LABELS.items()
        ],
        loc="center",
        ncol=3,
        prop=dict(family=config.LEGEND_FONT, size=7),
        frameon=False,
    )
    save(fig, "legend.pdf")


def make_plot_pgtable_sync():
    make_legend()
    plotting.setup_style(serif=False)
    frames = {}
    for arch, directory in plotting.result_dirs("microbench/pgtable_sync"):
        frames[arch] = load(directory)
        plot(arch, frames[arch])
    if len(frames) == 2:
        plot_both({arch: frames[arch] for arch in ("silver", "gold")})
