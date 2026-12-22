"""Sample the system and per node memory counters to a csv, in kB."""

import argparse
import csv
import glob
import os
import time

from config import get_time

COMMON = {
    "dirty": "Dirty",
    "anon": "AnonPages",
    "mapped": "Mapped",
    "pageTable": "PageTables",
}
SYSTEM = {
    "total": "MemTotal",
    "free": "MemFree",
    "available": "MemAvailable",
    **COMMON,
}
NODE = {"total": "MemTotal", "free": "MemFree", "used": "MemUsed", **COMMON}


def read_meminfo(path: str, fields: dict, prefix: str = "") -> dict:
    values = {}
    with open(path) as f:
        for line in f:
            # "MemFree: 1 kB", or "Node 0 MemFree: 1 kB"
            key, value = line.split(":")
            values[key.split()[-1]] = int(value.split()[0])
    return {prefix + name: values.get(key, 0) for name, key in fields.items()}


def sample() -> dict:
    row = {"time": get_time(), **read_meminfo("/proc/meminfo", SYSTEM)}
    for node in sorted(glob.glob("/sys/devices/system/node/node[0-9]*")):
        prefix = os.path.basename(node).replace("node", "Node") + "_"
        row |= read_meminfo(f"{node}/meminfo", NODE, prefix)
    return row


parser = argparse.ArgumentParser()
parser.add_argument("-i", type=float, default=1.0, help="seconds between samples")
parser.add_argument("-csv", required=True)
args = parser.parse_args()

with open(args.csv, "w", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=list(sample()))
    writer.writeheader()
    while True:
        writer.writerow(sample())
        f.flush()
        time.sleep(args.i)
