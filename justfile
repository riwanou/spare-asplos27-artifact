out := env("OUT", "output")

build: build-rocksdb build-fio build-llama build-micro build-ann

# everything, by kernel
bench-linux: bench-ann bench-pressure bench-rocksdb bench-llama bench-fio bench-pgtable-sync-baseline
bench-spare: bench-ann-repl bench-pressure-repl bench-rocksdb-repl bench-llama-repl bench-fio-repl bench-fio-pgt-spare bench-locality-repl bench-pgtable-sync-repl bench-compare-spare bench-profiler
bench-mitosis: bench-fio-pgt-mitosis
bench-hydra: bench-fio-pgt-hydra

# every figure and table, from output/results/ to output/plots/. OUT=<dir> for
# another set of results than output/, OUT=paper for ours
plot:
    #!/usr/bin/env bash
    for p in plot-{ann,rocksdb,llama,fio,fio-pgtable,pressure,pgtable-sync} stats{,-pressure,-carrefour,-first-access,-profiler}; do
        just $p || skipped="${skipped:-} $p"
    done
    echo "not plotted, results missing:${skipped:- none}"

build-rocksdb:
    #!/usr/bin/env bash
    set -euxo pipefail
    mkdir -p rocksdb/build
    cd rocksdb/build
    cmake -DCMAKE_BUILD_TYPE=Release -DFAIL_ON_WARNINGS=OFF -DWITH_ZSTD=ON ..
    make -j

build-micro:
    make -C microbench -j

build-fio:
    make -C fio-3.40 -j

build-ann:
    uv run scripts/run.py build-ann

build-llama:
    #!/usr/bin/env bash
    cd llama.cpp

    set -euxo pipefail
    wget -O- https://apt.repos.intel.com/intel-gpg-keys/GPG-PUB-KEY-INTEL-SW-PRODUCTS.PUB \
        | gpg --dearmor | tee /usr/share/keyrings/oneapi-archive-keyring.gpg > /dev/null
    echo "deb [signed-by=/usr/share/keyrings/oneapi-archive-keyring.gpg] https://apt.repos.intel.com/oneapi all main" | tee /etc/apt/sources.list.d/oneAPI.list
    apt update

    apt-get install -y intel-oneapi-mkl-devel-2026.2=2026.2.2-7
    apt-get install -y intel-oneapi-compiler-dpcpp-cpp-2026.2=2026.2.1-990
    apt install -y pkg-config
    apt-get install -y libcurl4-openssl-dev

    [ ! -f "Llama-3.1-Tulu-3-8B-Q8_0.gguf" ] && wget "https://huggingface.co/lmstudio-community/Llama-3.1-Tulu-3-8B-GGUF/resolve/7033c16b4f79f8708a27d80bf2ae0c6537253d1b/Llama-3.1-Tulu-3-8B-Q8_0.gguf?download=true" -O Llama-3.1-Tulu-3-8B-Q8_0.gguf

    set +u
    . /opt/intel/oneapi/setvars.sh --config={{justfile_directory()}}/provision/oneapi.cfg
    set -u

    cmake -B build -DGGML_BLAS=ON -DGGML_BLAS_VENDOR=Intel10_64lp -DCMAKE_C_COMPILER=icx -DCMAKE_CXX_COMPILER=icpx -DGGML_NATIVE=ON
    cmake --build build --config Release --target llama-bench -- -j$(nproc)

bench-rocksdb:
    uv run scripts/run.py rocksdb

bench-rocksdb-repl:
    uv run scripts/run.py rocksdb-repl

bench-ann:
    uv run scripts/run.py ann

bench-ann-repl:
    uv run scripts/run.py ann-repl

bench-locality-repl:
    uv run scripts/run.py locality

bench-pressure:
    uv run scripts/run.py ann-pressure

bench-pressure-repl:
    uv run scripts/run.py ann-pressure-repl

# fio read penalty: random 4 KiB page reads on every cpu, each on local memory
# vs one shared interleaved buffer, P = 100 (local / il - 1)
read-penalty:
    #!/usr/bin/env bash
    set -euo pipefail
    if [ ! -x mlc/Linux/mlc ]; then
        mkdir -p mlc
        curl -sL https://downloadmirror.intel.com/926327/mlc_v3.13.tgz | tar -xz -C mlc
        chmod +x mlc/Linux/mlc
    fi
    PYTHONPATH=scripts uv run python -c "import config; config.tune_machine()"
    bw() { "$@" mlc/Linux/mlc --loaded_latency -d0 -t20 -R -b200m | tail -1 | awk '{print $3}'; }
    local=$(bw env)
    il=$(bw numactl --interleave=all)
    echo "local $local MB/s, interleaved $il MB/s"
    awk -v l=$local -v i=$il 'BEGIN { printf "read_penalty %.0f\n", 100 * (l / i - 1) }'

bench-fio:
    uv run scripts/run.py fio
    uv run scripts/run.py fio-written-default

bench-fio-repl:
    uv run scripts/run.py fio-repl
    uv run scripts/run.py fio-written

bench-fio-pgt-spare:
    uv run scripts/run.py fio-pgt-spare

bench-fio-pgt-mitosis:
    uv run scripts/run.py fio-pgt-mitosis

bench-fio-pgt-hydra:
    uv run scripts/run.py fio-pgt-hydra

bench-llama:
    #!/usr/bin/env bash
    . /opt/intel/oneapi/setvars.sh --config={{justfile_directory()}}/provision/oneapi.cfg
    uv run scripts/run.py llama

bench-llama-repl:
    #!/usr/bin/env bash
    . /opt/intel/oneapi/setvars.sh --config={{justfile_directory()}}/provision/oneapi.cfg
    uv run scripts/run.py llama-repl

plot-ann:
    uv run scripts/run.py plot-ann

plot-rocksdb:
    uv run scripts/run.py plot-rocksdb

plot-llama:
    uv run scripts/run.py plot-llama

plot-fio:
    uv run scripts/run.py plot-fio

plot-fio-pgtable:
    uv run scripts/run.py plot-fio-pgtable

bench-pgtable-sync-baseline:
    uv run scripts/run.py bench-pgtable-sync-baseline

bench-pgtable-sync-repl:
    uv run scripts/run.py bench-pgtable-sync-repl

plot-pgtable-sync:
    uv run scripts/run.py plot-pgtable-sync

# page-table updates and memory, the same runs for both: microbench/compare.sh
bench-compare-spare: build-micro
    uv run scripts/run.py bench-spare

# cost of profiler.py on the application, and what it reports
bench-profiler:
    uv run scripts/run.py bench-profiler

stats-profiler: (_table "profiler")

build-carrefour:
    just -f kernels/carrefour/justfile build

# a command in Carrefour's VM, or a shell: just carrefour bench_pgtable madvise 4
carrefour *cmd:
    kernels/carrefour/vm.sh '{{cmd}}'

# in its VM, from any kernel
bench-carrefour: build-carrefour
    uv run scripts/run.py bench-carrefour

stats-carrefour: (_table "carrefour")

stats-first-access: (_table "first-access")

plot-pressure:
    uv run scripts/run.py plot-pressure

stats:
    uv run scripts/run.py stats-monitoring

stats-pressure:
    uv run scripts/run.py stats-pressure

# print a table and keep it with the figures
_table name:
    #!/usr/bin/env bash
    set -euo pipefail
    file="{{out}}/plots/tables/{{name}}.txt"
    mkdir -p "$(dirname "$file")"
    uv run scripts/run.py stats-{{name}} | tee "$file"
    [ -s "$file" ] || rm "$file" # no results

# what the paper uses, laid out clean in dest
paper dest=(out / "paper-data"):
    #!/usr/bin/env bash
    set -euo pipefail
    mkdir -p "{{dest}}"; D="$(cd "{{dest}}" && pwd)"
    cd "{{out}}"
    [ "$D" != "$PWD" ] || { echo "dest holds the results themselves"; exit 1; }
    rm -rf "$D"/{figures,figures-details,tables,stats,results}
    put() { # put <dest dir> <source>...
        local to="$D/$1"; shift; mkdir -p "$to"
        for f in "$@"; do
            if [ -e "$f" ]; then cp -r "$f" "$to/"; else echo "missing: $f"; fi
        done
    }
    P=plots
    put figures/ann $P/ann/gold_ann.pdf $P/ann/silver_ann.pdf $P/ann/legend.pdf
    put figures/rocksdb $P/rocksdb/gold_rocksdb.pdf $P/rocksdb/silver_rocksdb.pdf
    put figures/llama $P/llama/gold_llama.pdf $P/llama/silver_llama.pdf
    put figures/pgtable_sync $P/microbench/pgtable_sync/{gold,silver,silver_gold,legend}.pdf
    put figures/fio $P/fio/{gold,silver}_{uniform,written}_{read,write}.pdf $P/fio/legend.pdf \
        $P/fio/{gold,silver}_fio_pgtable.pdf
    put figures/pressure $P/pressure/gold_qps.pdf $P/pressure/silver_qps.pdf $P/pressure/qps_legend.pdf
    put figures-details $P/ann/{gold,silver}_ann_abs.pdf $P/rocksdb/{gold,silver}_rocksdb_abs.pdf \
        $P/llama/{gold,silver}_llama_abs.pdf $P/pressure/details/*
    put tables $P/tables/*
    for m in "gold-x4 IntelR_XeonR_Gold_6130_CPU_@_2.10GHz_X86_64" \
             "silver-x2 IntelR_XeonR_Silver_4216_CPU_@_2.10GHz_X86_64"; do
        set -- $m; n=$1; R="results/$2"
        put stats/$n $R/stats/*.csv $R/stats/compare $R/stats/details
        put results/$n/ann $R/ann/*.csv
        put results/$n/fio $R/fio/*.csv $R/fio/*.jsonl
        put results/$n/llama $R/llama/*
        put results/$n/locality $R/locality/*.csv
        put results/$n/pgtable_sync $R/microbench/pgtable_sync/*
        put results/$n/microbench $R/microbench/compare
        put results/$n/pressure $R/pressure/*
        put results/$n/profiler $R/profiler/*
        put results/$n/rocksdb $R/rocksdb/results.csv
        # per run: db_bench's own summary and result csv, not the raw logs
        for r in $R/rocksdb/outputs/*/; do
            [[ $r == *_load/ || ! -d $r ]] && continue
            put results/$n/rocksdb/outputs/$(basename $r) $r/report.tsv $r/*.r.csv
        done
    done
    du -sh "$D"

# the archive for Zenodo: the last commit, with the sources of rocksdb
archive:
    #!/usr/bin/env bash
    set -euo pipefail
    git=$(git rev-parse --absolute-git-dir)
    export GIT_INDEX_FILE=$git/archive-index
    export GIT_ALTERNATE_OBJECT_DIRECTORIES=$git/modules/rocksdb/objects
    git read-tree HEAD
    git update-index --force-remove rocksdb
    git read-tree --prefix=rocksdb/ HEAD:rocksdb
    git archive --prefix=spare-asplos27-artifact/ -o spare-asplos27-artifact.tar.gz $(git write-tree)
    rm "$GIT_INDEX_FILE"
