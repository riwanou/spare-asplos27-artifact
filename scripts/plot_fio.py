import json
import os
import re

import matplotlib.pyplot as plt
import matplotlib.ticker as mtick
import numpy as np
import pandas as pd

import config
import plotting
from plotting import shade

# bench_fio.py writes one jsonl per workload and kernel, one fio run per line:
# readers and writers on the whole file, or the writers on a part of it
JSONL = re.compile(
    r"(?P<name>readwrite_(random|written\d+))"
    r"_(?P<read>\d+)_(?P<write>\d+)-(repl|default)\.jsonl"
)

# tag written by bench_fio.run_one -> legend label, colour
SERIES = {
    "numabalancing": ("NUMA Balancing", shade(config.LINUX_COLOR, 2)),
    "interleaved": ("Interleave", shade(config.LINUX_COLOR, 5)),
    "repl": ("SPARe (No Unreplication)", shade(config.SPARE_COLOR, 3)),
    "unrepl": ("SPARe (Unreplication)", shade(config.SPARE_COLOR, 5)),
    "policy": (
        "SPARe (Unrepl. + Dynamic Policy)",
        shade(config.SPARE_COLOR, 7),
    ),
}

# one image per panel; in LaTeX one row per machine over the two columns:
# uniform read | write on 2/3, written part read | write on 1/3.
# Margins in inches, not a tight bbox, so a row shares its height and baseline
WIDTH_UNIFORM = 2.3
WIDTH_WRITTEN = 1.15
AXES_HEIGHT = 0.85
MARGIN_LEFT = {"read": 0.43, "write": 0.38}
MARGIN_RIGHT = MARGIN_TOP = 0.04
YLABEL_X = 0.08
# 30% already shows the write-heavy side, more room per bar
MIN_READ_RATIO = 30


def bw_from_fio_output(data) -> dict:
    """GB/s of one fio run, summed over its job groups."""
    return {
        f"{op}_bw_gb": sum(j[op]["bw_bytes"] for j in data["jobs"]) / 1000**3
        for op in ("read", "write")
    }


def get_data(fio_dir: str) -> pd.DataFrame:
    rows = []
    for fname in sorted(os.listdir(fio_dir)):
        if not (m := JSONL.fullmatch(fname)):
            continue
        with open(os.path.join(fio_dir, fname)) as f:
            for r in map(json.loads, f):
                rows.append(
                    {
                        "readratio": int(m["read"]),
                        "writeratio": int(m["write"]),
                        "run": r["run"],
                        "benchmark": m["name"],
                        "tag": r["tag"],
                        "ts_start": r["ts_start"],
                        "ts_end": r["ts_end"],
                        **bw_from_fio_output(r["data"]),
                    }
                )
    return pd.DataFrame(rows)


def aggregate(df: pd.DataFrame) -> pd.DataFrame:
    """Mean, std and range across the runs of each (tag, ratio)."""
    stats = {"gb": "mean", "std": "std", "min": "min", "max": "max"}
    return (
        df.groupby(["tag", "readratio", "writeratio", "benchmark"])
        .agg(
            **{
                f"{op}_bw_{name}": (f"{op}_bw_gb", fn)
                for name, fn in stats.items()
                for op in ("read", "write")
            },
            nb_runs=("run", "count"),
        )
        .fillna(0)
        .reset_index()
        .sort_values(["readratio", "tag"], ascending=[False, True])
    )


def kill_switch(agg: pd.DataFrame) -> float | None:
    """x of the switch: between the last ratio where the policy shares (read
    bandwidth closer to unrepl) and the first where it keeps copies."""
    bw = agg.pivot(index="readratio", columns="tag", values="read_bw_gb")
    if not {"policy", "repl", "unrepl"} <= set(bw.columns):
        return None
    to_repl = (bw["policy"] - bw["repl"]).abs()
    keeps = list(to_repl < (bw["policy"] - bw["unrepl"]).abs())
    if True not in keeps or keeps[0]:
        return None
    return keeps.index(True) - 0.5


def plot(agg, col: str, xlabel, width: float, prefix: str, switch=None):
    """One image for the reads, one for the writes, a group per value of col."""
    margin_bottom = 0.42 if xlabel else 0.2
    height = MARGIN_TOP + AXES_HEIGHT + margin_bottom
    for op, left in MARGIN_LEFT.items():
        fig = plt.figure(figsize=(width, height))
        axes_width = width - left - MARGIN_RIGHT
        ax = fig.add_axes(
            [
                left / width,
                margin_bottom / height,
                1 - (left + MARGIN_RIGHT) / width,
                AXES_HEIGHT / height,
            ]
        )
        draw_bars(ax, agg, col, op)
        ax.yaxis.set_label_coords((YLABEL_X - left) / axes_width, 0.5)
        ax.yaxis.label.set_verticalalignment("center")
        if xlabel:
            ax.set_xlabel(xlabel, fontsize=6)
        if switch is not None:
            ax.axvline(switch, ls="--", lw=0.5, color="0.35", zorder=1)
        # named once per row, the write panel beside it shares the line
        if switch is not None and op == "read":
            ax.text(
                *(switch, 1.0, " kill switch"),
                transform=ax.get_xaxis_transform(),
                ha="left",
                va="top",
                fontsize=5,
                color="0.35",
            )
        fig.savefig(f"{prefix}_{op}.pdf", dpi=300)
        plt.close(fig)


def draw_bars(ax, agg: pd.DataFrame, col: str, op: str):
    keys = sorted(agg[col].unique())
    x = np.arange(len(keys))
    width = 0.85 / len(SERIES)

    for i, (tag, (label, color)) in enumerate(SERIES.items()):
        sub = agg[agg["tag"] == tag].set_index(col).reindex(keys, fill_value=0)
        mean = sub[f"{op}_bw_gb"]
        ax.bar(
            x + (i - (len(SERIES) - 1) / 2) * width,
            mean,
            width,
            # range of the runs: the policy can land either side of its switch
            yerr=[mean - sub[f"{op}_bw_min"], sub[f"{op}_bw_max"] - mean],
            error_kw={"linewidth": 0.3, "capthick": 0.3},
            capsize=0.7,
            label=label,
            color=color,
            edgecolor=color,
            linewidth=0.3,
            zorder=2,
        )

    # every other group on a faint band, to read the groups apart
    for k in x[1::2]:
        ax.axvspan(k - 0.5, k + 0.5, color="#f8f8f8", lw=0, zorder=0)
    ax.set_xlim(-0.5, len(keys) - 0.5)
    plotting.dotted_grid(ax)
    ax.tick_params(labelsize=6, length=2)
    ax.set_xticks(x)
    ax.set_xticklabels(keys)
    ax.set_ylabel(rf"$\mathbf{{{op.capitalize()}}}$ (GB/s)", fontsize=7)
    ax.yaxis.set_major_formatter(mtick.FormatStrFormatter("%.0f"))
    ax.yaxis.set_major_locator(mtick.MaxNLocator(nbins=4))


def make_legend():
    """One row over both columns, so the paper places it once."""
    fig = plt.figure(figsize=(6.9, 0.2))
    fig.legend(
        [plt.Rectangle((0, 0), 1, 1, color=c) for _, c in SERIES.values()],
        [label for label, _ in SERIES.values()],
        loc="center",
        ncol=len(SERIES),
        fontsize=6.5,
        frameon=False,
        handlelength=1.5,
        handletextpad=0.4,
        columnspacing=1.2,
    )
    plotting.save(fig, f"{config.PLOT_DIR_FIO}/legend.pdf", pad=0.02)


def make_plot_fio():
    make_legend()
    plotting.setup_style(serif=False)
    for arch, fio_dir in plotting.result_dirs("fio"):
        df = get_data(fio_dir)
        if df.empty:
            continue
        uniform = df["benchmark"] == "readwrite_random"
        written = df[~uniform]
        df = df[uniform].sort_values(
            ["readratio", "tag", "run"], ascending=[False, True, True]
        )
        # one row per run, for stats_monitoring
        pd.concat([df, written]).to_csv(f"{fio_dir}/details.csv", index=False)
        agg = aggregate(df)
        agg.to_csv(f"{fio_dir}/agg.csv", index=False)
        agg = agg[agg["readratio"] >= MIN_READ_RATIO]
        named = arch == "gold"  # the bottom row names the x axis
        prefix = f"{config.PLOT_DIR_FIO}/{arch}"
        plot(
            *(agg, "readratio", "Read Ratio (%)" if named else None),
            *(WIDTH_UNIFORM, f"{prefix}_uniform", kill_switch(agg)),
        )
        if not written.empty:
            agg = aggregate(written)
            agg["pct"] = agg["benchmark"].str.extract(r"(\d+)$").astype(int)
            plot(
                *(agg, "pct", "Written Part (%)" if named else None),
                *(WIDTH_WRITTEN, f"{prefix}_written"),
            )
