"""Price scenarios from quantile forecasts: a Gaussian copula on PIT residuals (M5-T2).

Each day's marginals are its forecast quantiles; the dependence between the 24 hours comes
from how the same model's recent forecasts missed. Choices fixed in PREREGISTRATION.md §12
(2027-01-01) before any revenue was computed.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray
from scipy.stats import norm

Array = NDArray[np.float64]
HOURS = 24
WINDOW_DAYS, MIN_DAYS, SHRINK, DECAY = 56, 28, 0.2, 6.0


def quantile_mean(quantiles: Array, levels: Array) -> Array:
    """Mean of the piecewise-linear quantile function, extreme quantiles held flat.

    ``quantiles`` is (..., levels); tails are never extrapolated.
    """
    inner = np.trapezoid(quantiles, levels, axis=-1)
    tails = levels[0] * quantiles[..., 0] + (1.0 - levels[-1]) * quantiles[..., -1]
    return np.asarray(inner + tails, dtype="float64")


def pit(actual: Array, quantiles: Array, levels: Array) -> Array:
    """Probability integral transform of each hour, kept inside the outer quantile levels."""
    out = np.empty(actual.shape)
    for i, (y, q) in enumerate(zip(actual, quantiles, strict=True)):
        out[i] = np.interp(y, q, levels)
    return out


def target_correlation() -> Array:
    lag = np.abs(np.subtract.outer(np.arange(HOURS), np.arange(HOURS)))
    return np.asarray(np.exp(-lag / DECAY), dtype="float64")


def correlation(past_pits: Array) -> Array:
    """24 x 24 correlation of normal scores over the last ``WINDOW_DAYS`` days, shrunk."""
    prior = target_correlation()
    past = past_pits[-WINDOW_DAYS:]
    if past.shape[0] < MIN_DAYS:
        return prior
    sample = np.corrcoef(norm.ppf(past), rowvar=False)
    if not np.isfinite(sample).all():
        return prior
    return np.asarray((1 - SHRINK) * sample + SHRINK * prior, dtype="float64")


def scenarios(
    quantiles: Array, levels: Array, corr: Array, n: int, rng: np.random.Generator
) -> Array:
    """``n`` joint price paths (n x 24) whose marginals are the forecast quantiles."""
    values, vectors = np.linalg.eigh(corr)
    root = vectors * np.sqrt(np.clip(values, 0.0, None))
    # antithetic pairs: exact symmetry in normal space steadies the marginals
    z = rng.standard_normal((n // 2, HOURS))
    u = norm.cdf(np.vstack([z, -z]) @ root.T)
    return np.column_stack([np.interp(u[:, h], levels, quantiles[h]) for h in range(HOURS)])
