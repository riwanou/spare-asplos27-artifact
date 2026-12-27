import ann.lib
import config
import argparse

TAG = "default"
DATA_DIR = config.ANN_DATA_DIR
INDEX_DIR = config.ANN_INDEX_DIR
RESULT_DIR = config.RESULT_DIR_ANN

parser = argparse.ArgumentParser()
parser.add_argument(
    "--running-time",
    type=int,
    default=0,
    help="Hard wall clock, overrides the warmup + measure budget",
)
parser.add_argument(
    "--warmup-time",
    type=int,
    default=ann.lib.WARMUP_TIME,
    help="Leading seconds kept out of the summary",
)
parser.add_argument(
    "--measure-time",
    type=int,
    default=ann.lib.MEASURE_TIME,
    help="Seconds to measure once the warmup is over",
)
parser.add_argument("--tag", default=TAG, help="CSV filename tag")
parser.add_argument(
    "--result-dir", default=RESULT_DIR, help="Where the CSVs are written"
)
parser.add_argument(
    "--datasets",
    nargs="*",
    default=ann.lib.DATASETS,
    help="List of datasets to use (default: all datasets)",
)
parser.add_argument("--bench", action="store_true", help="Bench the ann search")
parser.add_argument(
    "--faiss", action="store_true", help="Evaluate faiss benchmark"
)
parser.add_argument(
    "--annoy", action="store_true", help="Evaluate annoy benchmark"
)
parser.add_argument(
    "--usearch", action="store_true", help="Evaluate usearch benchmark"
)
args = parser.parse_args()

ann.lib.run(
    DATA_DIR,
    INDEX_DIR,
    args.result_dir,
    args.datasets,
    [r for r in ann.lib.RUNNERS if getattr(args, r)],
    args.bench,
    args.tag,
    config.NUM_THREADS,
    args.running_time,
    args.warmup_time,
    args.measure_time,
)
