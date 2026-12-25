# SPARe artifact, ASPLOS 2027

SPARe replicates memory-mapped files across NUMA nodes. This repository contains
the kernels, the benchmarks and the results of the paper.

| | |
|---|---|
| `kernels/` | SPARe and its baseline (Linux 7.3), Mitosis, Hydra, Carrefour |
| `bench_*.py`, `plot_*.py`, `stats_*.py` | benchmarks, figures and tables |
| `microbench/` | page-table update, memory and first-access cost |
| `profiler.py` | reports how each mapped file is accessed |
| `output/` | `results/` and `plots/` of the benchmarks, created by the first run |
| `paper/` | results and figures of the paper; `paper-data/` is what the paper includes, exported by `OUT=paper just paper` |

The experiments use two machines running Debian 13, with root access. Absolute
values vary between runs; the trends should match the paper.

- **Gold**: 4 nodes, Xeon Gold 6130, Grid'5000 `yeti`
- **Silver**: 2 nodes, Xeon Silver 4216

## 1. Machine

Reservation of Gold, from the Grenoble frontend of Grid'5000:

```bash
oarsub -q default -t deploy -t exotic -p yeti-1 -l host=1,walltime=14 -r "<YYYY-MM-DD> 19:00:00" \
  "kadeploy3 debian13-min --env-version 2026101517 -m yeti-1.grenoble.grid5000.fr && sleep infinity"
```

On Gold, the repository must be in `/tmp`, as the root partition is too small. On
Silver, `/tmp` is in memory: use another directory and `export TMPDIR=/var/tmp`.

## 2. Installation

Duration: 15 min.

```bash
cd /tmp
apt-get update && apt-get install -y git
git clone --depth 1 https://github.com/riwanou/spare-asplos27-artifact.git
cd spare-asplos27-artifact
bash provision/install.sh           # open a new shell afterwards
git submodule update --init --depth 1
uv sync
just build
```

## 3. Experiments

The three experiments below are independent. The kernels are installed from
Debian's kernel, in 10 to 15 min each. `boot` closes the ssh connection; after
reconnecting, `uname -r` gives the running kernel. The benchmarks should run in
`tmux`.

Results are written to `output/results/`, figures to `output/plots/`, tables to
`output/plots/tables/` and `output/results/<machine>/stats/`. `OUT=<directory>`
selects another directory than `output/`, for benchmarks and figures.

### 3.1 Carrefour (Gold, 15 min)

The same microbenchmarks run on Carrefour and on SPARe, to compare the cost of
page-table updates and the memory used by replication. Carrefour uses Linux 3.6
and runs in a VM.

```bash
just -f kernels/justfile install spare
just -f kernels/justfile boot spare

just bench-carrefour                    # on Carrefour, 10 min
just bench-compare-spare                # on SPARe, 2 min
just stats-carrefour                    # both, side by side
```

### 3.2 Mitosis and Hydra (Silver, 40 min)

```bash
just -f kernels/justfile install mitosis-4.17
just -f kernels/justfile install hydra-6.5
just -f kernels/justfile install spare

just -f kernels/justfile boot mitosis-4.17
just bench-mitosis                      # 11 min

just -f kernels/justfile boot hydra-6.5
just bench-hydra                        # 11 min

just -f kernels/justfile boot spare
just bench-fio-pgt-spare                # 17 min

just plot-fio-pgtable
```

### 3.3 SPARe and Linux (Gold and Silver)

`spare` is Linux 7.3 with the NUMA replication patch, `linux` is the baseline,
Linux 7.3 without it. Most results require a benchmark on each kernel. All of
them: `just bench-spare` on `spare` (7 h), `just bench-linux` on `linux` (11 h 30).

```bash
just -f kernels/justfile install spare
just -f kernels/justfile install linux

just -f kernels/justfile boot spare
just bench-spare                        # or the commands of column "spare"

just -f kernels/justfile boot linux
just bench-linux                        # or the commands of column "linux"

just plot                               # or the commands of column "output"
```

| result | `spare` | time | `linux` | time | output |
|---|---|---|---|---|---|
| vector search | `just bench-ann-repl` | 10 min | `just bench-ann` | 45 min | `just plot-ann` |
| first access | same | | same | | `just stats-first-access` |
| RocksDB | `just bench-rocksdb-repl` | 2 h | `just bench-rocksdb` | 7 h 50 | `just plot-rocksdb` |
| llama.cpp | `just bench-llama-repl` | 12 min | `just bench-llama` | 1 h | `just plot-llama` |
| fio | `just bench-fio-repl` | 1 h 50 | `just bench-fio` | 1 h 20 | `just plot-fio` |
| memory pressure | `just bench-pressure-repl` | 30 min | `just bench-pressure` | 25 min | `just plot-pressure` |
| page-table updates | `just bench-pgtable-sync-repl` | 3 to 20 min | `just bench-pgtable-sync-baseline` | 1 min | `just plot-pgtable-sync` |
| locality | `just bench-locality-repl` | 10 min | | | `just stats` |
| profiler overhead | `just bench-profiler` | 45 min | | | `just stats-profiler` |

A Grid'5000 reservation lasts at most 14 h, so the two kernels require separate
reservations.

## 4. Figures on another computer

The machine is erased at the end of a reservation; `output/` must be copied
beforehand. The figures can then be drawn on any Linux computer with `git`,
`rsync`, a C++ compiler, [uv](https://docs.astral.sh/uv/) and
[just](https://just.systems):

```bash
git clone --depth 1 https://github.com/riwanou/spare-asplos27-artifact.git
cd spare-asplos27-artifact
uv sync

rsync -a root@<machine>:/tmp/spare-asplos27-artifact/output/ output/
just plot                               # 1 min, every available result
OUT=paper just plot                     # the results of the paper
```

In `paper/`, fio's Interleave (read ratios) ran on `spare` with replication disabled
by mistake, now fixed. No difference is expected.

## Kernels

| name | `uname -r` | sources |
|---|---|---|
| `spare` | `7.3.0-spare` | `kernels/spare-7.3`, changes only: `kernels/spare-7.3.patch` |
| `linux` | `7.3.0-linux` | the same tree without the patch: Linux 7.3 |
| `mitosis-4.17` | `4.17.0mitosis` | `kernels/mitosis-4.17` |
| `hydra-6.5` | `6.4.0` | `kernels/hydra-6.5` |
| Carrefour | `3.6.0-replication`, in the VM | `kernels/carrefour/linux`, built and started by `just bench-carrefour` |

## Using SPARe

Replication is enabled per process, inherited by its children, and applies to
the registered files:

```bash
R=/sys/kernel/mm/numa_replication
echo .usearch > $R/files                # substring of the path, at most 8; an empty line clears the list
(echo 1 > /proc/self/numa_repl && exec <program>)
cat /proc/<pid>/numa_repl_stat          # replicated pages, per node
```

The file must be mapped `MAP_SHARED` by a single process. In such a process, `mmap`
with `MAP_REPL` (`0x200000`) also selects a file or private anonymous memory
explicitly.

Settings in `/sys/kernel/mm/numa_replication/`:

| setting | default | description |
|---|---|---|
| `main_placement` | `bound` | placement of the main copy: `bound`, `first_touch`, `interleave`, or `dynamic` (interleaved under memory pressure) |
| `write_unreplication` | 0 | 1: unreplicate pages whose write cost exceeds the gain of local reads |
| `read_penalty` | 100 | extra cost of a read once the page is shared, in %; measured by `just read-penalty` |
| `write_retry_interval` | 60 | seconds before unreplicated pages are replicated again, 0: never |
| `restore_interval` | 1 | seconds between two attempts to restore replicas after memory pressure |
| `free_percent` | 10 | memory kept free by the restoration, in % |
| `pgtable_only` | 0 | 1: replicate the page tables only |

`profiler.py` reports, per mapped file, the share of pages accessed and written.
Files that are widely accessed and rarely written benefit from replication:

```bash
<program> & ./profiler.py $!
```
