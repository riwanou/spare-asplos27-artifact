"""Mean QPS per pressure level, one row per variant and phase: the runs of the
pressure plot, read as a table."""

import os

import pandas as pd

import plot_pressure as pp


def variant_stats(name: str, directory: str, variant: str) -> list[dict]:
    """Per phase, over all of it and over its steady state."""
    runs = pp.runs(directory, variant)
    rows = []
    for _, r in pp.phases(directory, variant).iterrows():
        full = runs[runs.phase == r.phase]
        steady = full[full.start_time >= r.steady]
        rows.append(
            {
                "arch": name,
                "variant": variant,
                "label": pp.VARIANTS[variant][0],
                "phase": r.phase,
                "limit": r.limit,
                "qps_mean_steady": steady.qps.mean(),
                "qps_std": steady.qps.std(),
                "qps_median": steady.qps.median(),
                "runs": len(steady),
                "qps_mean_full_phase": full.qps.mean(),
                "runs_full_phase": len(full),
            }
        )
    return rows


def make_stats_pressure():
    for name, directory, variants in pp.machines():
        rows = [variant_stats(name, directory, v) for v in variants]
        df = pd.DataFrame(sum(rows, []))
        output = os.path.join(directory, "stats", "pressure.csv")
        os.makedirs(os.path.dirname(output), exist_ok=True)
        df.to_csv(output, index=False)
        print(f"[OK] {len(df)} rows -> {output}")
