import requests
import os
import h5py
import numpy as np
import csv
import time
from config import get_time, sh
from . import mod_faiss
from . import mod_annoy
from . import mod_usearch

# per variant warmup, shared measured window
WARMUP_TIME = 30
MEASURE_TIME = 60

CONFIG = {
    "glove-100-angular.hdf5": {
        "faiss": {"nlist": 100, "nprobe": 39},
        "annoy": {"trees": 100, "search_k": 250_000},
        "usearch": {"e_search": 5000},
    },
    "gist-960-euclidean.hdf5": {
        "faiss": {"nlist": 100, "nprobe": 18},
        "annoy": {"trees": 100, "search_k": 500_000},
        "usearch": {"e_search": 2500},
    },
}

DATASETS = list(CONFIG.keys())


def sync_drop_caches():
    sh("sync; echo 3 > /proc/sys/vm/drop_caches")


def download_data(dataset: str, path: str):
    if os.path.exists(path):
        return

    url = f"http://ann-benchmarks.com/{dataset}"
    print(f"Downloading {dataset} from {url} ...")

    response = requests.get(url)
    response.raise_for_status()
    with open(path, "wb") as f:
        f.write(response.content)

    print(f"Downloaded {dataset} to {path}")


# runner -> its module class and index file extension
RUNNERS = {
    "faiss": (mod_faiss.Faiss, "ivf"),
    "annoy": (mod_annoy.Annoy, "ann"),
    "usearch": (mod_usearch.Usearch, "usearch"),
}


def create_runner(name: str, index_dir: str, dataset: str, dataset_config):
    runner, ext = RUNNERS[name]
    index_path = os.path.join(index_dir, f"{dataset}.{ext}")
    return runner(), index_path, dataset_config.get(name, {})


def runner_create_index(
    name: str,
    index_dir: str,
    dataset: str,
    dataset_config,
    train: h5py.Dataset,
):
    runner, index_path, config = create_runner(
        name, index_dir, dataset, dataset_config
    )
    if os.path.exists(index_path):
        return
    runner.create_index(train[:], index_path, config)


def replace_rows(path: str, header: list, rows: list, same, sort_key):
    """Write `rows` over the ones they replace, the others are kept."""
    kept = []
    if os.path.isfile(path):
        with open(path, newline="") as f:
            kept = [r for r in list(csv.reader(f))[1:] if not same(r)]
    rows = kept + [[str(value) for value in row] for row in rows]
    with open(path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(sorted(rows, key=sort_key))


HEADER = (
    "runner_name,nb_runs,tag,mean_recall,mean_time,std_time,mean_qps,std_qps,"
    "start_time,end_time"
).split(",")
HEADER_DETAILS = (
    "runner_name,tag,run_id,recall,total_time,qps,start_time,end_time,warmup"
).split(",")


def runner_bench(
    runner_name: str,
    index_dir: str,
    result_dir: str,
    dataset: str,
    dataset_config,
    train: h5py.Dataset,
    test: h5py.Dataset,
    neighbors: h5py.Dataset,
    tag: str,
    threads: int,
    running_time: int,
    warmup_time: int,
    measure_time: int,
):
    runner, index_path, config = create_runner(
        runner_name, index_dir, dataset, dataset_config
    )
    runner.load_index(train, index_path, threads, config)

    k = neighbors.shape[1]
    total = neighbors.shape[0] * k
    n = test.shape[0]

    # recall, total_time, qps, start_time, end_time, warmup
    runs = []

    begin = time.time()
    start_time = get_time()
    measure_begin = None

    while True:
        # warmup on the clock it started on
        warmup = time.time() - begin < warmup_time
        if not warmup and measure_begin is None:
            measure_begin = time.time()
        run_start_time = get_time()
        pred_vecs, total_time = runner.query_batch(test, k)
        run_end_time = get_time()
        hits = sum(
            len(set(keys) & set(neighbors[i][:k].tolist()))
            for i, keys in enumerate(pred_vecs)
        )
        qps = n / total_time
        runs.append(
            (hits / total, total_time, qps, run_start_time, run_end_time, warmup)
        )

        elapsed_time = time.time() - begin
        measured = 0 if measure_begin is None else time.time() - measure_begin
        print(
            f"Run {len(runs)} [{tag}]{' warmup' if warmup else ''} run "
            f"{total_time:.2f}s QPS {qps:.2f} elapsed {elapsed_time:.2f}s "
            f"measured {measured:.2f}s"
        )

        # the pressure bench owns its duration
        if running_time:
            if elapsed_time >= running_time:
                break
        elif measured >= measure_time:
            break

    end_time = get_time()

    # steady state only
    kept = [run for run in runs if not run[5]]
    if not kept:
        print(f"[WARN] [{tag}] every run fell in the warmup, summarising all")
        kept = runs
    recalls, times, qpss = (np.array(column) for column in list(zip(*kept))[:3])
    summary = (recalls.mean(), times.mean(), times.std(), qpss.mean(), qpss.std())

    base = os.path.join(result_dir, dataset)
    replace_rows(
        f"{base}.csv",
        HEADER,
        [(runner_name, len(kept), tag, *summary, start_time, end_time)],
        same=lambda r: (r[0], r[2]) == (runner_name, tag),
        sort_key=lambda r: (r[0], int(r[1]), r[2]),
    )
    replace_rows(
        f"{base}-details.csv",
        HEADER_DETAILS,
        [(runner_name, tag, i, *run) for i, run in enumerate(runs, 1)],
        same=lambda r: (r[0], r[1]) == (runner_name, tag),
        sort_key=lambda r: (r[0], r[1], int(r[2])),
    )

    print(
        f"[{tag}] {len(kept)}/{len(runs)} runs kept  Recall@{k}: {summary[0]:.4f}  "
        f"Time: {summary[1]:.4f} ± {summary[2]:.4f}s  "
        f"QPS: {summary[3]:.2f} ± {summary[4]:.2f}"
    )


def run(
    data_dir: str,
    index_dir: str,
    result_dir: str,
    datasets,
    runners: list[str],
    bench: bool,
    tag: str,
    threads: int,
    running_time: int,
    warmup_time: int,
    measure_time: int,
):
    os.makedirs(data_dir, exist_ok=True)
    os.makedirs(index_dir, exist_ok=True)
    os.makedirs(result_dir, exist_ok=True)

    for dataset in datasets:
        print(f"-- Dataset {dataset} --")
        path = os.path.join(data_dir, dataset)
        download_data(dataset, path)

        with h5py.File(path, "r") as f:
            train = f["train"]
            test = f["test"]
            neighbors = f["neighbors"]
            dataset_base, _ = os.path.splitext(dataset)
            dataset_config = CONFIG.get(dataset, {})
            # train stays lazy: the bench only reads its shape, and
            # materialising it costs 3.8G of anon that nothing ever touches
            # again. runner_create_index pulls it in when it has to build.
            test = test[:]
            neighbors = neighbors[:]

            for name in runners:
                runner_create_index(
                    name, index_dir, dataset_base, dataset_config, train
                )

            if bench:
                sync_drop_caches()

                for name in runners:
                    print(f"== Benching {name.capitalize()} ==")
                    runner_bench(
                        name,
                        index_dir,
                        result_dir,
                        dataset_base,
                        dataset_config,
                        train,
                        test,
                        neighbors,
                        tag,
                        threads,
                        running_time,
                        warmup_time,
                        measure_time,
                    )
