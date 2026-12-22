# SPDX-FileCopyrightText: 2026 ACID Contributors <https://doi.org/10.5281/zenodo.15722902>
# SPDX-License-Identifier: CC-BY-SA-4.0 OR LGPL-3.0-or-later
"""Unit tests for the PSD computations of the Exp, SHO, and Power-law kernels.

All tests check whether the PSD can be obtained using the Fourier transform of the ACF.
Both the analytical PSD and the reference Fourier transform are evaluated with mpmath,
and must agree to within a tolerance far below the rounding error of double precision.
The test therefore also detects any leakage of double-precision arithmetic
into the analytical PSD evaluation.
"""

from functools import partial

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


def compute_quadosc_psd(freqs, acf):
    """Performs oscillatory quadrature using mpmath to compute the PSD from the ACF"""
    return [
        mp.quadosc(
            lambda t, freq=freq: 2 * acf(t) * mp.cos(2 * mp.pi * freq * t),
            interval=[0, mp.inf],
            omega=freq * 2 * mp.pi,
        )
        for freq in freqs
    ]


@pytest.mark.parametrize("term", TERMS.values(), ids=TERMS.keys())
def test_psd(term):
    freqs = np.linspace(0.1, 10.0, 20)
    with mp.workdps(DPS):
        psd_num = compute_quadosc_psd(freqs, partial(term.compute_acf, ml=mp))
        psd_analytic = term.compute_psd(freqs, ml=mp)
        assert psd_analytic == pytest.approx(psd_num, rel=TOL, abs=0)
