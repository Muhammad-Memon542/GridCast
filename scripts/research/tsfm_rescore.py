"""Independent re-score of the cached test forecasts: parquet and numpy, no gridcast code.

uv run --locked python scripts/research/tsfm_rescore.py
"""

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2] / "data"


def main() -> None:
    da = pd.read_parquet(ROOT / "silver" / "da_ozp")
    da = da.assign(rank=(da["source"] != "ieso").astype(int)).sort_values("rank")
    price = da.drop_duplicates("ts_utc").set_index("ts_utc")["zonal_price"]
    for model in ("chronos2", "lgbm"):
        for folder in (ROOT / "gold" / "forecasts" / "test").glob(f"{model}_*"):
            f = pd.concat(pd.read_parquet(x) for x in sorted(folder.glob("day=*.parquet")))
            wide = f.pivot(index="target_ts_utc", columns="quantile", values="value")
            y = price.reindex(wide.index).to_numpy()
            q, tau = wide.to_numpy(), wide.columns.to_numpy()
            seen = ~np.isnan(y)
            gap = y[seen][:, None] - q[seen]
            crps = np.where(gap >= 0, tau * gap, (tau - 1) * gap).mean()
            mae = np.abs(y[seen] - wide[0.5].to_numpy()[seen]).mean()
            print(f"{model}: {seen.sum()} hours, CRPS {crps:.4f}, MAE {mae:.3f}")


if __name__ == "__main__":
    main()
