# SPDX-FileCopyrightText: 2026 ACID Contributors <https://doi.org/10.5281/zenodo.15722902>
# SPDX-License-Identifier: CC-BY-SA-4.0 OR LGPL-3.0-or-later
"""Unit tests for the MSD computations of the Exp, SHO, and Power-law kernels.

All tests check whether the MSD matches its definition as an integral of the ACF,

:math:`2 \\int_0^t (t - u) c(u) \\mathrm{d}u`.

Both the analytical MSD and the reference integral are evaluated with mpmath,
and must agree to within a tolerance far below the rounding error of double precision.
The test therefore also detects any leakage of double-precision arithmetic
into the analytical MSD evaluation.
"""

import mpmath as mp
import numpy as np
import pytest

from acidic.kernels import ExpTerm, PowTerm, SHOTerm

TERMS = {
    "exp": ExpTerm(1.2, 5.0),
    "sho-overdamped": SHOTerm(0.9, 0.35, 0.1),
    "sho-critical": SHOTerm(1.0, 0.03, 0.5),
    "sho-underdamped": SHOTerm(1.0, 0.03, 1.4),
    "pow": PowTerm(1.0, 1.5, 3.0),
}
DPS = 30
TOL = 1e-25


@pytest.mark.parametrize("term", TERMS.values(), ids=TERMS.keys())
def test_msd(term):
    times = np.linspace(0.1, 10.0, 20)
    with mp.workdps(DPS):
        msd_analytic = term.compute_msd(times, ml=mp)
        msd_nums = []
        for time in times:
            lag = mp.mpf(time)
            msd_num = 2 * mp.quad(
                lambda u, lag=lag: (lag - u) * term.compute_acf(u, ml=mp), [0, lag]
            )
            msd_nums.append(msd_num)
        assert msd_analytic == pytest.approx(msd_nums, rel=TOL, abs=0)
