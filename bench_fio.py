import json
import os
import time
from config import sh, RESULT_DIR_FIO, HYDRA_NUMACTL, MITOSIS_NUMACTL, ARCH_SUBNAMES, PLATFORM
from config import repl_cmd, repl_knob, repl_setup

# same size for every fio bench
SIZE = "1G"
# percent a read takes longer once its page is shared, per machine: Intel MLC
# read bandwidth, local vs interleaved (just read-penalty)
READ_PENALTY = {"gold": 195, "silver": 61}.get(ARCH_SUBNAMES.get(PLATFORM), 100)
RUNTIME = 30
NB_RUNS = 3
NB_RUNS_PGTABLE = 5
TEMP_JSON = "/tmp/fio_run_tmp.json"


# bench.fio maps this file; replication registers it by name
FIO_FILE = "fio_readwrite"
# a disk filesystem, not tmpfs: writeback is part of what is measured
FIO_DIR = os.environ.get("FIO_DIR", "/tmp")


def run_bench(
    readjobs, writejobs, repl_enabled=False, prepend="", wdistrib="random"
):
    """The fio command of one arm, and what to record about it."""
    cmd = f"""RUNTIME={RUNTIME} \
        READJOBS={readjobs} \
        WRITEJOBS={writejobs} \
        DISTRIB=random \
        SIZE={SIZE} \
        WDISTRIB={wdistrib} \
        FIO_DIR={FIO_DIR} \
        {prepend} \
        ./fio-3.40/fio \
        --output-format=json \
        {"--section=readers" if writejobs == 0 else ""} \
        bench.fio \
        --output={TEMP_JSON}"""
    meta = {
        "distrib": "random",
        "readjobs": readjobs,
        "writejobs": writejobs,
        "repl_enabled": repl_enabled,
        "prepend": prepend,
        "size": SIZE,
        "wdistrib": wdistrib,
    }
    return repl_cmd(f"env {cmd}") if repl_enabled else cmd, meta


def run_one(json_path, run, tag, cmd, meta):
    # reset system state between each run
    sh(
        "sync; echo 3 > /proc/sys/vm/drop_caches; echo 1 > /proc/sys/vm/compact_memory"
    )
    # a fresh file: no page cache left from the previous run
    sh(f"rm -f {FIO_DIR}/{FIO_FILE}; truncate -s {meta['size']} {FIO_DIR}/{FIO_FILE}")
    ts_start = time.time()
    sh(cmd)
    ts_end = time.time()
    with open(TEMP_JSON) as f:
        record = {
            "run": run,
            "tag": tag,
            **meta,
            "ts_start": ts_start,
            "ts_end": ts_end,
            "data": json.load(f),
        }
    with open(json_path, "a") as f:
        f.write(json.dumps(record) + "\n")


def init_json(filename):
    path = os.path.join(RESULT_DIR_FIO, f"{filename}.jsonl")
    os.makedirs(RESULT_DIR_FIO, exist_ok=True)
    if os.path.exists(path):
        os.remove(path)
    return path


def run_arm(json_path, tag, runs=NB_RUNS, **job):
    cmd, meta = run_bench(**job)
    for run in range(1, runs + 1):
        run_one(json_path, run, tag, cmd, meta)


INTERLEAVED = "numactl --interleave=all"


def run_stock(name, interleaved=False, **jobs):
    """The arms of the stock kernel."""
    json_path = init_json(f"{name}-default")
    sh("echo 1 > /proc/sys/kernel/numa_balancing")
    run_arm(json_path, "numabalancing", **jobs)
    sh("echo 0 > /proc/sys/kernel/numa_balancing")
    if interleaved:
        run_arm(json_path, "interleaved", prepend=INTERLEAVED, **jobs)


def run_repl(name, interleaved=False, **jobs):
    """The arms of the SPARe kernel, main bound."""
    json_path = init_json(f"{name}-repl")
    sh("echo 0 > /proc/sys/kernel/numa_balancing")
    if interleaved:
        run_arm(json_path, "interleaved", prepend=INTERLEAVED, **jobs)

    repl_setup(0, [FIO_FILE])
    run_arm(json_path, "repl", repl_enabled=True, **jobs)

    # unreplication: reads lose nothing to sharing, no retry: always shared
    repl_knob("write_unreplication", 1)
    repl_knob("read_penalty", 0)
    repl_knob("write_retry_interval", 0)
    run_arm(json_path, "unrepl", repl_enabled=True, **jobs)

    # policy: the defaults
    repl_knob("read_penalty", READ_PENALTY)
    repl_knob("write_retry_interval", 60)
    run_arm(json_path, "policy", repl_enabled=True, **jobs)

    repl_knob("write_unreplication", 0)


# read ratios (%), the rest writes
READ_RATIOS = [100, 90, 80, 70, 60, 50, 30, 10]


def uniform_jobs():
    for ratio in READ_RATIOS:
        readers = round(os.cpu_count() * ratio / 100)
        yield (
            f"readwrite_random_{ratio}_{100 - ratio}",
            dict(readjobs=readers, writejobs=os.cpu_count() - readers),
        )


# 80% readers on the whole file, 20% writers on its first pct%
WRITTEN_PCTS = [5, 20, 50]


def written_jobs():
    readers = round(os.cpu_count() * 0.8)
    for pct in WRITTEN_PCTS:
        yield (
            f"readwrite_written{pct}_80_20",
            dict(
                readjobs=readers,
                writejobs=os.cpu_count() - readers,
                wdistrib=f"zoned:100/{pct}:0/{100 - pct}",
            ),
        )


def run_bench_fio():
    for name, jobs in uniform_jobs():
        run_stock(name, **jobs)


def run_bench_fio_repl():
    for name, jobs in uniform_jobs():
        run_repl(name, interleaved=True, **jobs)


def run_bench_fio_written():
    for name, jobs in written_jobs():
        run_repl(name, **jobs)


def run_bench_fio_written_default():
    for name, jobs in written_jobs():
        run_stock(name, interleaved=True, **jobs)


def run_pgtable(json_path, tag, **job):
    # data placement is fixed by numactl, balancing would move it
    sh("echo 0 > /proc/sys/kernel/numa_balancing")
    jobs = dict(readjobs=os.cpu_count(), writejobs=0)
    run_arm(json_path, tag, NB_RUNS_PGTABLE, **jobs, **job)


def run_bench_fio_pgt_spare():
    json_path = init_json("pgtable_spare")
    run_pgtable(json_path, "interleave", prepend=INTERLEAVED)

    # page tables only, main interleaved
    repl_setup(2, [FIO_FILE])
    repl_knob("pgtable_only", 1)
    run_pgtable(json_path, "repl-pt", repl_enabled=True)
    repl_knob("pgtable_only", 0)

    # page tables + data, main bound
    repl_setup(0, [FIO_FILE])
    run_pgtable(json_path, "repl", repl_enabled=True)


def run_other_kernel(name, numactl):
    """Page tables only, data interleaved, through the kernel's own numactl."""
    json_path = init_json(f"pgtable_{name}")
    for tag, repl in (("interleave", ""), ("repl", "--pgtablerepl=all ")):
        run_pgtable(
            json_path, tag, prepend=f"{numactl} {repl}--interleave=all"
        )


def run_bench_fio_pgt_mitosis():
    run_other_kernel("mitosis", MITOSIS_NUMACTL)


def run_bench_fio_pgt_hydra():
    run_other_kernel("hydra", HYDRA_NUMACTL)
