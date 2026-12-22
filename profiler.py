#!/usr/bin/env python3
"""profiler.py PID: per file mapped by PID and all its descendants, the share of
its resident pages accessed and written between two passes (debugfs
numa_file_probe)

  program args & SHOW=5 ./profiler.py $!

  INT=1 s between passes, DUR=0 s (0: until the processes exit or ctrl-c), WAIT=0 s before
  the first, SHOW=0 s between two tables since the start (0: one at the end)
"""
import os
import sys
import time
from collections import defaultdict

P = "/sys/kernel/debug/numa_file_probe"
if len(sys.argv) != 2:
    sys.exit(__doc__)
root = sys.argv[1]
env = lambda k, v: float(os.environ.get(k, v))
dt, dur, show = env("INT", 1), env("DUR", 0), env("SHOW", 0)


def sample(pid):
    with open(f"{P}/pid", "w") as f:
        f.write(pid)
    with open(f"{P}/sample") as f:
        return f.read().splitlines()


def tree():
    """root and its descendants"""
    kids = defaultdict(list)
    for d in os.listdir("/proc"):
        try:
            with open(f"/proc/{d}/stat") as f:
                kids[f.read().rsplit(")", 1)[1].split()[1]].append(d)
        except (OSError, IndexError):
            pass
    pids = [root] if os.path.exists(f"/proc/{root}") else []
    for p in pids:
        pids += kids[p]
    return pids


def si(x):
    for unit in ("", "k", "M", "G"):
        if x < 1000:
            return f"{x:.0f}{unit}"
        x /= 1000
    return f"{x:.0f}T"


def report():
    if not n:
        return
    ms = (time.monotonic() - start) / n * 1000
    print(f"\n{n} passes, one every {ms:.0f} ms")
    w = max(map(len, acc), default=4)
    print(f"{'file':<{w}} {'size':>8} {'touched':>7} {'written':>7} {'accesses':>8} {'writes':>6}")
    for p in sorted(acc, key=lambda p: young_sum[p]):
        if acc[p] / n < 0.001:
            continue
        print(f"{p:<{w}} {size[p] / 2**20:7.1f}M {100 * acc[p] / n:6.0f}% {100 * wr[p] / n:6.0f}% "
              f"{si(young_sum[p]):>8} {si(dirty_sum[p]):>6}")


print("touched / written: share of resident pages accessed / written per pass")
print("accesses / writes: pages accessed / written in a pass, summed over passes")
time.sleep(env("WAIT", 0))
seen = set()
start = time.monotonic()
n = 0
size, acc, wr = defaultdict(int), defaultdict(float), defaultdict(float)
young_sum, dirty_sum = defaultdict(int), defaultdict(int)
last = start
while not dur or time.monotonic() - start < dur:
    try:
        pids = tree()
        if not pids:
            break
        # a new process: a first pass to clear its bits
        for pid in set(pids) - seen:
            try:
                sample(pid)
            except OSError:
                pass
        seen.update(pids)
        time.sleep(dt)
        # a file can be mapped several times and by several processes: sum them
        one = defaultdict(lambda: [0, 0, 0, 0])
        for pid in pids:
            sz = defaultdict(int)
            try:
                lines = sample(pid)
            except OSError:  # exited
                continue
            for line in lines:
                lo, hi, young, dirty, present, path = line.split(maxsplit=5)
                path = os.path.basename(path)
                sz[path] += int(hi, 16) - int(lo, 16)
                f = one[path]
                f[0] = max(f[0], sz[path])
                f[1] += int(young)
                f[2] += int(dirty)
                f[3] += int(present)
    except KeyboardInterrupt:
        break
    n += 1
    for path, (sz, young, dirty, present) in one.items():
        size[path] = max(size[path], sz)
        acc[path] += young / present
        wr[path] += dirty / present
        young_sum[path] += young
        dirty_sum[path] += dirty
    if show and time.monotonic() - last >= show:
        last = time.monotonic()
        report()

report()
