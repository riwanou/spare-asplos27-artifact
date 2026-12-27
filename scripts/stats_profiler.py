"""Cost of the profiler against no profiler, then what it reports."""

import glob
import json

import pandas as pd

import plotting
from bench_rocksdb import RAMP_SECS
from plot_fio import bw_from_fio_output


APPS = {
    "ann": "usearch, queries/s",
    "fio": "fio, read GB/s",
    "rocksdb": "RocksDB, M reads/s",
}
# bench_profiler's INTERVALS
DEFAULT, WORST = "1s", "0.01s"


def load_runs(directory: str) -> pd.DataFrame:
    """Throughput of every run, by application and interval."""
    ann = pd.read_csv(f"{directory}/gist-960-euclidean.csv")
    rows = [
        (tag.split("-")[0], "ann", qps)
        for tag, qps in zip(ann["tag"], ann["mean_qps"])
    ]
    with open(f"{directory}/../fio/profiler.jsonl") as f:
        for r in map(json.loads, f):
            bw = bw_from_fio_output(r["data"])["read_bw_gb"]
            rows.append((r["tag"], "fio", bw))
    for path in glob.glob(f"{directory}/rocksdb-*.csv"):
        log = pd.read_csv(path)
        qps = log[log["secs_elapsed"] > RAMP_SECS]["interval_qps"].mean()
        rows.append((path.split("-")[-2], "rocksdb", qps / 1e6))
    return pd.DataFrame(rows, columns=["interval", "app", "value"])


def make_stats_profiler():
    machines = list(plotting.result_dirs("profiler"))
    for arch, directory in machines:
        runs = load_runs(directory).groupby(["app", "interval"])["value"]
        print(f"{arch}: throughput while the profiler runs")
        print(f"{'':20}{'without it (min-max)':>28}{'default':>10}{'worst case':>12}")
        for app, name in APPS.items():
            base = runs.get_group((app, "0s"))
            alone = "{:.4g} ({:.4g}-{:.4g})".format(base.mean(), base.min(), base.max())
            change = [
                f"{(runs.get_group((app, i)).mean() / base.mean() - 1) * 100:+.0f}%"
                for i in (DEFAULT, WORST)
            ]
            print(f"{name:20}{alone:>28}{change[0]:>10}{change[1]:>12}")

        print(f"\n{arch}: most accessed file of each application")
        print(f"{'':30}{'size':>10}{'pages read':>12}{'pages written':>15}")
        for app in APPS:
            # the reports end with it: file, size, touched, written, ...
            with open(f"{directory}/{app}-{DEFAULT}.txt") as f:
                name, size, touched, written = f.read().split("\n")[-2].split()[:4]
            print(f"{name:30}{size + 'B':>10}{touched:>12}{written:>15}")
        print()

    if not machines:
        return
    print("default: a pass over the page tables every second")
    print("worst case: passes back to back")
    print("pages read, written: share of the file between two passes")
    print("RocksDB: one of its .sst files")
