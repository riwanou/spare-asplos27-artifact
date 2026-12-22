import os
import csv
import glob
import shutil
import config
from config import get_time, repl_cmd, repl_setup, sh

# benchmark.sh invokes ./db_bench, so it must run from rocksdb/build
BUILD_DIR = os.path.join(config.ROOT_DIR, "rocksdb", "build")

RESULT_DIR = os.path.abspath(config.RESULT_DIR_ROCKSDB)
CSV_PATH = os.path.join(RESULT_DIR, "results.csv")
NUM_THREADS = config.NUM_THREADS
DB_DIR = os.path.join(config.TMP_DIR_ROCKSDB, "db")
WAL_DIR = os.path.join(config.TMP_DIR_ROCKSDB, "wal")
NUM_KEYS = 32_000_000  # 8 GB of keys
CACHE_SIZE = 32_000_000_000  # 32 GB
MB_WRITE_PER_SEC = 2
COMPRESSION_TYPE = "none"
DURATION = 120
RAMP_SECS = 75
STAT_INTERVAL_SECONDS = 5
NB_RUNS = 5

LOAD_ENV = f"DB_DIR={DB_DIR} WAL_DIR={WAL_DIR} NUM_KEYS={NUM_KEYS} CACHE_SIZE={CACHE_SIZE} COMPRESSION_TYPE={COMPRESSION_TYPE}"
NUM_NEXTS_PER_SEEK = 200
BENCH_ENV = f"{LOAD_ENV} DURATION={DURATION} STATS_INTERVAL_SECONDS={STAT_INTERVAL_SECONDS} NUM_THREADS={NUM_THREADS} NUM_NEXTS_PER_SEEK={NUM_NEXTS_PER_SEEK}"
BENCHMARK_SCRIPT = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "rocksdb",
    "tools",
    "benchmark.sh",
)

BENCHES = [
    "readrandom",
    "multireadrandom",
    "fwdrange",
    "revrange",
    "readwhilewriting",
    "overwrite",
    "fwdrangewhilewriting",
    "revrangewhilewriting",
]

# These never mutate the DB, so one bulkload serves every round: reloading is
# ~90s of pure overhead per round, more than the measurement itself. The
# write-mixed benches do mutate it and must start from a fresh load each round.
READ_ONLY_BENCHES = {
    "readrandom",
    "multireadrandom",
    "fwdrange",
    "revrange",
}


def decomment(csvfile):
    for row in csvfile:
        raw = row.split("#")[0].strip()
        if raw:
            yield raw


def _bench_cmd(bench: str, output_dir: str, numactl: str) -> str:
    """The benchmark.sh shell command of one bench."""
    env = f"{BENCH_ENV} OUTPUT_DIR={output_dir}"
    if bench.endswith("whilewriting"):
        env += f" MB_WRITE_PER_SEC={MB_WRITE_PER_SEC}"
    batched = "--multiread_batched " if bench == "multireadrandom" else ""
    return f"{env} {numactl} {BENCHMARK_SCRIPT} {bench} {batched}--mmap_read=1"


def _drop_caches():
    sh("sync; echo 3 > /proc/sys/vm/drop_caches")


def _load_db(output_tag: str, numactl_invoc: str = ""):
    """Bulkload the database. Callers drop the caches afterwards."""
    output_dir = os.path.join(RESULT_DIR, "outputs", f"{output_tag}_load")
    shutil.rmtree(output_dir, ignore_errors=True)
    os.makedirs(output_dir, exist_ok=True)

    sh(
        f"{LOAD_ENV} OUTPUT_DIR={output_dir} {numactl_invoc} {BENCHMARK_SCRIPT} bulkload",
        cwd=BUILD_DIR,
    )


def _prepare_round(
    bench: str, output_tag: str, run_idx: int, numactl_invoc: str = ""
):
    """Bulkload if this round needs a fresh DB, otherwise just reset the caches.

    Either way the bench starts from a cold page cache, so the runs stay
    comparable with each other and with the per-round-reload results.
    """
    if run_idx == 0 or bench not in READ_ONLY_BENCHES:
        _load_db(output_tag, numactl_invoc)
    _drop_caches()


def _do_bench(
    tag: str,
    variant: str,
    run_idx: int,
    numactl_invoc: str = "",
    repl: bool = False,
):
    """Run a single benchmark and append the result to the CSV."""
    output_dir = os.path.join(RESULT_DIR, "outputs", f"{tag}-round{run_idx}")
    shutil.rmtree(output_dir, ignore_errors=True)
    os.makedirs(output_dir, exist_ok=True)

    report_path = os.path.join(output_dir, "report.tsv")

    bench_cmd = _bench_cmd(variant, output_dir, numactl_invoc)
    if repl:
        bench_cmd = repl_cmd(f"env {bench_cmd}")
    start_time = get_time()
    sh(bench_cmd, cwd=BUILD_DIR)
    end_time = get_time()

    with open(report_path, mode="r", newline="") as f:
        result = list(csv.DictReader(decomment(f), delimiter="\t"))[0]

    # report.tsv averages over the whole run, ramp-up included. Recompute
    # ops_sec / mb_sec from the per-second CSV, keeping only what is past
    # RAMP_SECS.
    #
    # benchmark.sh names that CSV benchmark_<bench>.t<threads>.log.r.csv for the
    # read benches, but run_change (overwrite) inserts a .s<syncval> before the
    # .log. Match both: an exact name misses overwrite, which then silently
    # keeps report.tsv's full-run average while every other bench reports a
    # steady-state window.
    per_sec_csv = glob.glob(
        os.path.join(
            output_dir, f"benchmark_{variant}.t{NUM_THREADS}*.log.r.csv"
        )
    )
    if per_sec_csv:
        with open(per_sec_csv[0], newline="") as f:
            rows = list(csv.DictReader(f))
        stable = [r for r in rows if int(r["secs_elapsed"]) > RAMP_SECS]
        if stable:
            stable_ops = sum(int(r["interval_qps"]) for r in stable) / len(
                stable
            )
            ops_report = float(result["ops_sec"])
            mb_report = float(result["mb_sec"])
            result["ops_sec"] = f"{stable_ops:.0f}"
            # scale mb_sec by the same ratio so bytes-per-op stays consistent
            if ops_report > 0:
                result["mb_sec"] = f"{mb_report * stable_ops / ops_report:.1f}"

    result["tag"] = tag
    result["nb_runs"] = run_idx
    result["start_time"] = start_time
    result["end_time"] = end_time

    # Append result to CSV (replace existing row with same tag if any)
    final_rows = []
    if os.path.exists(CSV_PATH):
        with open(CSV_PATH, mode="r", newline="") as f:
            reader = csv.DictReader(f)
            final_rows = list(reader)

    final_rows = [
        row
        for row in final_rows
        if not (row.get("tag") == tag and row.get("nb_runs") == str(run_idx))
    ]
    final_rows.append(result)

    with open(CSV_PATH, mode="w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=result.keys())
        writer.writeheader()
        writer.writerows(final_rows)


def prepare_dirs():
    os.makedirs(DB_DIR, exist_ok=True)
    os.makedirs(WAL_DIR, exist_ok=True)


def run_bench_rocksdb():
    prepare_dirs()
    sh("echo 0 > /proc/sys/kernel/numa_balancing")

    # variant tag, numactl, numa balancing
    variants = [
        ("default", "", False),
        ("imbalanced", "numactl --membind=0", False),
        ("interleaved", "numactl --interleave=all", False),
        ("balancing", "", True),
    ]

    for variant_tag, numactl, balancing in variants:
        sh(f"echo {int(balancing)} > /proc/sys/kernel/numa_balancing")
        for bench in BENCHES:
            tag = f"{variant_tag}-{bench}"
            for run_idx in range(NB_RUNS):
                _prepare_round(bench, f"{tag}-round{run_idx}", run_idx, numactl)
                _do_bench(tag, bench, run_idx, numactl)
    sh("echo 0 > /proc/sys/kernel/numa_balancing")


def run_bench_rocksdb_repl():
    prepare_dirs()

    for bench in BENCHES:
        for run_idx in range(NB_RUNS):
            _prepare_round(
                bench, f"patched-repl-{bench}-round{run_idx}", run_idx
            )
            repl_setup(0, [".sst"])
            _do_bench(
                f"patched-repl-{bench}",
                bench,
                run_idx,
                repl=True,
            )
