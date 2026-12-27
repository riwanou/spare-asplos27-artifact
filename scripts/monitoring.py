"""pcm, pcm-memory, perf and meminfo sampled for the whole run of a bench."""

import ctypes
import ctypes.util
import datetime
import os
import shutil
import signal
import subprocess

from config import (
    MONITOR_DIR,
    MONITOR_MEM,
    MONITOR_PCM,
    MONITOR_PCM_MEMORY,
    MONITOR_PERF,
    SCRIPTS_DIR,
    sh,
)

INTERVAL = 1.0
PR_SET_PDEATHSIG = 1

# numa balancing task placement: move = task sent to its preferred node,
# swap = two tasks exchanged, stick = the balancer gave up on a move
NUMA_SCHED_EVENTS = ["sched_move_numa", "sched_swap_numa", "sched_stick_numa"]


def set_pdeathsig():
    libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
    if libc.prctl(PR_SET_PDEATHSIG, signal.SIGKILL) != 0:
        raise OSError(ctypes.get_errno(), "SET_PDEATHSIG")


class Monitoring:
    def __init__(self, label: str, interval: float = INTERVAL):
        self.label = label
        self.interval = str(interval)
        self.procs = []

    def spawn(self, *cmd, **kwargs):
        try:
            self.procs.append(
                subprocess.Popen(cmd, preexec_fn=set_pdeathsig, **kwargs)
            )
        except OSError as e:
            print(f"[WARN] could not start {cmd[0]}: {e}")

    def start(self):
        os.makedirs(MONITOR_DIR, exist_ok=True)
        sh("modprobe msr")
        self.spawn("pcm", self.interval, f"-csv={MONITOR_PCM}_tmp.csv", "-nc")
        self.spawn(
            "pcm-memory", self.interval, f"-csv={MONITOR_PCM_MEMORY}_tmp.csv"
        )
        self.spawn(
            *("uv", "run", f"{SCRIPTS_DIR}/collect_mem.py"),
            *("-i", self.interval, "-csv", f"{MONITOR_MEM}_tmp.csv"),
        )
        self.start_perf()

    def start_perf(self):
        # perf stat writes to stderr, and timestamps each line relative to its
        # own start, so anchor them with a first line
        with open(f"{MONITOR_PERF}_tmp.csv", "w") as out:
            out.write(f"# start {datetime.datetime.now().isoformat()}\n")
            out.flush()
            self.spawn(
                *("perf", "stat", "-a", "-x,"),
                *("-e", ",".join(f"sched:{e}" for e in NUMA_SCHED_EVENTS)),
                *("-M", "tma_memory_bound_group"),
                *("-I", str(int(float(self.interval) * 1000))),
                stdout=subprocess.DEVNULL,
                stderr=out,
            )

    def stop(self):
        for proc in self.procs:
            proc.terminate()

    def mv_output_files(self):
        for name in (MONITOR_PERF, MONITOR_PCM, MONITOR_PCM_MEMORY, MONITOR_MEM):
            try:
                shutil.copy(f"{name}_tmp.csv", f"{name}_{self.label}.csv")
            except OSError as e:
                print(f"[WARN] no {name} capture: {e}")
