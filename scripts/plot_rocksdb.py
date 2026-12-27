import os

import matplotlib.patheffects as pe
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.ticker import MaxNLocator

import config
import plotting
from plotting import shade

METHODS = {
    "readrandom": "read",
    "multireadrandom": "mread",
    "fwdrange": "fscan",
    "revrange": "rscan",
    "readwhilewriting": "read-write",
    "fwdrangewhilewriting": "fscan-write",
    "revrangewhilewriting": "rscan-write",
}
# tag -> label, colour
SERIES = {
    "balancing": ("NUMA Balancing", shade(config.LINUX_COLOR, 2)),
    "interleaved": ("Interleave", shade(config.LINUX_COLOR, 5)),
    "patched-repl": ("Replication", shade(config.SPARE_COLOR, 7)),
}
VALUE_TAG = "patched-repl"  # the bar the absolute numbers sit on
HALO = [pe.withStroke(linewidth=1.2, foreground="white")]

BAR_WIDTH = 0.11
X = np.arange(len(METHODS)) * 0.63


def get_data(directory: str) -> dict:
    """GB/s per method of each series, and its gain over first touch."""
    df = pd.read_csv(os.path.join(directory, "results.csv"))
    # tags are <policy>-<method>
    stats = (df["mb_sec"] / 1000).groupby(df["tag"]).agg(["mean", "std"])

    def rows(tag: str) -> pd.DataFrame:
        out = stats.reindex([f"{tag}-{method}" for method in METHODS])
        return out.reset_index(drop=True)

    base = rows("default")["mean"]
    return {
        tag: rows(tag)
        .assign(
            pct=lambda d: 100 * (d["mean"] - base) / base,
            pct_std=lambda d: 100 * d["std"] / base,
        )
        .fillna(0)
        for tag in SERIES
    }


def draw_bars(ax, data: dict, absolute: bool):
    bars = pd.concat(data)
    span = max(0, (bars["pct"] + bars["pct_std"]).max()) - min(
        0, (bars["pct"] - bars["pct_std"]).min()
    )
    for i, (tag, (label, color)) in enumerate(SERIES.items()):
        rows = data[tag]
        positions = X - len(SERIES) * BAR_WIDTH / 2 + (i + 0.5) * BAR_WIDTH
        ax.bar(
            positions,
            rows["mean" if absolute else "pct"],
            width=BAR_WIDTH,
            label=label,
            color=color,
            edgecolor=color,
            yerr=rows["std" if absolute else "pct_std"],
            capsize=0.6 if absolute else 0.7,
            error_kw=dict(lw=0.3, capthick=0.3),
            linewidth=0.25,
        )
        for x, row in zip(positions, rows.itertuples()):
            if absolute and row.pct:
                ax.text(
                    x,
                    row.mean + 0.3,
                    f"{row.pct:+.0f}%",
                    ha="center",
                    va="bottom",
                    fontsize=2,
                    color="green" if row.pct > 0 else "red",
                )
            elif not absolute and row.pct and tag == VALUE_TAG:
                plotting.slanted_value(
                    ax,
                    x,
                    max(row.pct + row.pct_std, 0) + span * 0.02,
                    f"{row.mean:.1f} GB/s",
                    4.2,
                    zorder=5,
                    path_effects=HALO,
                )


def fit_texts(ax):
    """Exactly the room the slanted values need, no more."""
    ax.figure.canvas.draw()
    inv = ax.transData.inverted()
    ys = [inv.transform(t.get_window_extent().corners())[:, 1] for t in ax.texts]
    lo, hi = ax.get_ylim()
    pad = 0.02 * (hi - lo)
    ax.set_ylim(min(lo, np.min(ys) - pad), max(hi, np.max(ys) + pad))


def plot(arch: str, data: dict, absolute: bool):
    fig, ax = plt.subplots(figsize=(3.3, 1.3 if absolute else 1.25))
    draw_bars(ax, data, absolute)
    plotting.dotted_grid(ax)
    if not absolute:
        plotting.zero_line(ax)
    ax.tick_params(axis="y", labelsize=6, length=2)
    ax.tick_params(axis="x", labelsize=6, length=2, pad=0.5)
    ax.set_xticks(X)
    ax.set_xticklabels(METHODS.values(), fontsize=6.5, rotation=25)
    if not absolute:
        fit_texts(ax)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=6))
    ax.set_ylabel(
        "Throughput (GB/s)" if absolute else plotting.OVER_VANILLA,
        fontsize=6.5,
    )
    fig.tight_layout(pad=0)
    suffix = "_abs" if absolute else ""
    plotting.save(
        fig, os.path.join(config.PLOT_DIR_ROCKSDB, f"{arch}_rocksdb{suffix}.pdf")
    )


def make_plot_rocksdb():
    plotting.setup_style()
    for arch, directory in plotting.result_dirs("rocksdb"):
        data = get_data(directory)
        plot(arch, data, absolute=False)
        plot(arch, data, absolute=True)
