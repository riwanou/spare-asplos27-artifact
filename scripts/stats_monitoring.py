"""Join each benchmark run with what the monitors sampled during it.

Every result csv has a run window per row; this averages the pcm, pcm-memory,
perf and meminfo samples of that window. Written to `results/<arch>/stats/`:
a summary per bench, the per run rows in `details/`, and the policies side by
side in `compare/`.
"""

import functools
import glob
import os
import re
from dataclasses import dataclass
from typing import Callable

import numpy as np
import pandas as pd
from dateutil import tz

import config

# ---------------------------------------------------------------- monitoring

# every monitor writes the naive local time of the machine it ran on
MONITOR_TZ = os.environ.get("MONITOR_TZ") or tz.tzlocal()

# no Xeon socket reads near this, but pcm emits ~1 TB/s counter artifacts
MAX_BW_MBS = 500 * 1024
BANDWIDTHS = ["LMB", "RMB", "READ", "WRITE", "Read", "Write", "Memory"]

# "<seconds>,...,<value>,%  <metric>": the topdown lines of perf stat -x,
PERF_METRIC = re.compile(r"\s*([\d.]+),.*,([^,]*),\s*%[^,]*\s(\S+)\s*")


def read_perf(path: str) -> pd.DataFrame:
    """One column per topdown metric. perf stamps are relative to its start,
    which monitoring.py writes on the first line."""
    with open(path) as f:
        anchor = pd.to_datetime(f.readline().removeprefix("# start ").strip())
        rows = [m.groups() for line in f if (m := PERF_METRIC.fullmatch(line))]
    df = pd.DataFrame(rows, columns=["offset", "value", "metric"])
    df["offset"] = df["offset"].astype(float)
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    df = df.pivot_table(index="offset", columns="metric", values="value")
    times = anchor + pd.to_timedelta(df.index.to_series(), unit="s")
    return df.set_axis(times.to_numpy())


def read_samples(path: str) -> pd.DataFrame:
    """A pcm, pcm-memory or meminfo csv, numeric and indexed by time."""
    is_mem = os.path.basename(path).startswith("mem_")
    df = pd.read_csv(path, header=0 if is_mem else [0, 1], low_memory=False)
    if is_mem:
        times = df.pop("time")
    else:
        date, time = (
            df.pop(next(c for c in df.columns if c[1] == name)).astype(str)
            for name in ("Date", "Time")
        )
        times = date + " " + time

    columns = {}
    for name, values in df.items():
        if values.dtype == object:
            values = values.astype(str).str.rstrip("%")
        values = pd.to_numeric(values, errors="coerce")
        if name[1] in BANDWIDTHS:
            values = values.where(~(values > MAX_BW_MBS))
        columns[name] = values
    df = pd.DataFrame(columns)
    # a killed monitor leaves its last row truncated
    df.index = pd.DatetimeIndex(pd.to_datetime(times, errors="coerce"))
    return df[df.index.notna()].sort_index()


@functools.lru_cache(maxsize=None)
def load_monitoring(arch: str, label: str) -> dict[str, pd.DataFrame]:
    """Every sample taken while `label` ran."""
    frames = {}
    for name in ("pcm", "pcm_memory", "mem", "perf"):
        path = f"{config.RESULT_DIR}/{arch}/monitor/{name}_{label}.csv"
        read = read_perf if name == "perf" else read_samples
        frames[name] = read(path) if os.path.exists(path) else pd.DataFrame()
    return frames


def cut(window: dict, start, end) -> dict:
    start, end = np.datetime64(start), np.datetime64(end)
    return {
        name: df
        if df.empty
        else df.iloc[
            df.index.searchsorted(start) : df.index.searchsorted(end, "right")
        ]
        for name, df in window.items()
    }


# ---------------------------------------------------------------------- stats

MB_TO_GB = 1 / 1024
KB_TO_MB = 1 / 1024
KB_TO_GB = 1 / (1024 * 1024)

# gold has 4, silver 2: the columns a machine lacks are dropped when writing
SOCKETS = range(4)


def mean(window: dict, frame: str, column, scale: float = 1.0) -> float:
    df = window[frame]
    if df.empty or column not in df.columns:
        return float("nan")
    return df[column].mean() * scale


def upi_pct(window: dict, kind: str) -> float:
    """Utilisation averaged over every link of the machine."""
    links = [
        mean(window, "pcm", c)
        for c in window["pcm"].columns
        if c[0].endswith(f"{kind} (percent)") and c[1].startswith("UPI")
    ]
    return pd.Series(links, dtype=float).mean()


def cpu_balance(window: dict) -> float:
    """1 is every socket retiring the same, 0 all the work on one of them: a
    policy moving the threads to one node inflates local_pct that way."""
    inst = [mean(window, "pcm", (f"Socket {i}", "INST")) for i in SOCKETS]
    inst = [value for value in inst if not pd.isna(value)]
    return min(inst) / max(inst) if inst and max(inst) else float("nan")


def data_mem(window: dict, node: str = "") -> float:
    """The workload's footprint: anonymous plus mapped file pages."""
    return mean(window, "mem", f"{node}anon", KB_TO_GB) + mean(
        window, "mem", f"{node}mapped", KB_TO_GB
    )


# stat -> function of a window, in column order
STATS: dict[str, Callable[[dict], float]] = {}


def add(name: str, frame: str, column, scale: float = 1.0):
    STATS[name] = lambda w: mean(w, frame, column, scale)


def add_system(name: str, column: str, scale: float = 1.0):
    add(name, "pcm", ("System", column), scale)


def add_sockets(name: str, column: str, scale: float = 1.0):
    for i in SOCKETS:
        add(f"{name}_skt{i}", "pcm", (f"Socket {i}", column), scale)


STATS["samples"] = lambda w: len(w["pcm"])
# share of the memory traffic served by the accessing socket's own node; per
# socket it is the controller's view: node 0 reads 50% under --membind=0
add_system("local_pct", "LOCAL")
add_sockets("local_pct", "LOCAL")
add_sockets("lmb_gb", "LMB", MB_TO_GB)
add_sockets("rmb_gb", "RMB", MB_TO_GB)
add_system("ipc", "IPC")
add_system("inst", "INST")
add_sockets("inst", "INST")
# frequency over nominal, then counting halted cycles: the gap is idle time
add_system("afreq", "AFREQ")
add_system("freq", "FREQ")
STATS["cpu_balance"] = cpu_balance
add_system("llc_rd_miss_lat_ns", "LLCRDMISSLAT (ns)")
add_system("l3hit", "L3HIT")
add_system("l2miss", "L2MISS")
add_system("l3miss", "L3MISS")
add_system("l3mpi", "L3MPI")
add_system("upi_in_gb", "TotalUPIin", MB_TO_GB)
add_system("upi_out_gb", "TotalUPIout", MB_TO_GB)
STATS["upi_out_pct"] = lambda w: upi_pct(w, "trafficOut")
STATS["upi_in_pct"] = lambda w: upi_pct(w, "dataIn")
add("mem_bw_gb", "pcm_memory", ("System", "Memory"), MB_TO_GB)
for op in ("Read", "Write"):
    add(f"mem_{op.lower()}_gb", "pcm_memory", ("System", op), MB_TO_GB)
for op in ("Read", "Write"):
    for i in SOCKETS:
        column = (f"SKT{i}", f"Mem {op} (MB/s)")
        add(f"mem_{op.lower()}_gb_skt{i}", "pcm_memory", column, MB_TO_GB)
STATS["data_mem_gb"] = data_mem
for i in SOCKETS:
    STATS[f"data_mem_gb_node{i}"] = lambda w, i=i: data_mem(w, f"Node{i}_")
add("pagetable_mb", "mem", "pageTable", KB_TO_MB)
for i in SOCKETS:
    add(f"pagetable_mb_node{i}", "mem", f"Node{i}_pageTable", KB_TO_MB)
for bound in ("l3", "dram", "l1", "store"):
    add(f"tma_{bound}_bound", "perf", f"tma_{bound}_bound")


# -------------------------------------------------------------------- benches


def local_time(stamps: pd.Series, unit: str | None = None) -> pd.Series:
    """UTC stamps as the naive local time of the monitors."""
    times = pd.to_datetime(stamps, unit=unit, utc=True)
    return times.dt.tz_convert(MONITOR_TZ).dt.tz_localize(None)


def read_rocksdb(path: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    # readrandom.t64 -> readrandom
    df["test"] = df["test"].str.replace(r"\.[ts]\d+", "", regex=True)
    return df


def read_llama(path: str) -> pd.DataFrame:
    """llama-bench stamps a test before its model load and reports no end:
    anchor on the next test, which keeps the load out of the window."""
    df = pd.read_csv(path).sort_values("test_time")
    start = local_time(df["test_time"])
    span = pd.to_timedelta(df["avg_ns"] * df["runs"], unit="ns")
    # the last test has no next one, and carries no load
    df["end_time"] = start.shift(-1).fillna(start + span)
    df.insert(len(df.columns) - 1, "start_time", df["end_time"] - span)
    return df


def read_fio(path: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    df["start_time"] = local_time(df["ts_start"], "s")
    df["end_time"] = local_time(df["ts_end"], "s")
    return df


@dataclass
class Bench:
    labels: list[str]  # the monitoring labels it ran under
    files: str = "*-details.csv"
    read: Callable[[str], pd.DataFrame] = pd.read_csv
    # one summary row per key, None when the csv already is one
    group_by: list[str] | None = None
    std_of: tuple[str, ...] = ()
    # seconds dropped at the start and end of every window
    warmup_s: float = 0.0
    cooldown_s: float = 0.0


BENCHES = {
    "ann": Bench(
        labels=["ann", "ann-repl", "ann-pressure", "ann-pressure-repl"],
        group_by=["runner_name", "tag"],
        std_of=("qps",),
    ),
    "locality": Bench(
        labels=["locality"],
        group_by=["runner_name", "tag"],
        std_of=("qps",),
    ),
    "rocksdb": Bench(
        labels=["rocksdb", "rocksdb-repl"],
        files="results.csv",
        read=read_rocksdb,
        group_by=["test", "tag"],
        std_of=("ops_sec", "mb_sec"),
        # db_bench reaches its steady locality after 45s, and its teardown
        # starts up to 8s before the end it reports
        warmup_s=75,
        cooldown_s=10,
    ),
    "fio": Bench(
        labels=[
            "fio",
            "fio-repl",
            "fio-written-default",
            "fio-written",
            "fio-pgt-spare",
            "fio-pgt-mitosis",
            "fio-pgt-hydra",
        ],
        files="[dp][eg]*.csv",  # details.csv and pgtable.csv, from the plots
        read=read_fio,
        group_by=["benchmark", "tag", "readratio", "writeratio"],
        std_of=("read_bw_gb", "write_bw_gb"),
    ),
    "llama": Bench(
        labels=["llama", "llama-repl"], files="*.csv", read=read_llama
    ),
}

# meaningless once runs are averaged together
DROP_ON_GROUP = ["run", "run_id", "ts_start", "ts_end"]


def with_stats(df: pd.DataFrame, monitoring: dict, bench: Bench):
    """The rows the monitors covered, plus one column per stat."""
    warmup = pd.Timedelta(seconds=bench.warmup_s)
    cooldown = pd.Timedelta(seconds=bench.cooldown_s)
    rows = []
    for start, end in zip(
        pd.to_datetime(df["start_time"]), pd.to_datetime(df["end_time"])
    ):
        window = cut(monitoring, start, end)
        applied = 0.0
        # a run shorter than the trim keeps its full window
        if start + warmup < end - cooldown:
            trimmed = cut(monitoring, start + warmup, end - cooldown)
            if len(trimmed["pcm"]) or not len(window["pcm"]):
                window, applied = trimmed, bench.warmup_s
        rows.append({name: fn(window) for name, fn in STATS.items()})
        rows[-1]["warmup_s"] = applied
    df = pd.concat([df, pd.DataFrame(rows, index=df.index)], axis=1)
    return df[df["samples"] > 0]


def summarize(df: pd.DataFrame, bench: Bench) -> pd.DataFrame:
    """One row per key: mean of every metric, plus `runs` and the stds."""
    if not bench.group_by:
        return df
    if "run_id" in df:  # run 1 loads the index and pays the replication
        df = df[df["run_id"] != 1]
    keys = ["label", "dataset", *bench.group_by]
    grouped = df.groupby(keys, dropna=False)
    metrics = df.select_dtypes("number").columns.difference(
        [*keys, *DROP_ON_GROUP], sort=False
    )
    out = grouped[list(metrics)].mean()
    for column in bench.std_of:
        out[f"{column}_std"] = grouped[column].std()
    out["runs"] = grouped.size()
    return out.reset_index()


def bench_stats(arch: str, name: str, bench: Bench) -> tuple:
    """The summary and the per run rows, every label of the bench."""
    details = []
    for label in bench.labels:
        monitoring = load_monitoring(arch, label)
        if monitoring["pcm"].empty:
            continue
        for path in sorted(
            glob.glob(f"{config.RESULT_DIR}/{arch}/{name}/{bench.files}")
        ):
            df = with_stats(bench.read(path), monitoring, bench)
            if df.empty:
                continue
            dataset = os.path.basename(path).removesuffix(".csv")
            df.insert(0, "label", label)
            df.insert(1, "dataset", dataset.removesuffix("-details"))
            details.append(df)
    if not details:
        return None, None
    summary = [summarize(df, bench) for df in details]
    return tuple(
        pd.concat(dfs, ignore_index=True).dropna(axis=1, how="all")
        for dfs in (summary, details)
    )


# ----------------------------------------------------------------- comparison
# file name -> bench, {column: the values picking one summary row}


def ann(runner: str) -> tuple:
    tags = {
        "imbalanced": "imbalanced-memory",
        "balancing": "numa-balancing",
        "firsttouch": "default",
        "interleaved": "interleaved-memory",
        "patched-repl": "patched-repl",
    }
    where = {"dataset": "gist-960-euclidean", "runner_name": runner}
    return "ann", {name: {**where, "tag": tag} for name, tag in tags.items()}


def locality() -> tuple:
    tags = {
        "local-1node": "local",
        "firsttouch-allnodes": "firsttouch",
        "balancing-allnodes": "numa-balancing",
        "interleaved-allnodes": "interleaved",
        "imbalanced-allnodes": "imbalanced",
        "repl-allnodes": "repl",
    }
    return "locality", {name: {"tag": tag} for name, tag in tags.items()}


def rocksdb(test: str) -> tuple:
    names = ("imbalanced", "balancing", "interleaved", "patched-repl")
    return "rocksdb", {name: {"tag": f"{name}-{test}"} for name in names}


def fio(readratio: int, benchmark: str = "readwrite_random") -> tuple:
    tags = {
        "balancing": "numabalancing",
        "interleaved": "interleaved",
        "repl-no-unreplication": "repl",
        "repl-unreplication": "unrepl",
        "repl-policy": "policy",
    }
    where = {"benchmark": benchmark, "readratio": readratio}
    return "fio", {name: {**where, "tag": tag} for name, tag in tags.items()}


def fio_pgtable() -> tuple:
    names = (
        *("spare-interleave", "spare-repl-pt", "spare-repl"),
        *("mitosis-interleave", "mitosis-repl"),
        *("hydra-interleave", "hydra-repl"),
    )
    return "fio", {name: {"tag": name} for name in names}


def llama(test: str) -> tuple:
    arms = (
        "baseline",
        "distribute",
        "distribute-balancing",
        "interleaved-distribute",
        "repl-distribute",
    )
    tags = [f"{arm}{warmup}" for arm in arms for warmup in ("", "-warmup")]
    return "llama", {tag: {"tag": tag, "test": test} for tag in tags}


ANN_VS = "imbalanced-vs-balancing-vs-interleaved-vs-repl"
FIO_VS = "balancing-vs-interleaved-vs-repl-vs-unrepl-vs-policy"
LLAMA_VS = "baseline-vs-distribute-vs-balancing-vs-interleaved-vs-repl"
COMPARISONS = {
    f"usearch-gist-{ANN_VS}": ann("usearch"),
    f"faiss-gist-{ANN_VS}": ann("faiss"),
    "locality-usearch-gist-local-vs-firsttouch-vs-balancing"
    "-vs-interleaved-vs-imbalanced-vs-repl": locality(),
    f"rocksdb-readrandom-{ANN_VS}": rocksdb("readrandom"),
    f"rocksdb-overwrite-{ANN_VS}": rocksdb("overwrite"),
    f"fio-read100-{FIO_VS}": fio(100),
    f"fio-read70-{FIO_VS}": fio(70),
    f"fio-read50-{FIO_VS}": fio(50),
    f"fio-written20-{FIO_VS}": fio(80, "readwrite_written20"),
    "fio-pgtable-1G-spare-vs-mitosis-vs-hydra": fio_pgtable(),
    f"llama-tg128-{LLAMA_VS}": llama("tg128"),
    f"llama-pp512-{LLAMA_VS}": llama("pp512"),
}


def compare(df: pd.DataFrame, rows: dict, where: str) -> pd.DataFrame:
    """One line per metric, one column per selected row."""
    columns = {}
    for name, selector in rows.items():
        matched = df[(df[list(selector)] == pd.Series(selector)).all(axis=1)]
        if len(matched) != 1:
            print(f"[WARN] {where}: {len(matched)} rows for {name}")
        if len(matched):
            columns[name] = pd.to_numeric(matched.iloc[0], errors="coerce")
    out = pd.DataFrame(columns).dropna(how="all")
    return out.rename_axis("metric").reset_index()


def write(df: pd.DataFrame, path: str):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    df.to_csv(path, index=False)
    print(f"[OK] {len(df)} rows -> {path}")


def make_stats_monitoring():
    for arch in config.ARCH_SUBNAMES:
        stats_dir = f"{config.RESULT_DIR}/{arch}/stats"
        summaries = {}
        for name, bench in BENCHES.items():
            summary, details = bench_stats(arch, name, bench)
            if summary is None:
                continue
            summaries[name] = summary
            write(summary, f"{stats_dir}/{name}.csv")
            write(details, f"{stats_dir}/details/{name}.csv")
        for name, (bench, rows) in COMPARISONS.items():
            if bench in summaries:
                df = compare(summaries[bench], rows, f"{arch}/{name}")
                if len(df.columns) > 1:
                    write(df, f"{stats_dir}/compare/{name}.csv")
