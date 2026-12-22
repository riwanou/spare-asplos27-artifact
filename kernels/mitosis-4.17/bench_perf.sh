#!/bin/bash

BENCH=$(dirname "$0")/mitosis_bench
PERF=$(dirname "$0")/tools/perf/perf
NUMACTL=$(dirname "$0")/mitosis-numactl/numactl
NTHREADS=${1:-2}
EVENTS="tlb:tlb_flush"

echo "=== norepl  threads=$NTHREADS ==="
echo 3 > /proc/sys/vm/drop_caches
time "$PERF" stat -e "$EVENTS" -- "$BENCH" "$NTHREADS"

echo ""
echo "=== repl  threads=$NTHREADS ==="
echo 3 > /proc/sys/vm/drop_caches
time "$PERF" stat -e "$EVENTS" -- "$NUMACTL" --pgtablerepl=all "$BENCH" "$NTHREADS"
echo ""
