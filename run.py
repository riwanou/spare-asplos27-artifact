"""One bench, plot or stat by name, see the justfile."""

import importlib
import sys

import bench_ann
import bench_fio
import bench_llama
import bench_locality
import bench_micro
import bench_profiler
import bench_rocksdb
import config
import monitoring
import pressure

# run under the monitoring, which saves its csvs under the bench name
MONITORED = {
    "ann": bench_ann.run_bench_ann,
    "ann-repl": bench_ann.run_bench_ann_repl,
    "locality": bench_locality.run_bench_locality,
    "ann-pressure": pressure.run_bench_pressure,
    "ann-pressure-repl": pressure.run_bench_pressure_repl,
    "rocksdb": bench_rocksdb.run_bench_rocksdb,
    "rocksdb-repl": bench_rocksdb.run_bench_rocksdb_repl,
    "fio": bench_fio.run_bench_fio,
    "fio-repl": bench_fio.run_bench_fio_repl,
    "fio-written": bench_fio.run_bench_fio_written,
    "fio-written-default": bench_fio.run_bench_fio_written_default,
    "fio-pgt-spare": bench_fio.run_bench_fio_pgt_spare,
    "fio-pgt-mitosis": bench_fio.run_bench_fio_pgt_mitosis,
    "fio-pgt-hydra": bench_fio.run_bench_fio_pgt_hydra,
    "llama": bench_llama.run_bench_llama,
    "llama-repl": bench_llama.run_bench_llama_repl,
}

PLAIN = {
    "build-ann": (bench_ann.build_ann,),
    "bench-pgtable-sync-baseline": (bench_micro.run_bench_pgtable_sync, ["baseline"]),
    "bench-pgtable-sync-repl": (bench_micro.run_bench_pgtable_sync, ["off", "on"]),
    "bench-carrefour": (bench_micro.run_bench_compare, "carrefour"),
    "bench-spare": (bench_micro.run_bench_compare, "spare"),
    "bench-profiler": (bench_profiler.run_bench_profiler,),
}

# plot-ann -> plot_ann.make_plot_ann()
FIGURES = [
    "plot-ann",
    "plot-rocksdb",
    "plot-llama",
    "plot-fio",
    "plot-fio-pgtable",
    "plot-pressure",
    "plot-pgtable-sync",
    "stats-monitoring",
    "stats-pressure",
    "stats-carrefour",
    "stats-first-access",
    "stats-profiler",
]


def run_monitored(name: str):
    # finer for pressure, to catch the reclaim transient at each step
    interval = (
        pressure.SAMPLE_INTERVAL if "pressure" in name else monitoring.INTERVAL
    )
    monitor = monitoring.Monitoring(name, interval)
    monitor.start()
    try:
        MONITORED[name]()
    finally:
        monitor.mv_output_files()
        monitor.stop()


name = sys.argv[1] if len(sys.argv) == 2 else ""
if name in FIGURES:
    module = name.replace("-", "_")
    getattr(importlib.import_module(module), f"make_{module}")()
elif name in MONITORED:
    config.tune_machine()
    run_monitored(name)
elif name in PLAIN:
    config.tune_machine()
    fn, *args = PLAIN[name]
    fn(*args)
else:
    sys.exit("usage: run.py " + "|".join([*MONITORED, *PLAIN, *FIGURES]))
