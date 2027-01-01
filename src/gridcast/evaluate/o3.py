"""O3, the operator reference (ADR-009 option A; pre-registration §7, O3 row).

Our 09:00 D-1 forecast (the champion's median) against the operator's *first* pre-dispatch
vintage for D, issued about 20:00 EST on D-1. Reported against both the DA OZP and the RT
OZP. Supported if our MAE is lower and the DM test (daily L1 losses, H1: ours better) gives
p < 0.05.

How to read it (ADR-014): this is a reference, not a like-for-like contest. Pre-dispatch
prices are advisory outputs of the engine that prepares real-time operations, not a
day-ahead price forecast, and the day-ahead price they are scored on in the DA row was
already public about seven hours earlier. ``published_da`` is the fair yardstick for the RT
row: it simply reuses that published day-ahead price.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from gridcast.evaluate.significance import dm_test
from gridcast.timeutil.ieso import ts_to_delivery


def first_vintage(predisp: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    """Per target hour, the price in the first vintage that covers its whole delivery day.

    Returns (price by ``target_ts_utc``, that vintage's ``issued_at_utc`` by delivery day).
    Where both sources carry a vintage (V-17: identical), IESO's own file wins.
    """
    p = predisp.assign(_rank=(predisp["source"] != "ieso").astype(int))
    p = p.sort_values(["target_ts_utc", "issued_at_utc", "_rank"])
    p = p.drop_duplicates(["target_ts_utc", "issued_at_utc"])
    cover = p.groupby(["delivery_date", "issued_at_utc"])["target_ts_utc"].nunique()
    complete = cover[cover == 24].reset_index()
    first = complete.sort_values("issued_at_utc").drop_duplicates("delivery_date")
    chosen = p.merge(
        first[["delivery_date", "issued_at_utc"]], on=["delivery_date", "issued_at_utc"]
    )
    price = chosen.set_index("target_ts_utc")["zonal_price"].sort_index()
    issued = first.set_index("delivery_date")["issued_at_utc"].sort_index()
    return price, issued


def _full_days(columns: dict[str, pd.Series]) -> pd.DataFrame:
    """Hours where every series has a value, on delivery days with all 24 of them."""
    frame = pd.DataFrame(columns).dropna()
    days, _ = ts_to_delivery(pd.Series(pd.DatetimeIndex(frame.index)))
    frame["day"] = days.to_numpy()
    return frame[frame.groupby("day")["actual"].transform("size") == 24]


def published_da(
    ours: pd.Series, operator: pd.Series, da: pd.Series, rt: pd.Series
) -> dict[str, Any]:
    """Post hoc (ADR-014): the day-ahead price, public since ~13:30, as a real-time forecast.

    Scored on the same hours as the RT row of O3; p-values are one-sided DM tests that the
    published price is the more accurate one.
    """
    frame = _full_days({"ours": ours, "operator": operator, "da": da, "actual": rt})
    if frame.empty:
        return {"days": 0}
    err = {k: (frame[k] - frame["actual"]).abs() for k in ("ours", "operator", "da")}
    loss = {k: e.groupby(frame["day"]).sum().to_numpy() for k, e in err.items()}
    return {
        "days": int(frame["day"].nunique()),
        "mae_published_da": float(err["da"].mean()),
        "mae_ours": float(err["ours"].mean()),
        "mae_operator": float(err["operator"].mean()),
        "median_ae_ours": float(err["ours"].median()),
        "median_ae_operator": float(err["operator"].median()),
        "p_better_than_ours": dm_test(loss["ours"], loss["da"], "b_better").p_value,
        "p_better_than_operator": dm_test(loss["operator"], loss["da"], "b_better").p_value,
    }


def compare(ours: pd.Series, operator: pd.Series, actual: pd.Series) -> dict[str, Any]:
    """MAE of our median vs the operator's projection, on delivery days with all 24 hours."""
    frame = _full_days({"ours": ours, "operator": operator, "actual": actual})
    if frame.empty:
        return {"days": 0}
    err_ours = (frame["ours"] - frame["actual"]).abs()
    err_op = (frame["operator"] - frame["actual"]).abs()
    loss_ours = err_ours.groupby(frame["day"]).sum()
    loss_op = err_op.groupby(frame["day"]).sum()
    test = dm_test(loss_op.to_numpy(), loss_ours.to_numpy(), alternative="b_better")
    mae_ours, mae_op = float(err_ours.mean()), float(err_op.mean())
    return {
        "days": int(loss_ours.size),
        "mae_ours": mae_ours,
        "mae_operator": mae_op,
        "dm_statistic": test.statistic,
        "p_value": test.p_value,
        "supported": bool(mae_ours < mae_op and test.p_value < 0.05),
    }
