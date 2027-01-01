"""Battery optimiser on days that can be checked by hand (M5-T1)."""

from __future__ import annotations

import numpy as np
import pytest

from gridcast.battery.dispatch import Battery, optimise, optimise_cvar, rule_of_thumb

LOSSLESS = Battery(power=100, energy=400, soc_min=0, soc_max=400, eta=1.0, kappa=0.0)
B = Battery.default()


def test_defaults_match_the_registration() -> None:
    assert (B.power, B.energy, B.soc_min, B.soc_max, B.kappa) == (100, 400, 40, 360, 10)
    assert B.eta**2 == pytest.approx(0.88)


def test_one_cheap_and_one_dear_hour() -> None:
    price = np.array([10.0, 50.0])
    s = optimise(price, LOSSLESS, soc0=0.0)
    assert s.charge.tolist() == pytest.approx([100, 0])
    assert s.discharge.tolist() == pytest.approx([0, 100])
    assert s.revenue(price, LOSSLESS) == pytest.approx(4000)  # 100 MWh x ($50 - $10)


def test_trades_only_when_the_spread_pays_for_losses_and_wear() -> None:
    # Buy 1 MWh at 30 + 10 wear, sell 0.88 MWh at (p - 10): break-even p = 40 / 0.88 + 10
    breakeven = 40 / 0.88 + 10
    end = (200.0, 200.0)
    flat = optimise(np.array([30.0, breakeven - 0.5]), B, 200.0, end)
    assert flat.charge.sum() == pytest.approx(0, abs=1e-6)
    price = np.array([30.0, breakeven + 0.5])
    s = optimise(price, B, 200.0, end)
    assert s.charge[0] == pytest.approx(100)
    assert s.discharge[1] == pytest.approx(88)
    assert s.soc(B, 200.0)[-1] == pytest.approx(200)
    assert s.revenue(price, B) == pytest.approx(88 * 0.5)


def test_limits_hold_and_negative_prices_do_not_burn_energy() -> None:
    price = np.array([-50.0, -50, -50, -50, -50, -50, 60, 80, 80, 60])
    s = optimise(price, B, 200.0, (200.0, 200.0))
    assert np.minimum(s.charge, s.discharge).max() == pytest.approx(0, abs=1e-5)
    soc = s.soc(B, 200.0)
    assert soc.min() >= B.soc_min - 1e-6
    assert soc.max() <= B.soc_max + 1e-6
    assert max(s.charge.max(), s.discharge.max()) <= B.power + 1e-6


def test_rule_of_thumb_follows_the_clock_and_the_state_of_charge() -> None:
    price = np.array([1.0, 2, 3, 4, 20, 20, 20, 20, 90, 91, 92, 93])
    s = rule_of_thumb(price, B, soc0=40.0)
    assert s.charge[:3].tolist() == [100, 100, 100]
    assert s.charge[3] == pytest.approx(320 / B.eta - 300)  # full at 360 MWh
    assert s.soc(B, 40.0)[3] == pytest.approx(360)
    assert s.soc(B, 40.0)[-1] == pytest.approx(40)
    assert s.discharge.sum() == pytest.approx(320 * B.eta)


def test_cvar_gives_up_mean_for_a_safer_tail() -> None:
    # Hour 2 pays a little for sure; hour 3 pays more on average but sometimes crashes.
    rng = np.random.default_rng(0)
    crash = rng.random(400) < 0.1
    scen = np.column_stack([np.full(400, 20.0), np.full(400, 80.0), np.where(crash, -60.0, 110.0)])
    end = (200.0, 200.0)

    def tail(s: object) -> float:
        rev = np.sort([s.revenue(p, B) for p in scen])  # type: ignore[attr-defined]
        return float(rev[:20].mean())

    neutral = optimise(scen.mean(axis=0), B, 200.0, end)
    same = optimise_cvar(scen, B, 200.0, end, lam=0.0)
    averse = optimise_cvar(scen, B, 200.0, end, lam=1.0)
    mean = scen.mean(axis=0)
    assert same.revenue(mean, B) == pytest.approx(neutral.revenue(mean, B))
    assert neutral.discharge[2] > 1
    assert averse.discharge[1] > averse.discharge[2]
    assert tail(averse) > tail(neutral)
    assert averse.revenue(mean, B) <= neutral.revenue(mean, B) + 1e-6
