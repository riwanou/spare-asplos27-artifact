#!/bin/sh
# compare.sh <carrefour|spare>: the same runs on both systems, csvs in $CSV_DIR.
# Carrefour runs it in its VM (just bench-carrefour), SPARe on the machine.
system=$1
export ROUNDS=5
nodes=$(ls -d /sys/devices/system/node/node[0-9]* | wc -l)

run() { # run <replication: 0 or 1> <settings and bench>
    repl=$1; shift
    echo "$system, replication $repl: $*"
    if [ "$system" = carrefour ]; then
        env REPLICATION=$repl "$@" > /dev/null
    else
        # main copy on the last node, where the process starts
        (echo $repl > /proc/self/numa_repl &&
            exec numactl --cpunodebind=$((nodes - 1)) env REPLICATION=$repl "$@" > /dev/null)
    fi || echo FAILED
}

# how each system is asked to replicate an area
[ "$system" = carrefour ] && how=madvise || how=mmap

# page-table updates: every cpu of 1 to all nodes reads the area, then one
# thread unmaps it page by page
run 0 VARIANT=off bench_pgtable $how
for n in $(seq $nodes); do
    run 1 VARIANT=on NNODES=$n bench_pgtable $how
done

# memory: one thread on each of 1 to all nodes reads the area
for n in $(seq $nodes); do
    run 1 bench_mem $how $n
done

# first access: the same threads, SPARe only, Carrefour does not copy on access
[ "$system" = carrefour ] || for n in $(seq $nodes); do
    run 1 bench_alloc $how $n
done
