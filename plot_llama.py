import glob
import os

import matplotlib.patheffects as pe
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.ticker import MaxNLocator

import config
import plotting
from plotting import shade

TESTS = ["pp512", "tg128"]

# tags as bench_llama writes them. Every arm runs --numa distribute and is
# preloaded; the labels drop both, the text explains them.
BASELINE = "distribute-warmup"  # first touch, no numa balancing
# tag -> label, colour
SERIES = {
    "distribute-balancing-warmup": (
        "NUMA Balancing",
        shade(config.LINUX_COLOR, 4, 17),
    ),
    "interleaved-distribute-warmup": (
        "Interleave",
        shade(config.LINUX_COLOR, 10, 17),
    ),
    "repl-distribute-warmup": ("SPARe", shade(config.SPARE_COLOR, 13, 17)),
}
VALUE_TAG = "repl-distribute-warmup"  # the bar carrying absolute tokens/s
HALO = [pe.withStroke(linewidth=1.2, foreground="white")]


def get_data() -> pd.DataFrame:
    """Tokens/s of each (arch, tag, test), and its gain over vanilla."""
    df = pd.concat(
        pd.read_csv(path).assign(arch=arch)
        for arch, directory in plotting.result_dirs("llama")
        for path in glob.glob(f"{directory}/llama*.csv")
    )
    df = df[df["tag"].isin([BASELINE, *SERIES])]
    vanilla = df[df["tag"] == BASELINE].set_index(["arch", "test"])["avg_ts"]
    base = df.set_index(["arch", "test"]).index.map(vanilla)
    df["pct"] = 100 * (df["avg_ts"] - base) / base
    df["pct_std"] = 100 * df["stddev_ts"] / base
    return df.set_index(["arch", "tag", "test"]).sort_index()


def format_ax(ax, x, labels, y_nbins: int):
    plotting.dotted_grid(ax)
    for spine in ax.spines.values():
        spine.set_linewidth(0.8)
    ax.tick_params(axis="y", labelsize=5, length=2, width=0.8)
    ax.tick_params(axis="x", labelsize=6, length=2, width=0.8, pad=2.0)
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=6)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=y_nbins))


def pct_range(df: pd.DataFrame) -> tuple:
    """The lowest and highest error bar ends, zero included."""
    df = df[df.index.get_level_values("tag") != BASELINE]
    lo = (df["pct"] - df["pct_std"]).min()
    hi = (df["pct"] + df["pct_std"]).max()
    return min(lo, 0), max(hi, 0)


def plot_pct(df: pd.DataFrame, arch: str):
    """Both tests on one axis, the same scale on both machines."""
    x = np.arange(len(TESTS)) * 0.29
    width = 0.07
    lo, hi = pct_range(df.loc[[arch]])
    span = hi - lo

    fig, ax = plt.subplots(figsize=(2.2, 1.35))
    for i, (tag, (label, color)) in enumerate(SERIES.items()):
        rows = df.loc[(arch, tag)].reindex(TESTS)
        positions = plotting.bar_positions(x, i, len(SERIES), width)
        ax.bar(
            positions,
            rows["pct"],
            yerr=rows["pct_std"],
            width=width,
            label=label,
            capsize=0.8,
            linewidth=0,
            error_kw=dict(lw=0.4, capthick=0.4),
            color=color,
        )
        if tag == VALUE_TAG:
            tops = (rows["pct"] + rows["pct_std"]).clip(lower=0) + span * 0.015
            for pos, top, value in zip(positions, tops, rows["avg_ts"]):
                plotting.slanted_value(
                    *(ax, pos, top, f"{value:,.0f} t/s", 4.2),
                    zorder=3,
                    path_effects=HALO,
                )
    plotting.zero_line(ax)
    format_ax(ax, x, TESTS, 8)
    lo, hi = pct_range(df)
    ax.set_ylim(lo - 0.08 * (hi - lo), hi * 1.18)
    if arch == "silver":  # on the left in the paper
        ax.set_ylabel(plotting.OVER_VANILLA, fontsize=6.5)
    plotting.save(fig, os.path.join(config.PLOT_DIR_LLAMA, f"{arch}_llama.pdf"))


def plot_abs(df: pd.DataFrame, arch: str):
    """Absolute throughput, one panel per test: they differ by ~10x."""
    series = {BASELINE: ("Linux Vanilla", config.VANILLA_COLOR), **SERIES}
    x = np.array([0])
    width = 0.1

    fig, axes = plt.subplots(
        1, len(TESTS), figsize=(3.3, 1.4), gridspec_kw={"wspace": 0.35}
    )
    for ax, test in zip(axes, TESTS):
        highest = df.loc[(arch, slice(None), test), "avg_ts"].max()
        for i, (tag, (label, color)) in enumerate(series.items()):
            row = df.loc[(arch, tag, test)]
            pos = plotting.bar_positions(x, i, len(series), width)
            ax.bar(
                pos,
                row["avg_ts"],
                yerr=row["stddev_ts"],
                width=width,
                label=label,
                capsize=0.6,
                linewidth=0,
                error_kw=dict(lw=0.3, capthick=0.3),
                color=color,
            )
            if tag != BASELINE:
                ax.text(
                    pos[0],
                    row["avg_ts"] + highest * 0.03,
                    f"{row['pct']:+.1f}%",
                    ha="center",
                    va="bottom",
                    rotation=90,
                    fontsize=3.0,
                    color="green" if row["pct"] > 0 else "red",
                )
        format_ax(ax, x, [test], 6)
        ax.set_ylim(top=highest * 1.45)
        half = len(series) * width / 2 + 0.02
        ax.set_xlim(-half, half)

    axes[0].set_ylabel("Throughput (tokens/s)", fontsize=6.5)
    plotting.save(
        fig, os.path.join(config.PLOT_DIR_LLAMA, f"{arch}_llama_abs.pdf")
    )


def make_plot_llama():
    plotting.setup_style()
    df = get_data()
    for arch in df.index.unique("arch"):
        plot_pct(df, arch)
        plot_abs(df, arch)
