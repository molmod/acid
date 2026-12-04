# SPDX-FileCopyrightText: 2026 ACID Contributors <https://doi.org/10.5281/zenodo.15722902>
# SPDX-License-Identifier: CC-BY-SA-4.0 OR LGPL-3.0-or-later
"""Unit tests for the analytical ACF of the block averages from ``compute``."""

import mpmath as mp
import numpy as np
import pytest

from acidic.kernels import MPMATH_DPS, ExpTerm, PowTerm, SHOTerm, compute

TERMS = {
    # Exponentials much faster and much slower than one time step
    # are added as these occur in PowTerm.
    "exp-fast": ExpTerm(1.0, 0.01),
    "exp": ExpTerm(1.2, 5.0),
    "exp-slow": ExpTerm(1.0, 1e6),
    "sho-overdamped": SHOTerm(0.9, 0.35, 0.1),
    "sho-critical": SHOTerm(1.0, 0.03, 0.5),
    "sho-underdamped": SHOTerm(1.0, 0.03, 1.4),
    "pow": PowTerm(1.0, 1.5, 3.0),
}
TOL = 1e-15


@pytest.mark.parametrize("term", TERMS.values(), ids=TERMS.keys())
def test_compute_acf(term):
    lags = np.arange(11)
    _, acf, _ = compute([term], len(lags))
    with mp.workdps(MPMATH_DPS):
        # The integral is split at u = 0, where the integrand has a kink.
        acf_ref = [
            mp.quad(lambda u, lag=lag: (1 - abs(u)) * term.compute_acf(lag + u, ml=mp), [-1, 0, 1])
            for lag in lags
        ]

    assert acf == pytest.approx(acf_ref, rel=TOL, abs=1e-40)
