"""Cost of the profiler on read-only applications, and what it reports."""

import os

import bench_ann
import bench_fio
import bench_rocksdb
from config import RESULT_DIR_PROFILER, SCRIPTS_DIR, TMP_DIR, sh

# seconds between two passes. 0: no profiler, 0.01: almost without a pause
INTERVALS = [0, 0.01, 1]
ROUNDS = 3
FIO_JOBS = dict(bench_fio.uniform_jobs())["readwrite_random_100_0"]


def profiled(cmd: str, interval: float, name: str) -> str:
    if not interval:
        return cmd
    table = f"{RESULT_DIR_PROFILER}/{name}-{interval}s.txt"
    return f"({cmd}) & INT={interval} {SCRIPTS_DIR}/profiler.py $! > '{table}'; wait $!"


def run_ann(interval: float, run: int):
    cmd = bench_ann.run_bench(
        "--usearch", "gist-960-euclidean.hdf5", f"{interval}s-run{run}"
    )
    cmd += f" --result-dir '{RESULT_DIR_PROFILER}'"
    sh("sync; echo 3 > /proc/sys/vm/drop_caches")
    sh(profiled(cmd, interval, "ann"))


def run_fio(interval: float, run: int, fio_json: str):
    cmd, meta = bench_fio.run_bench(**FIO_JOBS)
    cmd = profiled(cmd, interval, "fio")
    bench_fio.run_one(fio_json, run, f"{interval}s", cmd, meta)


def run_rocksdb(interval: float, run: int):
    out = f"{TMP_DIR}/rocksdb-profiler"
    cmd = bench_rocksdb._bench_cmd("readrandom", out, "")
    sh(f"rm -rf {out}; mkdir {out}; sync; echo 3 > /proc/sys/vm/drop_caches")
    sh(profiled(cmd, interval, "rocksdb"), cwd=bench_rocksdb.BUILD_DIR)
    sh(f"cp {out}/*.r.csv '{RESULT_DIR_PROFILER}/rocksdb-{interval}s-run{run}.csv'")


def run_bench_profiler():
    os.makedirs(RESULT_DIR_PROFILER, exist_ok=True)
    sh("echo 0 > /proc/sys/kernel/numa_balancing")
    fio_json = bench_fio.init_json("profiler")
    bench_rocksdb.prepare_dirs()
    bench_rocksdb._load_db("profiler")
    for run in range(ROUNDS):
        for interval in INTERVALS:
            run_ann(interval, run)
            run_fio(interval, run, fio_json)
            run_rocksdb(interval, run)
