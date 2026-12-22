"""Cost of the profiler against no profiler, then what it reports."""

import glob
import json

import pandas as pd

import plotting
from bench_rocksdb import RAMP_SECS
from plot_fio import bw_from_fio_output


def make_stats_profiler():
    for arch, directory in plotting.result_dirs("profiler"):
        ann = pd.read_csv(f"{directory}/gist-960-euclidean.csv")
        rows = [
            (tag.split("-")[0], "ann QPS", qps)
            for tag, qps in zip(ann["tag"], ann["mean_qps"])
        ]
        with open(f"{directory}/../fio/profiler.jsonl") as f:
            for r in map(json.loads, f):
                bw = bw_from_fio_output(r["data"])["read_bw_gb"]
                rows.append((r["tag"], "fio GB/s", bw))
        for path in glob.glob(f"{directory}/rocksdb-*.csv"):
            log = pd.read_csv(path)
            qps = log[log["secs_elapsed"] > RAMP_SECS]["interval_qps"].mean()
            rows.append((path.split("-")[-2], "rocksdb ops/s", qps))
        runs = pd.DataFrame(rows, columns=["interval", "bench", "value"])
        table = runs.pivot_table("value", "interval", "bench")
        change = (table / table.loc["0s"] - 1) * 100
        print(f"{arch}, seconds between two passes (0: no profiler)")
        print(table.join(change, rsuffix=" %").round(1).to_string(), "\n")
        for path in sorted(glob.glob(f"{directory}/*.txt")):
            # the most accessed files come last
            _, _, _, rate, header, *files = open(path).read().splitlines()
            print(path.rsplit("/", 1)[1], rate, header, *files[-4:], "", sep="\n")
