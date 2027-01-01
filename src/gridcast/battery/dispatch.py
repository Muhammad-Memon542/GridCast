"""Battery schedule optimisation (plan §11, M5-T1), solved with HiGHS through SciPy.

Hourly charge c and discharge d (MW), state of charge s (MWh):

    maximise  sum p (d - c) - kappa sum (c + d)
    s_{t+1} = s_t + eta c_t - d_t / eta,   s_min <= s <= s_max,   0 <= c, d <= P

with no simultaneous charge and discharge. The linear relaxation is solved first; the
binary version only runs in the rare case (negative prices) where the relaxation does both.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
from numpy.typing import NDArray
from scipy import sparse
from scipy.optimize import Bounds, LinearConstraint, milp

from gridcast.config import load_project_config

Array = NDArray[np.float64]
TOL = 1e-6


@dataclass(frozen=True)
class Battery:
    power: float
    energy: float
    soc_min: float
    soc_max: float
    eta: float  # one-way efficiency; round trip is eta**2
    kappa: float  # $/MWh of throughput

    @classmethod
    def default(cls) -> Battery:
        b = load_project_config().battery
        return cls(
            power=b.power_mw,
            energy=b.energy_mwh,
            soc_min=b.soc_min_frac * b.energy_mwh,
            soc_max=b.soc_max_frac * b.energy_mwh,
            eta=float(np.sqrt(b.round_trip_efficiency)),
            kappa=b.degradation_cost_per_mwh,
        )

    def resized(self, power: float) -> Battery:
        """Same duration and state-of-charge limits at another power rating."""
        k = power / self.power
        return replace(
            self,
            power=power,
            energy=self.energy * k,
            soc_min=self.soc_min * k,
            soc_max=self.soc_max * k,
        )


@dataclass(frozen=True)
class Schedule:
    charge: Array
    discharge: Array

    def soc(self, battery: Battery, start: float) -> Array:
        """State of charge at the end of every hour."""
        flow = battery.eta * self.charge - self.discharge / battery.eta
        return np.asarray(start + np.cumsum(flow), dtype="float64")

    def revenue(self, price: Array, battery: Battery) -> float:
        """Net of degradation."""
        net = price @ (self.discharge - self.charge)
        return float(net - battery.kappa * (self.charge.sum() + self.discharge.sum()))


def _solve(
    battery: Battery,
    hours: int,
    cost: Array,
    soc0: float,
    end: tuple[float, float],
    extra: tuple[sparse.csr_matrix, Array] | None = None,
    extra_bounds: tuple[Array, Array] | None = None,
) -> Schedule:
    """Variables: c, d, s, then any ``extra`` columns (CVaR), then binaries if needed."""
    n_extra = cost.size - 3 * hours
    eye = sparse.identity(hours, format="csr")
    lag = sparse.diags([np.ones(hours - 1)], [-1], shape=(hours, hours), format="csr")
    balance = sparse.hstack([-battery.eta * eye, eye / battery.eta, eye - lag])
    balance = sparse.hstack([balance, sparse.csr_matrix((hours, n_extra))]).tocsr()
    start = np.zeros(hours)
    start[0] = soc0
    constraints = [LinearConstraint(balance, start, start)]
    if extra is not None:
        constraints.append(LinearConstraint(extra[0], -np.inf, extra[1]))
    soc_lo, soc_hi = np.full(hours, battery.soc_min), np.full(hours, battery.soc_max)
    soc_lo[-1], soc_hi[-1] = max(end[0], battery.soc_min), min(end[1], battery.soc_max)
    lo = np.concatenate([np.zeros(2 * hours), soc_lo])
    hi = np.concatenate([np.full(2 * hours, battery.power), soc_hi])
    if extra_bounds is not None:
        lo, hi = np.concatenate([lo, extra_bounds[0]]), np.concatenate([hi, extra_bounds[1]])
    res = milp(cost, constraints=constraints, bounds=Bounds(lo, hi))
    if res.x is not None and np.minimum(res.x[:hours], res.x[hours : 2 * hours]).max() > TOL:
        # charge <= P u, discharge <= P (1 - u)
        pad = sparse.csr_matrix((hours, hours + n_extra))
        zero = sparse.csr_matrix((hours, hours))
        only_c = sparse.hstack([eye, zero, pad, -battery.power * eye])
        only_d = sparse.hstack([zero, eye, pad, battery.power * eye])
        wide = [
            LinearConstraint(
                sparse.hstack([c.A, sparse.csr_matrix((c.A.shape[0], hours))]), c.lb, c.ub
            )
            for c in constraints
        ]
        wide.append(LinearConstraint(only_c, -np.inf, np.zeros(hours)))
        wide.append(LinearConstraint(only_d, -np.inf, np.full(hours, battery.power)))
        res = milp(
            np.concatenate([cost, np.zeros(hours)]),
            constraints=wide,
            bounds=Bounds(np.append(lo, np.zeros(hours)), np.append(hi, np.ones(hours))),
            integrality=np.append(np.zeros(cost.size), np.ones(hours)),
        )
    if res.x is None:
        raise RuntimeError(f"battery schedule not solved: {res.message}")
    x = np.maximum(res.x[: 2 * hours], 0.0)
    return Schedule(charge=x[:hours], discharge=x[hours:])


def optimise(
    price: Array, battery: Battery, soc0: float, end: tuple[float, float] | None = None
) -> Schedule:
    """Best schedule for one known (or expected) price path. ``end`` bounds the final SoC."""
    hours = price.size
    cost = np.concatenate([price + battery.kappa, battery.kappa - price, np.zeros(hours)])
    return _solve(battery, hours, cost, soc0, end or (battery.soc_min, battery.soc_max))


def optimise_cvar(
    scenarios: Array,
    battery: Battery,
    soc0: float,
    end: tuple[float, float],
    lam: float,
    alpha: float = 0.95,
) -> Schedule:
    """Maximise mean revenue minus ``lam`` x CVaR_alpha of the loss over price scenarios.

    Rockafellar-Uryasev: CVaR = min_z z + sum max(loss - z, 0) / ((1 - alpha) S).
    """
    n, hours = scenarios.shape
    mean = scenarios.mean(axis=0)
    wear = battery.kappa
    cost = np.concatenate(
        [
            mean + wear,
            wear - mean,
            np.zeros(hours),
            [lam],
            np.full(n, lam / ((1.0 - alpha) * n)),
        ]
    )
    # loss_s - z - xi_s <= 0, with loss_s = p_s (c - d) + kappa (c + d)
    rows = sparse.hstack(
        [
            sparse.csr_matrix(scenarios + wear),
            sparse.csr_matrix(wear - scenarios),
            sparse.csr_matrix((n, hours)),
            -np.ones((n, 1)),
            -sparse.identity(n),
        ]
    ).tocsr()
    free = (np.append(-np.inf, np.zeros(n)), np.full(n + 1, np.inf))
    return _solve(battery, hours, cost, soc0, end, (rows, np.zeros(n)), free)


def rule_of_thumb(forecast: Array, battery: Battery, soc0: float, hours: int = 4) -> Schedule:
    """Charge in the cheapest and discharge in the dearest forecast hours, SoC permitting."""
    order = np.argsort(forecast, kind="stable")
    cheap, dear = set(order[:hours].tolist()), set(order[-hours:].tolist())
    charge, discharge, soc = np.zeros(forecast.size), np.zeros(forecast.size), soc0
    for t in range(forecast.size):
        if t in cheap:
            charge[t] = min(battery.power, (battery.soc_max - soc) / battery.eta)
            soc += battery.eta * charge[t]
        elif t in dear:
            discharge[t] = min(battery.power, (soc - battery.soc_min) * battery.eta)
            soc -= discharge[t] / battery.eta
    return Schedule(charge=np.maximum(charge, 0.0), discharge=np.maximum(discharge, 0.0))
