import os
from config import (
    repl_cmd,
    repl_setup,
    sh,
    RESULT_DIR_MICROBENCH,
    RESULT_DIR_PGTABLE_SYNC,
)

BENCH_PGTABLE = "microbench/bench_pgtable"


def prepare_dirs(result_dir):
    os.makedirs(result_dir, exist_ok=True)


def run_repl(cmd: str) -> str:
    return repl_cmd(f"env {cmd}")


def get_numa_nodes():
    """Return the number of NUMA nodes on this system."""
    nodes = [
        d
        for d in os.listdir("/sys/devices/system/node/")
        if d.startswith("node")
    ]
    return len(nodes)


def run_bench_compare(system: str):
    """microbench/compare.sh, for Carrefour in its VM."""
    csv_dir = os.path.join(RESULT_DIR_MICROBENCH, "compare", system)
    prepare_dirs(csv_dir)
    if system == "carrefour":
        # the VM only sees this repository
        out = "kernels/carrefour/build/csv"
        sh(f"rm -rf {out} && mkdir {out}")
        run = f"CSV_DIR={out} microbench/compare.sh carrefour"
        sh(f"kernels/carrefour/vm.sh '{run}' && cp {out}/*.csv '{csv_dir}'")
    else:
        repl_setup(0, [])
        sh(
            f"PATH=$PWD/microbench:$PATH CSV_DIR='{csv_dir}'"
            " microbench/compare.sh spare"
        )


NB_RUNS_PGTABLE_SYNC = 5


def run_bench_pgtable_sync_once(variant: str, run: int, nnodes: int):
    result_dir = os.path.join(RESULT_DIR_PGTABLE_SYNC, f"run{run}")
    prepare_dirs(result_dir)
    sh("sync; echo 3 > /proc/sys/vm/drop_caches")

    # started on the last node, which gets the main copy: the result does not
    # depend on where the process happens to start
    cmd = (
        f"CSV_DIR={result_dir} VARIANT={variant} NNODES={nnodes}"
        f" REPLICATION={int(variant == 'on')}"
        f" numactl --cpunodebind={get_numa_nodes() - 1} ./{BENCH_PGTABLE} mmap"
    )
    sh(run_repl(cmd) if variant == "on" else cmd)


def run_bench_pgtable_sync(variants: list[str]):
    """The variants interleaved run after run, "on" for 1 to all nodes. "off"
    and "on" share a kernel and a boot; "baseline" runs on the stock kernel and
    is what the plot divides by."""
    num_nodes = get_numa_nodes()
    sh("echo 0 > /proc/sys/kernel/numa_balancing")
    for run in range(NB_RUNS_PGTABLE_SYNC):
        for variant in variants:
            for nnodes in range(1 if variant == "on" else num_nodes, num_nodes + 1):
                run_bench_pgtable_sync_once(variant, run, nnodes)
