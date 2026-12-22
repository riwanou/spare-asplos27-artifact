"""Carrefour against SPARe, as text: microbench/compare.sh on both, each over
its own kernel without replication."""

import glob

import pandas as pd

import config
import plotting


def load(csvs: str, column: str) -> pd.Series:
    frames = [pd.read_csv(path) for path in glob.glob(csvs)]
    return pd.concat(frames).groupby("tag")[column].mean()


def values(directory: str, nodes: int) -> dict[str, str]:
    """Each line of the table for one system."""
    us = load(f"{directory}/pgtable_*.csv", "elapsed_ms") * 1e3
    base = us["pgtable_sync_off"]
    rows = {
        "unmap a page, no replication": f"{base:.2f} us",
        "  non-replicated area": f"{us['pgtable_sync_norepl'] / base:.2f}x",
    }
    for n in range(1, nodes + 1):
        tag = "pgtable_sync_repl" + (f"_{n}n" if n < nodes else "")
        rows[f"  replicated, read by {n} nodes"] = f"{us[tag] / base:.2f}x"
    for n in range(1, nodes + 1):
        used = load(f"{directory}/mem_*_repl_1_{n}.csv", "mem_used")["mem_repl"]
        rows[f"memory, read by {n} nodes"] = f"{used / config.MICROBENCH_KB:.1f}x"
    if glob.glob(f"{directory}/alloc_*"):  # SPARe only
        ms = [
            load(f"{directory}/alloc_*_{n}.csv", "elapsed_ms")["alloc"]
            for n in range(1, nodes + 1)
        ]
        for n, value in enumerate(ms, 1):
            rows[f"first access, from {n} nodes"] = f"{value / ms[0]:.1f}x"
    return rows


def make_stats_carrefour():
    for arch, directory in plotting.result_dirs("microbench/compare"):
        nodes = 4 if arch == "gold" else 2
        table = pd.DataFrame(
            {
                name: values(f"{directory}/{name.lower()}", nodes)
                for name in ("Carrefour", "SPARe")
                if glob.glob(f"{directory}/{name.lower()}/*.csv")
            }
        )
        print(f"{arch}, {nodes} nodes\n{table.fillna("-").to_string()}\n")
