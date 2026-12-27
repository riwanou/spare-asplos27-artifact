"""First-access cost: on ann, the first run, which loads the index, minus the
mean of the measured ones; then microbench/bench_alloc on 1 to all nodes."""

import glob

import pandas as pd

import plotting

DATASET = "gist-960-euclidean"
SYSTEMS = {"default": "Linux", "patched-repl": "SPARe"}


def make_stats_first_access():
    for arch, directory in plotting.result_dirs("ann"):
        df = pd.read_csv(f"{directory}/{DATASET}-details.csv")
        df = df[df["tag"].isin(SYSTEMS)].replace({"tag": SYSTEMS})
        runs = ["runner_name", "tag"]
        first = df[df["run_id"] == 1].set_index(runs)["total_time"]
        later = df[~df["warmup"]].groupby(runs)["total_time"].mean()
        table = pd.DataFrame({"loading": first - later, "later runs": later})
        print(f"{arch}, loading an index, seconds")
        print(table.unstack().round(1).to_string(), "\n")

    for arch, directory in plotting.result_dirs("microbench/compare/spare"):
        paths = sorted(glob.glob(f"{directory}/alloc_*"))
        ms = [pd.read_csv(path)["elapsed_ms"].mean() for path in paths]
        if ms:
            print(f"{arch}, first access from several nodes against one")
        for n, value in enumerate(ms, 1):
            print(f"{n} nodes  {value / ms[0]:.1f}x")
