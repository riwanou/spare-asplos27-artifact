"""QPS over time under the memory.high staircase (the paper figure), and a
per-phase summary of what each limit cost."""

import os

import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import matplotlib.transforms as mtransforms
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.ticker import MultipleLocator

import config
from plotting import shade

# variant -> label, colour, line style; dashed is interleaved
STOCK = {
    "firsttouch": ("Linux Vanilla", "#FBBC04", "-"),
    "interleaved": ("Interleave", "#FBBC04", "--"),
    "numa-balancing": ("NUMA Balancing", "#7a4fa3", "-"),
}
FIRST_TOUCH_BLUE = shade(config.SPARE_COLOR, 4, 7)
REPL = {
    "repl-bound": ("SPARe (Bind)", shade(config.SPARE_COLOR, 3, 7), "-"),
    "repl-firsttouch": ("SPARe (First Touch)", FIRST_TOUCH_BLUE, "-"),
    "repl-interleaved": ("SPARe (Interleave)", FIRST_TOUCH_BLUE, "--"),
    "repl-dynamic": ("SPARe (Dynamic)", "#EA4335", "-"),
}
VARIANTS = {**STOCK, **REPL}
# single node is the placement dynamic starts from: it shows what adapting buys
NOT_IN_PAPER = "repl-firsttouch"

# skip this much of each phase, the reclaim transient
STEADY_FROM = 1 / 2

LIMIT_NAMES = {"4500M": "4.5G", "3500M": "3.5G", "2560M": "2.5G"}
# no memory.high at all: name what the machine has
MACHINE_RAM = {"silver": "384G", "gold": "768G"}

BAND_TOP = 1.1  # in axes fraction, to cover the phase label
BAND_RADIUS = 6  # points
LINEWIDTH = 2.1
SPINE_WIDTH = 2.0


def machines():
    """(silver or gold, result directory, variants run there)."""
    for arch, name in config.ARCH_SUBNAMES.items():
        directory = os.path.join(config.RESULT_DIR, arch)
        variants = [
            v for v in VARIANTS if os.path.exists(csv(directory, v, "ann"))
        ]
        if variants:
            yield name, directory, variants


def csv(directory: str, variant: str, kind: str) -> str:
    return f"{directory}/pressure/ann-pressure-{variant}-{kind}.csv"


def phases(directory: str, variant: str) -> pd.DataFrame:
    df = pd.read_csv(
        csv(directory, variant, "phases"),
        parse_dates=["start_time", "end_time"],
    )
    t0 = df.start_time.iloc[0]
    df["start_s"] = (df.start_time - t0).dt.total_seconds()
    df["end_s"] = (df.end_time - t0).dt.total_seconds()
    df["steady"] = df.start_time + (df.end_time - df.start_time) * STEADY_FROM
    return df


def runs(directory: str, variant: str) -> pd.DataFrame:
    return pd.read_csv(
        csv(directory, variant, "ann"), parse_dates=["start_time"]
    ).dropna(subset=["phase"])


def save(fig, path: str, **kwargs):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fig.savefig(path, dpi=150, **kwargs)
    plt.close(fig)
    print(f"[OK] {path}")


def plot_qps(name: str, directory: str, variants: list[str]):
    """The paper figure: QPS over time, every variant on one axis."""
    fig, ax = plt.subplots(figsize=(12, 4.2), dpi=150)
    x_max = 0
    for variant in variants:
        if variant == NOT_IN_PAPER:
            continue
        df = runs(directory, variant)
        t0 = phases(directory, variant).start_time.iloc[0]
        df["elapsed"] = (df.start_time - t0).dt.total_seconds()
        df = df.sort_values("elapsed")
        x_max = max(x_max, df.elapsed.max())
        _, color, style = VARIANTS[variant]
        qps = df.qps.rolling(5, center=True).median()
        ax.plot(df.elapsed, qps, lw=LINEWIDTH, color=color, ls=style)

    ax.set_xlabel("time (s)", fontsize=20)
    ax.set_ylabel("QPS", fontsize=20, labelpad=1)
    ax.set_xlim(left=0, right=x_max + 1)
    # headroom, so the phase labels do not sit on top of the curves
    ax.set_ylim(bottom=0, top=ax.get_ylim()[1] * 1.12)
    ax.xaxis.set_major_locator(MultipleLocator(60))
    ax.tick_params(labelsize=19, length=4, width=SPINE_WIDTH)
    ax.set_axisbelow(True)
    ax.grid(axis="y", ls=":", lw=0.9, color="0.8", zorder=0)
    # fixed margins: the rounded band is placed from the figure geometry
    fig.subplots_adjust(left=0.095, right=0.99, top=0.9, bottom=0.16)
    shade_phases(ax, phases(directory, variants[0]), MACHINE_RAM[name])

    # the y axis already carries the shared origin: hide x's own 0
    for tick in ax.xaxis.get_major_ticks():
        if tick.get_loc() == 0:
            tick.tick1line.set_visible(False)
            tick.label1.set_visible(False)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_linewidth(SPINE_WIDTH)
    # left spine redrawn up to the top of the band
    ax.plot(
        [0, 0],
        [0, BAND_TOP],
        transform=ax.transAxes,
        color="black",
        lw=SPINE_WIDTH,
        clip_on=False,
        zorder=10,
        solid_capstyle="projecting",
    )
    save(fig, f"{config.PLOT_DIR_PRESSURE}/{name}_qps.pdf")


def shade_phases(ax, ph: pd.DataFrame, ram: str):
    """Every other phase on a rounded band, its limit on top. The band lives
    in seconds by axes fraction, so its corners are corrected by the aspect."""
    ax.figure.canvas.draw()  # settles autoscale
    pos = ax.get_position()
    lo, hi = ax.get_xlim()
    width, height = ax.figure.get_size_inches()
    scale_x = pos.width * width / (hi - lo)
    rounding = (BAND_RADIUS / 72) / scale_x
    for i, row in ph.iterrows():
        if i % 2:
            ax.add_patch(
                mpatches.FancyBboxPatch(
                    (row.start_s, 0),
                    row.end_s - row.start_s,
                    BAND_TOP,
                    boxstyle=f"round,pad=0,rounding_size={rounding}",
                    mutation_aspect=scale_x / (pos.height * height),
                    transform=mtransforms.blended_transform_factory(
                        ax.transData, ax.transAxes
                    ),
                    facecolor="#f8f8f8",
                    edgecolor="none",
                    clip_on=False,
                    zorder=0,
                )
            )
        ax.text(
            (row.start_s + row.end_s) / 2,
            1.02,
            LIMIT_NAMES.get(row.limit, row.limit).replace("max", ram),
            transform=ax.get_xaxis_transform(),
            ha="center",
            fontsize=18,
            fontweight="bold",
        )


def plot_qps_legend():
    """Its own file, shared by both machines: baselines on the first row,
    SPARe on the second (the legend fills column by column)."""
    spare = [v for v in REPL if v != NOT_IN_PAPER]
    order = [VARIANTS[v] for pair in zip(STOCK, spare) for v in pair]
    fig = plt.figure(figsize=(9, 0.9))
    fig.legend(
        [Line2D([], [], lw=LINEWIDTH, color=c, ls=s) for _, c, s in order],
        [label for label, _, _ in order],
        loc="center",
        fontsize=17,
        ncol=len(STOCK),
        columnspacing=1.5,
        handlelength=1.6,
        frameon=False,
    )
    save(
        fig,
        f"{config.PLOT_DIR_PRESSURE}/qps_legend.pdf",
        bbox_inches="tight",
        pad_inches=0.02,
    )


def read_locality(directory: str, variant: str) -> pd.Series:
    """Share of memory accesses served by the local socket, over time."""
    label = "ann-pressure-repl" if variant in REPL else "ann-pressure"
    path = f"{directory}/monitor/pcm_{label}.csv"
    df = pd.read_csv(path, header=[0, 1], low_memory=False)
    system = df["System"]
    times = system["Date"].astype(str) + " " + system["Time"].astype(str)
    local = pd.to_numeric(system["LOCAL"], errors="coerce")
    return local.set_axis(pd.to_datetime(times, errors="coerce"))


def plot_summary(name: str, directory: str, variants: list[str]):
    """Per phase, steady state: median QPS, memory used and local accesses,
    against the limit it ran under."""
    fig, axes = plt.subplots(
        *(3, 1),
        figsize=(9, 9),
        sharex=True,
        gridspec_kw={"height_ratios": [2, 1.2, 1.2]},
    )
    for variant in variants:
        label, color, _ = VARIANTS[variant]
        ph = phases(directory, variant)
        df = runs(directory, variant)
        cgroup = pd.read_csv(csv(directory, variant, "cgroup"))
        memory = cgroup.groupby("phase").current_mb.last() / 1024
        locality = read_locality(directory, variant)
        rows = []
        for _, r in ph.iterrows():
            steady = df[(df.start_time >= r.steady) & (df.phase == r.phase)]
            inside = (locality.index >= r.steady) & (
                locality.index <= r.end_time
            )
            rows.append(
                (
                    steady.qps.median(),
                    memory.get(r.phase),
                    locality[inside].median(),
                )
            )
        for ax, values in zip(axes, zip(*rows)):
            ax.plot(range(len(ph)), values, label=label, marker="o", color=color)

    ax, ax_mem, ax_loc = axes
    ax.set_xticks(range(len(ph)))
    ax.set_xticklabels(
        [
            p if p == LIMIT_NAMES.get(limit, limit) else f"{p}\n{limit}"
            for p, limit in zip(ph.phase, ph.limit)
        ]
    )
    ax.set_ylabel("median QPS (steady state)")
    ax.set_ylim(bottom=0)
    ax.legend(fontsize=8)
    ax_mem.set_ylabel("memory used (GB)")
    ax_mem.set_ylim(bottom=0)
    ax_loc.set_ylabel("local memory\naccesses (%)")
    ax_loc.set_ylim(0, 105)
    ax_loc.set_xlabel("memory.high")
    for ax in axes:
        ax.grid(axis="y", alpha=0.3)
    save(
        fig,
        f"{config.PLOT_DIR_PRESSURE_DETAILS}/{name}_summary.png",
        bbox_inches="tight",
    )


def make_plot_pressure():
    plot_qps_legend()
    for machine in machines():
        plot_qps(*machine)
        plot_summary(*machine)
