# SPARe artifact, ASPLOS 2027

SPARe replicates memory-mapped files across NUMA nodes. This repository contains
the kernels, the benchmarks and the results of the paper.

| path | content |
|---|---|
| `kernels/` | SPARe and its baseline (Linux 7.3), Mitosis, Hydra, Carrefour |
| `scripts/` | benchmarks (`bench_*`), figures (`plot_*`) and tables (`stats_*`), run by `just` |
| `microbench/` | page-table update, memory and first-access cost |
| `scripts/profiler.py` | reports how each mapped file is accessed |
| `output/` | `results/` and `plots/` of the benchmarks, created by the first run |
| `paper/` | results and figures of the paper; `paper-data/` is what the paper includes, exported by `OUT=paper just paper` |

## 1. Requirements

Debian 13 with root access, on two machines:

- **Gold**: 4 nodes, 4x Xeon Gold 6130 (64 cores), 768 GB of memory, SATA SSD (Grid'5000 `yeti`)
- **Silver**: 2 nodes, 2x Xeon Silver 4216 (32 cores), 376 GB of memory, SATA SSD

Similar Intel machines with 4 and 2 nodes, and 100 GB of free disk space, should show
the same trends. Their CPU name must be added to `ARCH_SUBNAMES` in `scripts/config.py`
for the figures. For fio, `just read-penalty` measures their
read penalty with Intel MLC, which it downloads; it replaces the value of `gold` or
`silver` in `READ_PENALTY`, in `scripts/bench_fio.py`.

Clone the repository on a disk, not in a `tmpfs`: the experiments reboot the machine.

## 2. Installation

Duration: 15 min.

```bash
apt-get update && apt-get install -y git
git clone --depth 1 https://github.com/riwanou/spare-asplos27-artifact.git
cd spare-asplos27-artifact
bash provision/install.sh           # open a new shell afterwards
git submodule update --init --depth 1
uv sync
just build
```

The Mitosis, Hydra and Carrefour kernels are built in Docker containers.

From the Zenodo archive, extract it instead of cloning, and skip `git submodule update`: RocksDB is included.

### Basic test

Duration: 15 min to install the kernel, 2 min to run.

```bash
just -f kernels/justfile install spare
just -f kernels/justfile boot spare     # closes the ssh connection

cat /sys/kernel/mm/numa_replication/main_placement
just bench-compare-spare stats-carrefour
```

`cat` prints `[bound] first_touch interleave dynamic`; the file only exists
on the `spare` kernel. The last line of the table is the memory used by a region
replicated on every node, one copy per node: 4.0x on Gold, 2.0x on Silver.

## 3. Experiments

The three experiments below are independent. The kernels are installed from
Debian's kernel, in 10 to 15 min each. `boot` closes the ssh connection; after
reconnecting, `uname -r` gives the running kernel. `reboot` returns to Debian's.
The benchmarks should run in `tmux`.

Results are written to `output/results/`, figures to `output/plots/`, tables to
`output/plots/tables/` and `output/results/<machine>/stats/`. `OUT=<directory>`
selects another directory than `output/`, for benchmarks and figures.

### 3.1 Carrefour (Table 2, Gold, 15 min)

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

### 3.2 Mitosis and Hydra (Figure 2, Silver, 40 min)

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

| result | in the paper | `spare` | time | `linux` | time | output |
|---|---|---|---|---|---|---|
| vector search | Figure 7, Table 3 | `just bench-ann-repl` | 10 min | `just bench-ann` | 45 min | `just plot-ann`, `just stats` |
| first access | 6.1.3 | same, and `just bench-compare-spare` | 2 min | same | | `just stats-first-access` |
| RocksDB | Figure 5 | `just bench-rocksdb-repl` | 2 h | `just bench-rocksdb` | 7 h 50 | `just plot-rocksdb` |
| llama.cpp | Figure 6 | `just bench-llama-repl` | 12 min | `just bench-llama` | 1 h | `just plot-llama` |
| fio | Figure 4 | `just bench-fio-repl` | 1 h 50 | `just bench-fio` | 1 h 20 | `just plot-fio` |
| memory pressure | Figure 8 | `just bench-pressure-repl` | 30 min | `just bench-pressure` | 25 min | `just plot-pressure` |
| page-table updates | Figure 3 | `just bench-pgtable-sync-repl` | 3 to 20 min | `just bench-pgtable-sync-baseline` | 1 min | `just plot-pgtable-sync` |
| locality | Table 1 | `just bench-locality-repl` | 10 min | | | `just stats` |
| profiler overhead | 4.3 | `just bench-profiler` | 45 min | | | `just stats-profiler` |

## 4. Figures on another computer

The figures can be drawn on any Linux computer with `git`, `rsync`, a C++ compiler,
[uv](https://docs.astral.sh/uv/) and [just](https://just.systems), from a copy of
`output/`:

```bash
git clone --depth 1 https://github.com/riwanou/spare-asplos27-artifact.git
cd spare-asplos27-artifact
uv sync

rsync -a root@<machine>:<path>/spare-asplos27-artifact/output/ output/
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

`scripts/profiler.py` reports, per mapped file, the share of pages accessed and written.
Files that are widely accessed and rarely written benefit from replication:

```bash
<program> & ./scripts/profiler.py $!
```

## License

MIT, see `LICENSE`. The kernels, including SPARe, are under GPL-2.0; fio, llama.cpp
and RocksDB keep their own licenses.
