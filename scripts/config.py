import multiprocessing
import os
import re
import sys
import subprocess
import tempfile
import datetime

LINUX_COLOR = "Oranges"
CARREFOUR_COLOR = "Greens"
SPARE_COLOR = "Blues"
# Linux Vanilla bars, a soft take on the pressure plot's first touch yellow
VANILLA_COLOR = "#fccd43"

ARCH_SUBNAMES = {
    "IntelR_XeonR_Gold_6130_CPU_@_2.10GHz_X86_64": "gold",
    "IntelR_XeonR_Silver_4216_CPU_@_2.10GHz_X86_64": "silver",
}

# the area of microbench/bench_common.h
MICROBENCH_KB = 128 * 1024

REPL_SYSFS = "/sys/kernel/mm/numa_replication"
REPL_PLACEMENTS = ["bound", "first_touch", "interleave", "dynamic"]


def repl_setup(placement: int, exts: list[str]):
    """Main placement and the replicated files."""
    repl_knob("main_placement", REPL_PLACEMENTS[placement])
    sh(f"echo > {REPL_SYSFS}/files")
    for ext in exts:
        repl_knob("files", ext)


def repl_knob(name: str, value):
    sh(f"echo {value} > {REPL_SYSFS}/{name}")


def repl_cmd(cmd: str) -> str:
    """cmd replicated: the flag is per process, its children inherit it."""
    return f"(echo 1 > /proc/self/numa_repl && exec {cmd})"


def get_safe_platform_string():
    arch = os.uname().machine.upper()
    brand_raw = "unknown-cpu"
    try:
        with open("/proc/cpuinfo", "r") as f:
            for line in f:
                if "model name" in line:
                    brand_raw = line.split(":", 1)[1].strip()
                    break
    except Exception as e:
        print(f"Warning: Could not read CPU info from /proc. Error: {e}", file=sys.stderr)

    platform_name = re.sub(
        r"\s+",
        "_",
        re.sub(r"[()]", "", brand_raw).strip(),
    )

    return f"{platform_name}_{arch}"


NUM_THREADS = multiprocessing.cpu_count()
PLATFORM = get_safe_platform_string()

# paths are anchored to the repo, whatever the caller's directory
SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(SCRIPTS_DIR)

KERNELS_DIR = os.path.join(ROOT_DIR, "kernels")
HYDRA_NUMACTL = os.path.join(KERNELS_DIR, "hydra-6.5/hydra-numactl/numactl")
MITOSIS_NUMACTL = os.path.join(
    KERNELS_DIR, "mitosis-4.17/mitosis-numactl/numactl"
)

TMP_DIR = tempfile.gettempdir()
ROCKSDB_DATA_DIR = os.path.join(ROOT_DIR, "rocksdb-data")  # on disk, unlike /tmp

# the ann bench's inputs: both are gitignored, so they are per machine
ANN_DATA_DIR = os.path.join(ROOT_DIR, "ann", "data")
ANN_INDEX_DIR = os.path.join(ROOT_DIR, "ann", "indices")

# results/ and plots/ go here, OUT=paper for the paper's
OUT_DIR = os.path.join(ROOT_DIR, os.environ.get("OUT", "output"))

RESULT_DIR = os.path.join(OUT_DIR, "results")
RESULT_DIR_ANN = os.path.join(RESULT_DIR, PLATFORM, "ann")
RESULT_DIR_LOCALITY = os.path.join(RESULT_DIR, PLATFORM, "locality")
RESULT_DIR_ROCKSDB = os.path.join(RESULT_DIR, PLATFORM, "rocksdb")
RESULT_DIR_FIO = os.path.join(RESULT_DIR, PLATFORM, "fio")
RESULT_DIR_MICROBENCH = os.path.join(RESULT_DIR, PLATFORM, "microbench")
RESULT_DIR_PGTABLE_SYNC = os.path.join(RESULT_DIR_MICROBENCH, "pgtable_sync")
RESULT_DIR_LLAMA = os.path.join(RESULT_DIR, PLATFORM, "llama")
RESULT_DIR_PROFILER = os.path.join(RESULT_DIR, PLATFORM, "profiler")
RESULT_DIR_PRESSURE = os.path.join(RESULT_DIR, PLATFORM, "pressure")

PLOT_DIR = os.path.join(OUT_DIR, "plots")
PLOT_DIR_ANN = os.path.join(PLOT_DIR, "ann")
PLOT_DIR_ROCKSDB = os.path.join(PLOT_DIR, "rocksdb")
PLOT_DIR_FIO = os.path.join(PLOT_DIR, "fio")
PLOT_DIR_LLAMA = os.path.join(PLOT_DIR, "llama")
PLOT_DIR_PRESSURE = os.path.join(PLOT_DIR, "pressure")
PLOT_DIR_PRESSURE_DETAILS = os.path.join(PLOT_DIR_PRESSURE, "details")
PLOT_DIR_MICROBENCH = os.path.join(PLOT_DIR, "microbench")
PLOT_DIR_PGTABLE_SYNC = os.path.join(PLOT_DIR_MICROBENCH, "pgtable_sync")

MONITOR_DIR = os.path.join(RESULT_DIR, PLATFORM, "monitor")
MONITOR_PCM = os.path.join(MONITOR_DIR, "pcm")
MONITOR_PCM_MEMORY = os.path.join(MONITOR_DIR, "pcm_memory")
MONITOR_MEM = os.path.join(MONITOR_DIR, "mem")
MONITOR_PERF = os.path.join(MONITOR_DIR, "perf")


def sh(cmd, cwd=None):
    # default to the repo, not the caller's cwd: these commands run the
    # benches by relative script name ("uv run scripts/run_ann.py")
    print(f"$ {cmd}")
    subprocess.run(
        cmd,
        shell=True,
        check=True,
        cwd=cwd or ROOT_DIR,
        executable="/bin/bash",
    )


# legend text, the same sans on every plot
LEGEND_FONT = "DejaVu Sans"


def tune_machine():
    """The provision/run_bench.sh settings, applied by every bench so a run
    does not depend on how it was launched."""
    sh("echo 0 > /proc/sys/kernel/numa_balancing")
    sh("for g in /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor; do echo performance > $g; done")
    sh("echo 1 > /sys/devices/system/cpu/intel_pstate/no_turbo")
    sh("grep -q '\\[never\\]' /sys/kernel/mm/transparent_hugepage/enabled || echo never > /sys/kernel/mm/transparent_hugepage/enabled")


def get_time():
    return datetime.datetime.now().isoformat()
