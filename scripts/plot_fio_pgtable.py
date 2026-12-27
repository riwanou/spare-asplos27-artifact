"""What SPARe's full replication buys over page table only replication.

Mitosis, Hydra and SPARe's `repl-pt` replicate the page tables only, `repl`
the data too. The three baselines are the same vanilla Linux, interleaved, so
they pool into one bar; each gain is over the system's own baseline.
"""

import json
import os

import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns
from matplotlib.patches import Patch

import config
import plotting
from plot_fio import bw_from_fio_output
from plotting import shade

KERNELS = ["mitosis", "hydra", "spare"]
HATCH_COLOR = "0.9"

# bar -> label, colour, y; SPARe's two bars are flush under one label
BARS = {
    "linux": ("Linux*", shade(config.LINUX_COLOR, 5), 0.0),
    "hydra-repl": ("Hydra", shade(config.CARREFOUR_COLOR, 5), 1.1),
    "mitosis-repl": ("Mitosis", shade("YlOrBr", 3), 2.2),
    "spare-repl-pt": ("SPARe", shade(config.SPARE_COLOR, 4), 3.3),
    "spare-repl": ("SPARe", shade(config.SPARE_COLOR, 7), 4.1),
}


def get_data(directory: str) -> pd.DataFrame:
    """One row per run of every pgtable_<kernel>.jsonl."""
    rows = []
    for kernel in KERNELS:
        path = os.path.join(directory, f"pgtable_{kernel}.jsonl")
        if not os.path.exists(path):
            continue
        with open(path) as f:
            for r in map(json.loads, f):
                rows.append(
                    {
                        "kernel": kernel,
                        "run": r["run"],
                        "benchmark": f"pgtable_{r['size']}",
                        "tag": f"{kernel}-{r['tag']}",
                        "pgt_tag": r["tag"],
                        "readratio": 100,
                        "writeratio": 0,
                        "ts_start": r["ts_start"],
                        "ts_end": r["ts_end"],
                        **bw_from_fio_output(r["data"]),
                    }
                )
    return pd.DataFrame(rows)


def plot(arch: str, df: pd.DataFrame):
    baseline = df["pgt_tag"] == "interleave"
    base = df[baseline].groupby("kernel")["read_bw_gb"].mean()
    bw = df["read_bw_gb"].groupby(df["tag"].mask(baseline, "linux"))
    means, stds = bw.mean(), bw.std().fillna(0)

    fig, ax = plt.subplots(figsize=(3.3, 0.65))
    plt.rcParams["hatch.linewidth"] = 1.2
    bars = {name: bar for name, bar in BARS.items() if name in means}
    labels, colors, ys = zip(*bars.values())
    patches = ax.barh(
        ys,
        means[list(bars)],
        height=0.8,
        color=colors,
        edgecolor="none",
        linewidth=0,
        xerr=stds[list(bars)],
        capsize=1.1,
        error_kw=dict(lw=0.4, capthick=0.5, color="gray", alpha=1.0),
    )
    for name, y, patch in zip(bars, ys, patches):
        if name == "spare-repl":
            patch.set(hatch="/", edgecolor=HATCH_COLOR, linewidth=0)
        kernel = name.split("-")[0]
        if kernel not in base:
            continue
        pct = 100 * (means[name] - base[kernel]) / base[kernel]
        ax.text(
            *(means[name] + stds[name], y, f"  {pct:+.1f}%"),
            ha="left",
            va="center",
            fontsize=4.5,
            color="green" if pct > 0 else "red",
        )

    sns.despine(ax=ax)
    ticks = pd.Series(ys).groupby(list(labels), sort=False).mean()
    ax.set_yticks(ticks)
    ax.set_yticklabels(ticks.index, fontsize=6)
    ax.tick_params(axis="x", labelsize=6, length=2, width=1.0)
    ax.tick_params(axis="y", length=2, width=1.0)
    for side in ("bottom", "left"):
        ax.spines[side].set_linewidth(1.0)
    ax.set_xlabel("Read Bandwidth (GB/s)", fontsize=6, labelpad=1)
    ax.set_xlim(0, means[list(bars)].max() * 1.25)
    ax.invert_yaxis()

    plt.rcParams["hatch.linewidth"] = 0.8
    ax.legend(
        handles=[
            Patch(
                facecolor=BARS["spare-repl-pt"][1],
                edgecolor="none",
                linewidth=0,
                label="Non replicated data",
            ),
            Patch(
                facecolor=BARS["spare-repl"][1],
                edgecolor=HATCH_COLOR,
                linewidth=0,
                hatch="//",
                label="Replicated data",
            ),
        ],
        prop=dict(family=config.LEGEND_FONT, size=4.5),
        frameon=False,
        loc="upper right",
        handlelength=2.8,
        handleheight=1.1,
        labelspacing=0.3,
    )
    fig.tight_layout(pad=0)
    plotting.save(fig, f"{config.PLOT_DIR_FIO}/{arch}_fio_pgtable.pdf")


def make_plot_fio_pgtable():
    plotting.setup_style()
    for arch, directory in plotting.result_dirs("fio"):
        df = get_data(directory)
        if df.empty:
            continue
        # one row per run, for stats_monitoring
        df.to_csv(os.path.join(directory, "pgtable.csv"), index=False)
        plot(arch, df)
