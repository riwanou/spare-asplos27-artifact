import glob
import os

import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.ticker import MaxNLocator

import config
import plotting
from plotting import shade

DATASETS = {
    "glove-100-angular": "glove-100",
    "gist-960-euclidean": "gist-960",
}
RUNNERS = {"faiss": "Faiss", "annoy": "Annoy", "usearch": "USearch"}  # label
SHADED_RUNNER = "annoy"  # on a grey band, to read as its own block

BASELINE = "default"  # first touch, no numa balancing
# tag -> label, colour
SERIES = {
    "numa-balancing": ("NUMA Balancing", shade(config.LINUX_COLOR, 2)),
    "interleaved-memory": ("Interleave", shade(config.LINUX_COLOR, 5)),
    "patched-repl": ("SPARe", shade(config.SPARE_COLOR, 7)),
}
VALUE_TAG = "patched-repl"  # the bar the QPS numbers sit on

BAR_WIDTH = 0.095
X = np.arange(len(DATASETS)) * 0.48
BAND_PAD_X, BAND_PAD_TOP = 0.002, 0.02  # figure fractions
BAND_RADIUS = 3  # points


def get_data() -> pd.DataFrame:
    """QPS of each (arch, runner, dataset, tag), and its gain over vanilla."""
    frames = []
    for arch, directory in plotting.result_dirs("ann"):
        for dataset in DATASETS:
            for path in glob.glob(f"{directory}/{dataset}-details.csv"):
                frames.append(
                    pd.read_csv(path).assign(arch=arch, dataset=dataset)
                )
    df = pd.concat(frames, ignore_index=True)
    df = df[df["tag"].isin([BASELINE, *SERIES])]
    df = df[(df["warmup"] != True) & (df["run_id"] != 1)]  # noqa: E712

    keys = ["arch", "runner_name", "dataset"]
    df = df.groupby([*keys, "tag"])["qps"].agg(["mean", "std"]).reset_index()
    vanilla = df[df["tag"] == BASELINE].set_index(keys)["mean"]
    base = df.set_index(keys).index.map(vanilla)
    df["pct"] = 100 * (df["mean"] - base) / base
    df["pct_std"] = 100 * df["std"] / base
    return df


def format_ax(ax, runner: str, y_nbins: int):
    plotting.dotted_grid(ax)
    # a value can reach past its panel, the next one must not paint over it
    ax.patch.set_visible(False)
    ax.tick_params(axis="y", labelsize=5, length=2)
    ax.tick_params(axis="x", labelsize=6, length=2, pad=0.5)
    ax.spines["bottom"].set_position(("outward", 3))
    ax.set_xticks(X)
    ax.set_xticklabels(DATASETS.values(), fontsize=5.5, rotation=25)
    ax.set_title(RUNNERS[runner], fontsize=6.5, pad=18)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=y_nbins))


def shade_panel(fig, ax) -> float:
    """Grey rounded band behind one panel, title included. Returns its top."""
    fig.canvas.draw()  # settles the layout
    box = ax.get_position()
    title = ax.title.get_window_extent().transformed(
        fig.transFigure.inverted()
    )
    top = title.y1 + BAND_PAD_TOP
    width, height = fig.get_size_inches()
    fig.add_artist(
        mpatches.FancyBboxPatch(
            (box.x0 - BAND_PAD_X, box.y0),
            box.width + 2 * BAND_PAD_X,
            top - box.y0,
            boxstyle=f"round,pad=0,rounding_size={(BAND_RADIUS / 72) / width}",
            mutation_aspect=width / height,
            transform=fig.transFigure,
            facecolor="#f8f8f8",
            edgecolor="none",
            zorder=-1,
        )
    )
    return top


def extend_left_spine(ax, top_fig: float):
    """Run the y axis up to the top of the band."""
    box = ax.get_position()
    spine = ax.spines["left"]
    spine.set_visible(False)
    ax.plot(
        [0, 0],
        [0, (top_fig - box.y0) / box.height],
        transform=ax.transAxes,
        color=spine.get_edgecolor(),
        lw=spine.get_linewidth(),
        clip_on=False,
        zorder=10,
        solid_capstyle="butt",
    )


def plot(df: pd.DataFrame, arch: str, absolute: bool):
    """Gain over Linux Vanilla, or absolute QPS with the gain on each bar."""
    fig, axes = plt.subplots(
        1,
        len(RUNNERS),
        figsize=(3.3, 1.0 if absolute else 0.8),
        sharey=not absolute,
        gridspec_kw={"wspace": 0.35 if absolute else 0.05},
    )
    for ax, runner in zip(axes, RUNNERS):
        data = df[(df["arch"] == arch) & (df["runner_name"] == runner)]
        rows = {
            tag: data[data["tag"] == tag]
            .set_index("dataset")
            .reindex(DATASETS)
            .fillna(0)
            for tag in SERIES
        }
        bars = pd.concat(rows)
        span = max(0, (bars["pct"] + bars["pct_std"]).max()) - min(
            0, (bars["pct"] - bars["pct_std"]).min()
        )
        for i, (tag, (label, color)) in enumerate(SERIES.items()):
            row = rows[tag]
            positions = plotting.bar_positions(X, i, len(SERIES), BAR_WIDTH)
            ax.bar(
                positions,
                row["mean" if absolute else "pct"],
                yerr=row["std" if absolute else "pct_std"],
                width=BAR_WIDTH,
                label=label,
                capsize=0.6 if absolute else 0.7,
                linewidth=0.25,
                error_kw=dict(lw=0.3, capthick=0.3),
                color=color,
                edgecolor=color,
            )
            for x, qps, pct, std in zip(
                positions, row["mean"], row["pct"], row["pct_std"]
            ):
                if absolute and pct:
                    ax.text(
                        x,
                        qps + data["mean"].max() * 0.03,
                        f"{pct:+.0f}%",
                        ha="center",
                        va="bottom",
                        fontsize=2,
                        color="green" if pct > 0 else "red",
                    )
                elif not absolute and qps and tag == VALUE_TAG:
                    text = f"{qps / 1000:.1f}k" if qps >= 1000 else f"{qps:.0f}"
                    top = max(pct + std, 0) + span * 0.015
                    plotting.slanted_value(
                        ax, x, top, f"{text} Q/s", 4.5, zorder=3
                    )
        if not absolute:
            plotting.zero_line(ax)
            ax.margins(y=0.01)
        format_ax(ax, runner, 6 if absolute else 5)

    path = os.path.join(config.PLOT_DIR_ANN, f"{arch}_ann")
    if absolute:
        axes[0].set_ylabel("Throughput (QPS)", fontsize=7)
        plotting.save(fig, f"{path}_abs.pdf")
        return
    for ax in axes[1:]:
        ax.tick_params(left=False, labelleft=False)
        ax.spines["left"].set_visible(False)
    axes[0].set_ylabel(plotting.OVER_VANILLA, fontsize=5.5)
    top = shade_panel(fig, axes[list(RUNNERS).index(SHADED_RUNNER)])
    extend_left_spine(axes[0], top)
    plotting.save(fig, f"{path}.pdf")
    make_legend(axes[0])


def make_legend(ax):
    fig = plt.figure(figsize=(3.3, 0.5))
    fig.legend(
        *ax.get_legend_handles_labels(),
        prop=dict(family=config.LEGEND_FONT, size=9),
        ncol=len(SERIES),
        edgecolor="white",
        framealpha=1.0,
    )
    fig.subplots_adjust(left=0, right=1, top=1, bottom=0)
    plotting.save(fig, os.path.join(config.PLOT_DIR_ANN, "legend.pdf"))


def make_plot_ann():
    plotting.setup_style()
    df = get_data()
    for arch in df["arch"].unique():
        plot(df, arch, absolute=False)
        plot(df, arch, absolute=True)
