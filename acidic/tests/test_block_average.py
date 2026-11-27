# SPDX-FileCopyrightText: 2026 ACID Contributors <https://doi.org/10.5281/zenodo.15722902>
# SPDX-License-Identifier: CC-BY-SA-4.0 OR LGPL-3.0-or-later
"""Unit tests for the coefficients that are used to exactly sample block averages.

Each test computes a statistic of the sampled process in two independent ways:
from the coefficients of ``_block_average_coeffs``
and from the analytical ACF or MSD of the term.

The matrices Theta and B of the terms are built with ``SAMPLING_DPS`` decimal digits.
The coefficients from ``_block_average_coeffs`` are rounded to double precision for sampling,
so they are compared with the mpmath references
to within a few rounding errors of double precision.
"""

from functools import partial

import mpmath as mp
import numpy as np
import pytest

from acidic.kernels import (
    SAMPLING_DPS,
    ExpTerm,
    SHOTerm,
    _block_average_coeffs,
    _solve_lyapunov_mp,
)

TERMS = {
    # Exponentials much faster and much slower than one time step
    # are added as these occur in PowTerm.
    "exp-fast": ExpTerm(1.0, 0.01),
    "exp": ExpTerm(1.2, 5.0),
    "exp-slow": ExpTerm(1.0, 1e6),
    "sho-overdamped": SHOTerm(0.9, 0.35, 0.1),
    "sho-critical": SHOTerm(1.0, 0.03, 0.5),
    "sho-underdamped": SHOTerm(1.0, 0.03, 1.4),
}
TOL = 1e-15


@pytest.mark.parametrize("term", TERMS.values(), ids=TERMS.keys())
def test_lyapunov(term):
    with mp.workdps(SAMPLING_DPS):
        theta = term.sde_theta
        b = term.b
        stat_covar = _solve_lyapunov_mp(theta, b)
        residual = theta @ stat_covar + stat_covar @ theta.T + 2 * b
        assert mp.mnorm(residual, 1) <= mp.eps * mp.mnorm(b, 1)
        assert mp.mnorm(stat_covar - stat_covar.T, 1) <= mp.eps * mp.mnorm(stat_covar, 1)
        acf0 = term.compute_acf(0, ml=mp)
        assert abs(stat_covar[0, 0] - acf0) <= mp.eps * acf0


@pytest.mark.parametrize("term", TERMS.values(), ids=TERMS.keys())
def test_propagator(term):
    coeffs = _block_average_coeffs(term.sde_theta, term.b)
    lag1_covar = (coeffs.matexp @ coeffs.stat_covar)[0, 0]
    with mp.workdps(SAMPLING_DPS):
        acf1 = term.compute_acf(1, ml=mp)
    assert lag1_covar == pytest.approx(acf1, rel=TOL, abs=0)


@pytest.mark.parametrize("term", TERMS.values(), ids=TERMS.keys())
def test_step_covar(term):
    coeffs = _block_average_coeffs(term.sde_theta, term.b)
    with mp.workdps(SAMPLING_DPS):
        theta = term.sde_theta
        b = term.b

        def step_noise(r, i, j):
            return (mp.expm(theta * r) @ (2 * b) @ mp.expm(theta.T * r))[i, j]

        # The definition of M_1, independent of the Lyapunov solver.
        for i, j in np.ndindex(coeffs.step_covar.shape):
            step_covar_ref = mp.quad(partial(step_noise, i=i, j=j), [0, 1])
            assert coeffs.step_covar[i, j] == pytest.approx(step_covar_ref, rel=TOL, abs=0)


@pytest.mark.parametrize("term", TERMS.values(), ids=TERMS.keys())
def test_block_average_covariances(term):
    coeffs = _block_average_coeffs(term.sde_theta, term.b)
    # Covariances of the block integral Z_n with the state at the start (X_n)
    # and at the end (X_{n+1}) of the time step.
    covar_start = coeffs.g @ coeffs.stat_covar
    covar_end = coeffs.g @ coeffs.stat_covar @ coeffs.matexp.T + coeffs.k @ coeffs.step_covar
    with mp.workdps(SAMPLING_DPS):
        acf0 = term.compute_acf(0, ml=mp)
        acf1 = term.compute_acf(1, ml=mp)
        acf_int = mp.quad(lambda time: term.compute_acf(time, ml=mp), [0, 1])
    # The first component is the position and, for an SHO, the second the velocity.
    dim = len(coeffs.g)
    covar_start_ref = [acf_int, acf0 - acf1][:dim]
    covar_end_ref = [acf_int, acf1 - acf0][:dim]
    assert list(covar_start) == pytest.approx(covar_start_ref, rel=TOL, abs=0)
    assert list(covar_end) == pytest.approx(covar_end_ref, rel=TOL, abs=0)


@pytest.mark.parametrize("term", TERMS.values(), ids=TERMS.keys())
def test_block_average_variance(term):
    coeffs = _block_average_coeffs(term.sde_theta, term.b)
    block_var_from_coeffs = (
        coeffs.g @ coeffs.stat_covar @ coeffs.g
        + coeffs.k @ coeffs.step_covar @ coeffs.k
        + coeffs.block_noise_var
    )
    with mp.workdps(SAMPLING_DPS):
        block_var_from_msd = term.compute_msd(1, ml=mp)
    assert block_var_from_coeffs == pytest.approx(block_var_from_msd, rel=TOL, abs=0)
