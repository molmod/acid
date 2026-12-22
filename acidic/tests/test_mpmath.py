# SPDX-FileCopyrightText: 2026 ACID Contributors <https://doi.org/10.5281/zenodo.15722902>
# SPDX-License-Identifier: CC-BY-SA-4.0 OR LGPL-3.0-or-later
"""Unit tests for the two math libraries that could be used for the analytical ACF, PSD and MSD.

The ``compute_*`` methods are evaluated with ``ml=numpy`` and with ``ml=mpmath``.
Arrays must give the same results as separate scalar evaluations,
arguments may be passed by position or by name,
and the NumPy results must agree with the mpmath results rounded to double precision.
"""

import mpmath as mp
import numpy as np
import pytest

from acidic.kernels import ExpTerm, PowTerm, SHOTerm, WhiteTerm

TERMS = {
    "exp": ExpTerm(1.2, 5.0),
    "sho-overdamped": SHOTerm(0.9, 0.35, 0.1),
    "sho-critical": SHOTerm(1.0, 0.03, 0.5),
    "sho-underdamped": SHOTerm(1.0, 0.03, 1.4),
    "pow": PowTerm(1.0, 1.5, 3.0),
    "white": WhiteTerm(0.1),
}
METHODS = ["compute_acf", "compute_psd", "compute_msd"]
DPS = 30
# A 2D array checks that shapes other than 1D are supported.
VALUES = np.array([[0.0, 1.0], [3.0, 100.0]])


@pytest.mark.parametrize("term", TERMS.values(), ids=TERMS.keys())
@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("ml", [np, mp], ids=["numpy", "mpmath"])
def test_array_equals_scalars(term, method, ml):
    compute = getattr(term, method)
    # In the following, the array is passed by name ("freqs" or "times")
    # and the scalars by position, so both ways of calling are covered.
    # Similarly, the ml parameter is covered both with its default value
    # and with explicit assignment.
    name = "freqs" if method == "compute_psd" else "times"
    if isinstance(term, WhiteTerm) and method == "compute_acf":
        # The ACF of white noise is a Dirac delta, which cannot be evaluated.
        with pytest.raises(NotImplementedError):
            compute(**{name: VALUES}, ml=ml)
        return
    with mp.workdps(DPS):
        result = compute(**{name: VALUES}) if ml is np else compute(**{name: VALUES}, ml=ml)
        assert result.shape == VALUES.shape
        for index in np.ndindex(VALUES.shape):
            scalar = compute(float(VALUES[index]), ml)
            # A scalar input must give a scalar, not an array with zero dimensions.
            assert np.ndim(scalar) == 0
            # The array result must be exactly equal to the separate scalar evaluations.
            assert result[index] == scalar
            if ml is mp:
                # With mpmath, the result must be an mpmath number,
                # i.e. it was not computed in double precision.
                assert isinstance(scalar, mp.mpf)
                # Both float and mpmath inputs must give the same result
                # as the decorator should convert every input to an mpmath number.
                assert compute(mp.mpf(VALUES[index]), ml) == scalar


@pytest.mark.parametrize("term", TERMS.values(), ids=TERMS.keys())
@pytest.mark.parametrize("method", METHODS)
def test_numpy_matches_mpmath(term, method):
    # The 1D variant of the values is used here, so that 1D arrays are checked as well.
    values = VALUES.ravel()
    compute = getattr(term, method)
    if isinstance(term, WhiteTerm) and method == "compute_acf":
        # The ACF of white noise is a Dirac delta, which cannot be evaluated.
        with pytest.raises(NotImplementedError):
            compute(values)
        return
    result = compute(values)
    assert result.dtype == np.float64
    assert result.shape == values.shape
    # The mpmath results, rounded to double precision, serve as the reference.
    with mp.workdps(DPS):
        ref = compute(values, ml=mp).astype(float)
    # The tolerance allows for the rounding errors of the NumPy path.
    assert result == pytest.approx(ref, rel=1e-13, abs=0)
