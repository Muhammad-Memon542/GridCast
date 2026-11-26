"""O3, the operator reference (ADR-009 option A; pre-registration §7, O3 row).

Our 09:00 D-1 forecast (the champion's median) against the operator's *first* pre-dispatch
vintage for D, issued about 20:00 EST on D-1: about 11 hours later and with the day-ahead
results known, so the comparison favours the operator (§8). Reported against both the DA
OZP and the RT OZP. Supported if our MAE is lower and the DM test (daily L1 losses,
H1: ours better) gives p < 0.05.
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


def compare(ours: pd.Series, operator: pd.Series, actual: pd.Series) -> dict[str, Any]:
    """MAE of our median vs the operator's projection, on delivery days with all 24 hours."""
    frame = pd.DataFrame({"ours": ours, "operator": operator, "actual": actual}).dropna()
    days, _ = ts_to_delivery(pd.Series(pd.DatetimeIndex(frame.index)))
    frame["day"] = days.to_numpy()
    full = frame.groupby("day")["actual"].transform("size") == 24
    frame = frame[full]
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
