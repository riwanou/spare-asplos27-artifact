"""What the figures share."""

import os

import matplotlib.pyplot as plt
import seaborn as sns

import config

OVER_VANILLA = "Improvement over \nLinux Vanilla (%)"


def setup_style(serif: bool = True):
    sns.set_style("ticks")
    sns.set_context("paper")
    if serif:
        plt.rcParams.update(
            {"font.family": "serif", "font.serif": "DejaVu Serif"}
        )


def shade(ramp: str, index: int, n_colors: int = 9):
    return sns.color_palette(ramp, n_colors=n_colors)[index]


def dotted_grid(ax):
    """Faint dotted rules at each y tick, and no box."""
    ax.set_axisbelow(True)
    ax.grid(axis="y", ls=":", lw=0.4, color="0.85", zorder=0)
    sns.despine(ax=ax)


def zero_line(ax):
    ax.axhline(0, linestyle="--", color="gray", linewidth=0.3, alpha=0.25)


def bar_positions(x, i: int, n: int, width: float):
    """Centres of the i-th bar of n, in groups centred on x."""
    return x - n * width / 2 + i * width + width / 2


def slanted_value(ax, x, y, text: str, size: float, **kwargs):
    ax.text(
        *(x, y, text),
        **dict(ha="left", va="bottom", rotation=45, rotation_mode="anchor"),
        fontsize=size,
        **kwargs,
    )


def save(fig, path: str, pad: float = 0, dpi: int = 300):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fig.savefig(path, bbox_inches="tight", pad_inches=pad, dpi=dpi)
    plt.close(fig)
    print(f"[OK] {path}")


def result_dirs(bench: str):
    """(silver or gold, directory) of each machine that ran the bench."""
    for arch, name in config.ARCH_SUBNAMES.items():
        path = os.path.join(config.RESULT_DIR, arch, bench)
        if os.path.isdir(path):
            yield name, path
