# SPDX-FileCopyrightText: 2026 ACID Contributors <https://doi.org/10.5281/zenodo.15722902>
# SPDX-License-Identifier: CC-BY-SA-4.0 OR LGPL-3.0-or-later
"""Covariance kernels as sums of independent base-model terms.

Each base model is a stationary stochastic process in continuous time
with an analytical ACF, PSD and MSD.
"""

import functools
import inspect
from collections.abc import Callable
from types import ModuleType

import attrs
import mpmath as mp
import numpy as np
import scipy as sp
from numpy.typing import NDArray

from .utils import make_grid_pow_rational_chebyshev

__all__ = (
    "BaseTerm",
    "ExpTerm",
    "KernelSummary",
    "PowTerm",
    "SHOTerm",
    "WhiteTerm",
    "compute",
    "compute_model",
    "sample",
    "strict_fp",
    "summarize",
)


ACINT_REF = 1.0
MPMATH_DPS = 50


def strict_fp[**P, R](func: Callable[P, R]) -> Callable[P, R]:
    """Decorator for functions that should raise instead of warn on floating point issues.

    The default of NumPy is to warn instead of raise for ``over``, ``divide`` and ``invalid``,
    which are too easily missed in data generation jobs running on a headless compute node.
    Underflow is deliberately ignored.

    A new ``np.errstate`` is created for each call,
    so decorated functions can be nested, recursive or used from multiple threads.
    """

    @functools.wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        with np.errstate(over="raise", under="ignore", divide="raise", invalid="raise"):
            return func(*args, **kwargs)

    return wrapper


def _as_ml(ml: ModuleType, *values: float) -> tuple | float:
    """Convert parameters to the number type of the math library.

    Without this conversion, operations between parameters are evaluated in double precision,
    even when ``ml`` is ``mpmath``.

    Parameters
    ----------
    ml
        The math library, ``numpy`` or ``mpmath``.
    values
        The parameters to convert.

    Returns
    -------
    converted
        The parameters as ``mpmath`` numbers if ``ml`` is ``mpmath``, otherwise unchanged.
        A single parameter is returned as a single value instead of a tuple.
    """
    if ml is mp:
        values = tuple(mp.mpf(value) for value in values)
    return values[0] if len(values) == 1 else values


def _mp_elementwise[**P, R](method: Callable[P, R]) -> Callable[P, R]:
    """Decorator for the ``compute_*`` methods, to support arrays when ``ml`` is ``mpmath``.

    The elementary functions of mpmath only accept a single number.
    When ``ml`` is ``mpmath``, the decorated method is therefore called once per element,
    after converting each element to an ``mpmath.mpf``.

    - A single number gives a single ``mpmath`` number.
    - Any array-like input (list, float array or object array) gives a NumPy object array
      of ``mpmath`` numbers with the same shape.

    When ``ml`` is ``numpy``, the method is called unchanged.

    Any other math library raises a ``ValueError``,
    and ``mpmath`` numbers with ``ml`` set to ``numpy`` raise a ``TypeError``.
    """
    signature = inspect.signature(method)
    if len(signature.parameters) != 3:
        raise TypeError(
            f"{method.__name__} must have exactly three parameters: "
            "self, the time lags or frequencies, and ml."
        )

    @functools.wraps(method)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        bound = signature.bind(*args, **kwargs)
        bound.apply_defaults()
        self, values, ml = bound.arguments.values()
        if ml is not np and ml is not mp:
            raise ValueError(f"The math library must be numpy or mpmath, got {ml.__name__}.")
        if ml is np:
            if np.asarray(values).dtype == object:
                raise TypeError("Use ml=mpmath to evaluate mpmath numbers.")
            return method(self, values, ml)
        if np.ndim(values) == 0:
            return method(self, mp.mpf(values), ml)
        evaluate = np.frompyfunc(lambda value: method(self, mp.mpf(value), ml), 1, 1)
        return evaluate(np.asarray(values, dtype=object))

    return wrapper


def _solve_lyapunov_mp(theta: mp.matrix, b: mp.matrix) -> mp.matrix:
    r"""Solve the Lyapunov equation in extended precision.

    The equation is :math:`\Theta M_\infty + M_\infty \Theta^\dagger = -2B`.
    All arithmetic uses the working precision of mpmath set by the caller.

    Parameters
    ----------
    theta
        The matrix :math:`\Theta`.
    b
        The strength :math:`B` of the Gaussian fluctuating force.

    Returns
    -------
    stat_covar
        The stationary covariance :math:`M_\infty` of the state.
    """
    dim = theta.rows
    theta_obj = np.array(theta.tolist(), dtype=object)
    eye_obj = np.array(mp.eye(dim).tolist(), dtype=object)
    kron_sum = np.kron(theta_obj, eye_obj) + np.kron(eye_obj, theta_obj)
    rhs = mp.matrix([-2 * b[i, j] for i in range(dim) for j in range(dim)])
    vec_covar = mp.lu_solve(mp.matrix(kron_sum.tolist()), rhs)
    return mp.matrix([[vec_covar[i * dim + j] for j in range(dim)] for i in range(dim)])


@attrs.define
class _BlockAverageCoeffs:
    """The quantities needed to sample block averages of a linear SDE.

    All quantities are computed in extended precision and rounded to double precision.
    """

    g: NDArray[float]
    """The weights :math:`g` of the state at the start of the time step."""

    k: NDArray[float]
    """The weights :math:`k` of the state noise."""

    block_noise_var: float
    r"""The variance of :math:`\eta_n`."""

    matexp: NDArray[float]
    r"""The one-step propagator :math:`e^{\Theta}`."""

    stat_covar: NDArray[float]
    r"""The stationary covariance :math:`M_\infty` of the state."""

    step_covar: NDArray[float]
    """The covariance :math:`M_1` of the state noise over one time step."""


def _block_average_coeffs(theta: mp.matrix, b: mp.matrix) -> _BlockAverageCoeffs:
    r"""Compute the coefficients that sample a block average between two consecutive states.

    Consider the linear SDE :math:`\dot{X} = \Theta X + F`
    with :math:`\langle F(t) F(t')^\dagger \rangle = 2B\delta(t - t')`.
    The block average of the first component over the time step from :math:`n` to :math:`n + 1`,
    :math:`Z_n = \int_n^{n+1} x\,\mathrm{d}t`,
    conditioned on the states :math:`X_n` and :math:`X_{n+1}`, is

    .. math::

        Z_n = g^\dagger X_n + k^\dagger \left(X_{n+1} - e^{\Theta} X_n\right) + \eta_n,

    where :math:`\eta_n` is Gaussian noise with mean zero and variance ``block_noise_var``,
    independent of the states.

    All intermediate results are computed with ``MPMATH_DPS`` decimal digits
    and only rounded to double precision at the end,
    because the closed-form expressions subtract nearly equal terms for slow processes.

    Parameters
    ----------
    theta
        The matrix :math:`\Theta`, built with ``MPMATH_DPS`` decimal digits.
    b
        The strength :math:`B` of the Gaussian fluctuating force,
        built with ``MPMATH_DPS`` decimal digits.

    Returns
    -------
    coeffs
        The block-average coefficients, see ``_BlockAverageCoeffs``.
    """
    with mp.workdps(MPMATH_DPS):
        two_b = 2 * b
        dim = theta.rows

        # One-step propagator, stationary covariance and step covariance.
        stat_covar = _solve_lyapunov_mp(theta, b)
        matexp = mp.expm(theta)
        step_covar = stat_covar - matexp @ stat_covar @ matexp.T

        # Integrated propagator theta^{-1} (e^theta - I).
        theta_inv = mp.inverse(theta)
        matexp_int = theta_inv @ (matexp - mp.eye(dim))

        # Covariances of the noise of the block average with the state noise and with itself.
        # Only the first component is averaged, so only the first row of theta^{-1} is needed.
        theta_inv_row = theta_inv[0, :]
        covar_zx_row = theta_inv_row @ (step_covar - two_b @ matexp_int.T)
        covar_zz = (
            theta_inv_row
            @ (step_covar - matexp_int @ two_b - two_b @ matexp_int.T + two_b)
            @ theta_inv_row.T
        )[0, 0]

        # Split the noise of the block average into a part explained by the state noise,
        # with weights k, and an independent remainder eta_n.
        k_col = mp.lu_solve(step_covar, covar_zx_row.T)
        block_noise_var = covar_zz - (covar_zx_row @ k_col)[0, 0]

        return _BlockAverageCoeffs(
            g=np.array([float(matexp_int[0, j]) for j in range(dim)]),
            k=np.array([float(k_col[j]) for j in range(dim)]),
            block_noise_var=float(block_noise_var),
            matexp=np.array(matexp.tolist(), dtype=float),
            stat_covar=np.array(stat_covar.tolist(), dtype=float),
            step_covar=np.array(step_covar.tolist(), dtype=float),
        )


@attrs.define
class BaseTerm:
    """Base class for the base-model terms of a covariance kernel.

    The base models are white noise, exponential decay,
    the stochastic harmonic oscillator and power-law decay.
    """

    a0: float = attrs.field(converter=float)
    """The amplitude :math:`A_0`, equal to the ACF integral :math:`C(0)`."""

    @property
    def typst(self) -> str:
        """A Typst equation describing the term."""
        raise NotImplementedError

    @property
    def latex(self) -> str:
        """A LaTeX equation describing the term."""
        raise NotImplementedError

    def compute_acf(self, times: NDArray[float], ml: ModuleType = np) -> NDArray[float]:
        r"""Compute the analytical autocorrelation function (ACF) of the continuous-time process.

        Parameters
        ----------
        times
            The time lags :math:`\Delta_t`.
        ml
            The math library that provides the elementary functions,
            ``numpy`` (default) or ``mpmath``.

        Returns
        -------
        acf
            The ACF, with the same shape as ``times``.
        """
        raise NotImplementedError

    def compute_psd(self, freqs: NDArray[float], ml: ModuleType = np) -> NDArray[float]:
        r"""Compute the analytical power spectral density (PSD) of the continuous-time process.

        Parameters
        ----------
        freqs
            The frequencies :math:`f`.
        ml
            The math library that provides the elementary functions,
            ``numpy`` (default) or ``mpmath``.

        Returns
        -------
        psd
            The PSD, with the same shape as ``freqs``.
        """
        raise NotImplementedError

    def compute_msd(self, times: NDArray[float], ml: ModuleType = np) -> NDArray[float]:
        r"""Compute the analytical mean-squared displacement (MSD)
        of the time-integrated continuous-time process.

        Parameters
        ----------
        times
            The time lags :math:`\Delta_t`.
        ml
            The math library that provides the elementary functions,
            ``numpy`` (default) or ``mpmath``.

        Returns
        -------
        msd
            The MSD, with the same shape as ``times``.
        """
        raise NotImplementedError

    def sample(self, nseq: int, nstep: int, rng: np.random.Generator) -> NDArray[float]:
        r"""Sample sequences of block averages of the continuous-time process.

        Each sequence is initialized from the stationary distribution.

        Parameters
        ----------
        nseq
            The number of independent sequences, :math:`M`.
        nstep
            The sequence length, :math:`N`.
        rng
            The random number generator.

        Returns
        -------
        sequences
            The sampled sequences, shape ``(nseq, nstep)``, with one row per independent sequence.
            Each element is the block average of the continuous-time process over one time step.
        """
        raise NotImplementedError


@attrs.define
class PowTerm(BaseTerm):
    alpha: float = attrs.field(converter=float)
    theta: float = attrs.field(converter=float)
    taus: NDArray[float] = attrs.field(init=False)
    weights: NDArray[float] = attrs.field(init=False)

    def __attrs_post_init__(self):
        # Order of the numerical quadrature
        order = 135
        taus, weights = make_grid_pow_rational_chebyshev(order, self.theta, self.alpha)

        self.taus = taus
        self.weights = weights

    @property
    def typst(self) -> str:
        return f"upright(P)({self.a0}, {self.alpha}, {self.theta})"

    @property
    def latex(self) -> str:
        return rf"\operatorname{{P}}({self.a0}, {self.alpha}, {self.theta})"

    @_mp_elementwise
    def compute_acf(self, times: NDArray[float], ml: ModuleType = np) -> NDArray[float]:
        a0, alpha, theta = _as_ml(ml, self.a0, self.alpha, self.theta)

        if alpha <= 1 or alpha == 2:
            raise ValueError(f"Invalid {alpha=}")

        return a0 * (alpha - 1) / (2 * theta) * (1 + abs(times) / theta) ** (-alpha)

    @_mp_elementwise
    def compute_psd(self, freqs: NDArray[float], ml: ModuleType = np) -> NDArray[float]:
        a0, alpha, theta = _as_ml(ml, self.a0, self.alpha, self.theta)

        if alpha <= 1 or alpha == 2:
            raise ValueError(f"Invalid {alpha=}")

        zs = 1j * 2 * ml.pi * freqs * theta
        # Compute the real part of exp(z) * E_\alpha(z), required for the analytical PSD.
        # E_\alpha is only available in mpmath, which evaluates one value at a time.
        # With mpmath, _mp_elementwise passes a single frequency.
        # With NumPy, each element is evaluated separately and rounded to double precision.
        if ml is mp:
            return a0 * (alpha - 1) * (mp.exp(zs) * mp.expint(alpha, zs)).real
        real_part = np.vectorize(
            lambda z: float((mp.exp(z) * mp.expint(alpha, z)).real), otypes=[float]
        )
        return a0 * (alpha - 1) * real_part(zs)

    @_mp_elementwise
    def compute_msd(self, times: NDArray[float], ml: ModuleType = np) -> NDArray[float]:
        a0, alpha, theta = _as_ml(ml, self.a0, self.alpha, self.theta)

        if alpha <= 1 or alpha == 2:
            raise ValueError(f"Invalid {alpha=}")

        msd = (alpha - 2) * abs(times) / theta - 1 + (1 + abs(times) / theta) ** (-alpha + 2)
        msd *= a0 * theta / (alpha - 2)
        return msd

    def sample(self, nseq: int, nstep: int, rng: np.random.Generator) -> NDArray[float]:
        alpha = self.alpha
        theta = self.theta

        sequences = np.zeros((nseq, nstep))

        for tau, weight in zip(self.taus, self.weights, strict=True):
            sequences += np.sqrt(weight) * ExpTerm(
                self.a0 * (alpha - 1) / (theta) * tau, tau
            ).sample(nseq, nstep, rng)
        return sequences


@attrs.define
class SHOTerm(BaseTerm):
    f0: float = attrs.field(converter=float)
    q: float = attrs.field(converter=float)
    sde_theta: mp.matrix = attrs.field(init=False)
    b: mp.matrix = attrs.field(init=False)
    matexp: NDArray[float] = attrs.field(init=False)
    step_covar: NDArray[float] = attrs.field(init=False)
    stat_covar: NDArray[float] = attrs.field(init=False)
    g: NDArray[float] = attrs.field(init=False)
    k: NDArray[float] = attrs.field(init=False)
    block_noise_var: float = attrs.field(init=False)

    def __attrs_post_init__(self):
        with mp.workdps(MPMATH_DPS):
            omega0 = 2 * mp.pi * self.f0
            self.sde_theta = mp.matrix([[0, 1], [-(omega0**2), -omega0 / self.q]])
            self.b = mp.matrix([[0, 0], [0, self.a0 * omega0**4 / 2]])
        coeffs = _block_average_coeffs(self.sde_theta, self.b)
        self.g = coeffs.g
        self.k = coeffs.k
        self.block_noise_var = coeffs.block_noise_var
        self.matexp = coeffs.matexp
        self.stat_covar = coeffs.stat_covar
        self.step_covar = coeffs.step_covar

    @property
    def typst(self) -> str:
        return f"upright(S)({self.a0}, {self.f0}, {self.q})"

    @property
    def latex(self) -> str:
        return rf"\operatorname{{S}}({self.a0}, {self.f0}, {self.q})"

    @_mp_elementwise
    def compute_acf(self, times: NDArray[float], ml: ModuleType = np) -> NDArray[float]:
        a0, f0, q = _as_ml(ml, self.a0, self.f0, self.q)
        eta = ml.sqrt(abs(1 / (4 * q**2) - 1))
        ft = 2 * ml.pi * f0 * abs(times)

        if 0 < q < 0.5:
            exp_arg_plus = (eta - 0.5 / q) * ft
            exp_arg_minus = (-eta - 0.5 / q) * ft

            acf = q * (ml.exp(exp_arg_plus) + ml.exp(exp_arg_minus))
            acf += (ml.exp(exp_arg_plus) - ml.exp(exp_arg_minus)) / (2 * eta)
            acf *= 0.5 * ml.pi * a0 * f0

        elif q >= 0.5:
            acf = a0 * ml.pi * f0 * q * ml.exp(-0.5 * ft / q)
            if q == 0.5:
                acf *= 1 + ft
            else:
                scarg = eta * ft
                acf *= ml.cos(scarg) + ml.sin(scarg) / (2 * eta * q)
        else:
            raise ValueError(f"Invalid {q=}")

        return acf

    @_mp_elementwise
    def compute_psd(self, freqs: NDArray[float], ml: ModuleType = np) -> NDArray[float]:
        a0, f0, q = _as_ml(ml, self.a0, self.f0, self.q)
        return a0 * f0**4 / ((freqs**2 - f0**2) ** 2 + (freqs * f0 / q) ** 2)

    @_mp_elementwise
    def compute_msd(self, times: NDArray[float], ml: ModuleType = np) -> NDArray[float]:
        a0, f0, q = _as_ml(ml, self.a0, self.f0, self.q)
        eta = ml.sqrt(abs(1 / (4 * q**2) - 1))
        ft = 2 * ml.pi * f0 * abs(times)
        prefactor = a0 / (2 * ml.pi * f0 * q)

        if 0 < q < 0.5:
            exp_arg_plus = (eta - 0.5 / q) * ft
            exp_arg_minus = (-eta - 0.5 / q) * ft
            sinh_prefactor = 1 / (2 * eta * q) * (1 - 3 * q**2)

            msd = (1 - q**2) * (ml.exp(exp_arg_plus) + ml.exp(exp_arg_minus))
            msd += sinh_prefactor * (ml.exp(exp_arg_plus) - ml.exp(exp_arg_minus))
            msd *= prefactor / 2

        elif q >= 0.5:
            msd = prefactor * ml.exp(-ft / (2 * q))
            if q == 0.5:
                msd *= 1 + 2 * ml.pi * f0 * abs(times) / 3
                msd *= 1 - q**2
            else:
                scarg = eta * ft
                sin_prefactor = 1 / (2 * eta * q) * (1 - 3 * q**2)
                msd *= (1 - q**2) * ml.cos(scarg) + sin_prefactor * ml.sin(scarg)
        else:
            raise ValueError(f"Invalid {q=}")

        msd += a0 * abs(times) - prefactor * (1 - q**2)
        return msd

    def sample(self, nseq: int, nstep: int, rng: np.random.Generator) -> NDArray[float]:
        noise = rng.multivariate_normal(
            np.zeros(2), self.step_covar, size=(nstep, nseq), method="cholesky"
        ).transpose(0, 2, 1)
        states = np.zeros((nstep + 1, 2, nseq))
        states[0, :, :] = rng.multivariate_normal(
            np.zeros(2), self.stat_covar, size=nseq, method="cholesky"
        ).T

        for istep in range(nstep):
            states[istep + 1, :, :] = noise[istep, :, :] + self.matexp @ states[istep, :, :]

        block_noise = rng.normal(0, np.sqrt(self.block_noise_var), size=(nstep, nseq))
        sequences = self.g @ states[:-1] + self.k @ noise + block_noise
        return sequences.transpose(1, 0)


@attrs.define
class ExpTerm(BaseTerm):
    tau: float = attrs.field(converter=float)
    sde_theta: mp.matrix = attrs.field(init=False)
    b: mp.matrix = attrs.field(init=False)
    matexp: float = attrs.field(init=False)
    stat_covar: float = attrs.field(init=False)
    step_covar: float = attrs.field(init=False)
    g: float = attrs.field(init=False)
    k: float = attrs.field(init=False)
    block_noise_var: float = attrs.field(init=False)

    def __attrs_post_init__(self):
        with mp.workdps(MPMATH_DPS):
            tau = mp.mpf(self.tau)
            self.sde_theta = mp.matrix([[-1 / tau]])
            self.b = mp.matrix([[self.a0 / (2 * tau**2)]])
        coeffs = _block_average_coeffs(self.sde_theta, self.b)
        self.g = coeffs.g[0]
        self.k = coeffs.k[0]
        self.block_noise_var = coeffs.block_noise_var
        self.matexp = coeffs.matexp[0, 0]
        self.stat_covar = coeffs.stat_covar[0, 0]
        self.step_covar = coeffs.step_covar[0, 0]

    @property
    def typst(self) -> str:
        return f"upright(E)({self.a0}, {self.tau})"

    @property
    def latex(self) -> str:
        return rf"\operatorname{{E}}({self.a0}, {self.tau})"

    @_mp_elementwise
    def compute_acf(self, times: NDArray[float], ml: ModuleType = np) -> NDArray[float]:
        a0, tau = _as_ml(ml, self.a0, self.tau)
        return 0.5 * a0 / tau * ml.exp(-abs(times / tau))

    @_mp_elementwise
    def compute_psd(self, freqs: NDArray[float], ml: ModuleType = np) -> NDArray[float]:
        a0, tau = _as_ml(ml, self.a0, self.tau)
        return a0 / (1 + (2 * ml.pi * tau * freqs) ** 2)

    @_mp_elementwise
    def compute_msd(self, times: NDArray[float], ml: ModuleType = np) -> NDArray[float]:
        a0, tau = _as_ml(ml, self.a0, self.tau)
        return a0 * (times + tau * (ml.exp(-abs(times) / tau) - 1))

    def sample(self, nseq: int, nstep: int, rng: np.random.Generator) -> NDArray[float]:
        noise = rng.normal(0, np.sqrt(self.step_covar), size=(nseq, nstep))
        x0 = rng.normal(0, np.sqrt(self.stat_covar), size=nseq)
        zi = (x0 * self.matexp)[:, np.newaxis]  # shape (nseq, 1)
        states, _ = sp.signal.lfilter([1.0], [1.0, -self.matexp], x=noise, zi=zi)
        start_states = np.concatenate((x0[:, np.newaxis], states[:, :-1]), axis=1)
        block_noise = rng.normal(0, np.sqrt(self.block_noise_var), size=(nseq, nstep))
        return self.g * start_states + self.k * noise + block_noise


@attrs.define
class WhiteTerm(BaseTerm):
    @property
    def typst(self) -> str:
        return f"upright(W)({self.a0})"

    @property
    def latex(self) -> str:
        return rf"\operatorname{{W}}({self.a0})"

    @_mp_elementwise
    def compute_acf(self, times: NDArray[float], ml: ModuleType = np) -> NDArray[float]:
        a0 = _as_ml(ml, self.a0)
        if ml is mp:
            return a0 if times == 0 else mp.mpf(0)
        return np.where(times == 0, a0, 0.0)

    @_mp_elementwise
    def compute_psd(self, freqs: NDArray[float], ml: ModuleType = np) -> NDArray[float]:
        a0 = _as_ml(ml, self.a0)
        if ml is mp:
            return a0
        return np.full_like(freqs, a0, dtype=float)

    @_mp_elementwise
    def compute_msd(self, times: NDArray[float], ml: ModuleType = np) -> NDArray[float]:
        a0 = _as_ml(ml, self.a0)
        return a0 * times

    def sample(self, nseq: int, nstep: int, rng: np.random.Generator) -> NDArray[float]:
        return rng.normal(loc=0.0, scale=np.sqrt(self.a0), size=(nseq, nstep))


@strict_fp
def compute(
    terms: list[BaseTerm], nstep: int
) -> tuple[NDArray[float], NDArray[float], NDArray[float]]:
    r"""Compute the analytical PSD, ACF and MSD
    of the sampled sequences of block averages defined by a covariance kernel.

    At integer time lags,
    the MSD of the sampled sequences equals the MSD of the continuous-time process.
    The ACF of the block averages follows from this MSD as

    .. math::

        \bar{c}_n = \frac{1}{2} \left[
            \mathrm{MSD}(n + 1) - 2\,\mathrm{MSD}(n) + \mathrm{MSD}(n - 1)
        \right],

    with :math:`\mathrm{MSD}(-1) = \mathrm{MSD}(1)`.
    This is computed with ``MPMATH_DPS`` decimal digits.

    The PSD is the expected periodogram of a sequence of :math:`N` block averages.
    It differs from the PSD of the continuous-time process
    because of aliasing and the finite sequence length.

    Parameters
    ----------
    terms
        The base-model terms of the covariance kernel.
    nstep
        The sequence length, :math:`N`.

    Returns
    -------
    psd
        The PSD at the frequencies ``np.fft.rfftfreq(nstep)``.
    acf
        The ACF at the time lags :math:`0, \ldots, N - 1`.
    msd
        The MSD at the time lags :math:`0, \ldots, N - 1`.
    """
    with mp.workdps(MPMATH_DPS):
        lags = np.arange(nstep + 1, dtype=float)
        msd = sum(term.compute_msd(lags, ml=mp) for term in terms)
        # At lag 0, the second difference is MSD(1), because MSD(-1) = MSD(1) and MSD(0) = 0.
        acf = np.concatenate(([msd[1]], (msd[2:] - 2 * msd[1:-1] + msd[:-2]) / 2)).astype(float)
        msd = msd[:-1].astype(float)
    # The expected periodogram is the Fourier transform of the ACF with weights 1 - |m| / N,
    # for the lags m = -(N - 1), ..., N - 1. The FFT is periodic in N,
    # so the negative lag -m is added to the lag N - m.
    acf_wrapped = acf * np.arange(nstep, 0, -1) / nstep
    acf_wrapped[1:] += acf_wrapped[:0:-1]
    psd = np.fft.rfft(acf_wrapped).real
    return psd, acf, msd


@strict_fp
def compute_model(
    terms: list[BaseTerm], freqs: NDArray[float], times: NDArray[float]
) -> tuple[NDArray[float], NDArray[float]]:
    r"""Compute the analytical PSD and ACF
    of the continuous-time process defined by a covariance kernel.

    The MSD of the continuous-time process is not computed here
    as it equals the MSD returned by :func:`compute`.

    Parameters
    ----------
    terms
        The base-model terms of the covariance kernel.
    freqs
        The frequencies :math:`f`.
    times
        The time lags :math:`\Delta_t`.

    Returns
    -------
    psd
        The PSD, with the same shape as ``freqs``.
    acf
        The ACF, with the same shape as ``times``.
    """
    acf = 0
    psd = 0
    for term in terms:
        acf += term.compute_acf(times)
        psd += term.compute_psd(freqs)
    return psd, acf


def compute_t90(
    nonwhite_terms: list[BaseTerm],
    acint_target: float,
    tol: float = 0.1,
    tmax: int = 1024,
    max_doublings: int = 2,
    doubling_index: int = 0,
) -> float:
    r"""Compute the settling time-lag of the ACF integral of the block averages.

    The ACF of the block averages is the second difference of the MSD, see :func:`compute`.
    Its sum over the lags from :math:`-n` to :math:`n` reduces to
    a first difference of the MSD:

    .. math::

        \bar{c}_0 + 2 \sum_{m=1}^{n} \bar{c}_m = \mathrm{MSD}(n + 1) - \mathrm{MSD}(n).

    This is the exact ACF integral of the block averages up to lag :math:`n`.
    It converges to ``acint_target`` for large :math:`n`,
    and is computed with ``MPMATH_DPS`` decimal digits.

    Parameters
    ----------
    nonwhite_terms
        The base-model terms of the covariance kernel, excluding white noise.
    acint_target
        Target value of the ACF integral, excluding the white noise terms.
    tol
        Relative tolerance within which the ACF integral is considered settled.
    tmax
        Maximum time lag to be considered in the ACF integral.
    max_doublings
        Maximum number of times ``tmax`` may be doubled.
    doubling_index
        Number of times ``tmax`` has already been doubled.

    Returns
    -------
    t90
        Smallest lag from which the ACF integral stays within the tolerance ``tol``.

    Raises
    ------
    RuntimeError
        If the integral has not settled after ``max_doublings`` doublings.
    """
    lags = np.arange(tmax + 2, dtype=float)
    with mp.workdps(MPMATH_DPS):
        msd = sum(term.compute_msd(lags, ml=mp) for term in nonwhite_terms)
        # The ACF integral up to lag n is MSD(n + 1) - MSD(n), for n = 0, ..., tmax.
        acint = (msd[1:] - msd[:-1]).astype(float)
    frac = acint / acint_target

    outside_band = np.abs(frac - 1.0) > tol
    if not outside_band.any():
        return lags[0]
    last_outside = np.where(outside_band)[0][-1]
    if last_outside != len(frac) - 1:
        return lags[last_outside + 1]

    if doubling_index == max_doublings:
        raise RuntimeError(
            f"ACF integral did not settle with a tolerance of {tol:.0%} "
            f"after doubling the range {max_doublings} times."
        )

    return compute_t90(
        nonwhite_terms,
        acint_target,
        tol=tol,
        tmax=2 * tmax,
        max_doublings=max_doublings,
        doubling_index=doubling_index + 1,
    )


def compute_f90(
    nonwhite_terms: list[BaseTerm],
    variance_target: float,
    df: float = 1e-3,
    fmax: float = 0.5,
    max_doublings: int = 2,
    doubling_index: int = 0,
) -> float:
    """Compute the frequency at which the cumulative PSD integral
    reaches 90% of ``variance_target``.

    Parameters
    ----------
    nonwhite_terms
        The base-model terms of the covariance kernel, excluding white noise.
    variance_target
        Target value of the variance of the continuous-time process,
        excluding the white noise terms.
    df
        Frequency-grid spacing.
    fmax
        Maximum frequency to be considered in the cumsum.
    max_doublings
        Maximum number of times ``fmax`` may be doubled.
    doubling_index
        Number of times ``fmax`` has already been doubled.

    Returns
    -------
    f90
        Frequency at which the cumulative PSD integral reaches 90% of ``variance_target``.

    Raises
    ------
    RuntimeError
        If the target fraction has not been reached after ``max_doublings`` doublings.
    """
    # TODO: f90 is computed from the PSD of the continuous-time process,
    # while the other quantities in KernelSummary describe the sampled block averages.
    # It should be computed from the PSD of the block averages instead.
    freqs = np.arange(0.0, fmax + df, df)
    psd = sum(term.compute_psd(freqs) for term in nonwhite_terms)
    captured = (psd[0] + 2.0 * np.concatenate(([0.0], np.cumsum(psd[1:])))) * df
    frac = captured / variance_target

    idx = np.argmax(frac >= 0.9)
    if frac[idx] >= 0.9:
        return freqs[idx]

    if doubling_index == max_doublings:
        raise RuntimeError(
            f"PSD integral did not reach 90% of the analytical variance "
            f"after doubling the frequency range {max_doublings} times."
        )

    return compute_f90(
        nonwhite_terms,
        variance_target,
        df=df,
        fmax=2 * fmax,
        max_doublings=max_doublings,
        doubling_index=doubling_index + 1,
    )


@attrs.define
class KernelSummary:
    """Container class holding the grid-independent properties of a covariance kernel.

    The properties describe the sampled sequences of block averages.
    """

    var: float = attrs.field(converter=float)
    """The variance of the block averages."""

    acint: float = attrs.field(converter=float)
    """The ACF integral."""

    corrtime_int: float = attrs.field(converter=float)
    """The integrated correlation time of the block averages."""

    corrtime_exp: float | None = attrs.field(converter=attrs.converters.optional(float))
    """The exponential correlation time, or None if not defined."""

    t90: int = attrs.field(converter=int)
    """The settling lag of the ACF integral of the block averages, see :func:`compute_t90`.

    White noise terms are excluded.
    """

    f90: float = attrs.field(converter=float)
    """The 90% frequency of the PSD integral, see :func:`compute_f90`."""

    typst: str = attrs.field()
    """A Typst equation describing the kernel."""

    latex: str = attrs.field()
    """A LaTeX equation describing the kernel."""


@strict_fp
def summarize(terms: list[BaseTerm]) -> KernelSummary:
    """Compute the properties of a covariance kernel
    that do not depend on the sequence length or the number of sequences.

    Parameters
    ----------
    terms
        The base-model terms of the covariance kernel.

    Returns
    -------
    summary
        The grid-independent properties of the kernel,
        including its Typst and LaTeX equations.
    """
    nonwhite_terms = []
    corrtimes_exp = []
    with mp.workdps(MPMATH_DPS):
        acint = mp.mpf(0)
        acint_nonwhite = mp.mpf(0)
        var = mp.mpf(0)
        var_model_nonwhite = mp.mpf(0)
        for term in terms:
            psd0 = term.compute_psd(0.0, ml=mp)
            acint += psd0
            # The variance of the block averages is the MSD at lag one.
            var += term.compute_msd(1.0, ml=mp)

            # Filter out the white noise terms
            if not isinstance(term, WhiteTerm):
                nonwhite_terms.append(term)
                acint_nonwhite += psd0
                # TODO: f90 still has to be fixed.
                # Currently, f90 is still computed from the model PSD,
                # so it needs the model variance instead.
                var_model_nonwhite += term.compute_acf(0.0, ml=mp)
                corrtimes_exp.append(term.tau if isinstance(term, ExpTerm) else None)
    acint = float(acint)
    acint_nonwhite = float(acint_nonwhite)
    var = float(var)
    var_model_nonwhite = float(var_model_nonwhite)

    if abs(acint - ACINT_REF) > 1e-10:
        raise ValueError(f"kernel has {acint=}")
    corrtime_exp = None
    if len(corrtimes_exp) == 1 and corrtimes_exp[0] is not None:
        corrtime_exp = corrtimes_exp[0]
    return KernelSummary(
        var=var,
        acint=acint,
        corrtime_int=0.5 * acint / var,
        corrtime_exp=corrtime_exp,
        t90=compute_t90(nonwhite_terms, acint_nonwhite),
        # TODO: f90 still describes the continuous-time process, see compute_f90.
        f90=compute_f90(nonwhite_terms, var_model_nonwhite),
        typst=" + ".join(term.typst for term in terms),
        latex=" + ".join(term.latex for term in terms),
    )


@strict_fp
def sample(
    terms: list[BaseTerm], nseq: int, nstep: int, rng: np.random.Generator
) -> NDArray[float]:
    """Sample sequences of block averages
    of the continuous-time process defined by a covariance kernel.

    The base-model terms are sampled independently and their sequences are summed.

    Parameters
    ----------
    terms
        The base-model terms of the covariance kernel.
    nseq
        The number of independent sequences, :math:`M`.
    nstep
        The sequence length, :math:`N`.
    rng
        The random number generator.

    Returns
    -------
    sequences
        The sampled sequences, shape ``(nseq, nstep)``, with one row per independent sequence.
        Each element is the block average of the continuous-time process over one time step.
    """
    sequences = np.zeros((nseq, nstep))

    for term in terms:
        sequences += term.sample(nseq, nstep, rng)

    return sequences
