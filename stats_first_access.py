"""First-access cost on ann: the first run, which loads the index, minus the
mean of the measured ones."""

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
        print(f"{arch}, seconds\n{table.unstack().round(1).to_string()}\n")
