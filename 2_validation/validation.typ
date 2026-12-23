// SPDX-FileCopyrightText: 2026 ACID Contributors <https://doi.org/10.5281/zenodo.15722902>
// SPDX-License-Identifier: CC-BY-SA-4.0

#import "@preview/diverential:0.3.0": *

// Determine whether the settings are the official ones or not.
#let official_settings = json(sys.inputs.official_settings)
#let used_settings = json(sys.inputs.used_settings)
#let is_official = (official_settings == used_settings)

// Document layout settings
#set page("a4", margin: 2cm, footer: context [
  #if not is_official {
    highlight[
      *WARNING: Preliminary results in figures and tables due to local settings!*
    ]
  }
  #h(1fr)
  Page #counter(page).display(
    "1/1",
    both: true,
  )
])
#show link: set text(blue)
#show table.cell.where(y: 0): set text(weight: "bold")
#let frame(stroke) = (x, y) => (
  top: if y < 2 { stroke } else { 0pt },
  bottom: stroke,
)
#set table(
  stroke: frame(rgb("222222")),
)
#set figure(placement: auto)
#show figure: set place(clearance: 2em)
#show figure.caption: it => [
  *#it.supplement #context (it.counter.display(it.numbering))#it.separator*#it.body
]
#let diag = math.op("diag")
#let ten(x) = { $upright(bold(#x))$ }

#align(center)[
  #text(size: 24pt)[
    *Validation of the AutoCorrelation Integral Drill (ACID) 2*
  ]

  Robbe Bohy,#super[†¶] Gözdenur Toraman,#super[†] Dieter Fauconnier,#super[†⁰] and Toon Verstraelen#super[✶¶]

  † Soete Laboratory, Ghent University, Technologiepark-Zwijnaarde 46, B-9052 Ghent, Belgium\
  ⁰ FlandersMake\@UGent, Core Lab MIRO, B-3001 Leuven, Belgium\
  ¶ Center for Molecular Modeling (CMM), Ghent University, Technologiepark-Zwijnaarde
  46, B-9052, Ghent, Belgium

  ✶E-mail: #link("mailto:toon.verstraelen@ugent.be", "toon.verstraelen@ugent.be")

  Version #read("../git-version.txt").trim() #read("../git-date.txt").trim()
]
= Summary
This document presents the validation of the ACID 2 dataset.
Unit tests ensure correctness of the mathematical derivations and implementations,
as described in `overview.typ`.
Here,
the validation of the resulting data is discussed,
with the goal of assessing whether the samples:
- Follow the desired distributions.
- Satisfy stationarity.
- Show minimal bias introduced by the encoding and decoding scheme.

The workflow also checks that the example code in `overview.typ` runs correctly on the generated data.

= Autocorrelation Function Consistency
This validation assesses whether the sampled trajectories are consistent with the target distribution defined by the Autocorrelation Function (ACF).

To probe this,
differences in the trajectory at different times are considered,
$
 y(Delta_t) = x(t + Delta_t) - x(t)
$
In contrast to $x(t)$,
whose distribution depends only on the variance,
the distribution of $y(Delta_t)$ is dependent on the ACF.
Its variance is given by
$
  "Var"[y] = "Var"[x(t + Delta_t)] + "Var"[x(t)] - 2 "Cov"[x(t + Delta_t),x(t)]
$
Under stationarity,
where the variance is constant and the covariance depends only on the time difference,
this simplifies to
$
  "Var"[y] = 2 (sigma^2 - "ACF"(Delta_t))
$
using
$
"Var"[x(t + Delta_t)] = "Var"[x(t)] = sigma^2  quad "and" quad "Cov"[x(t + Delta_t),x(t)] =  "ACF"(Delta_t)
$

A normalized variable $z$ is introduced
$
  z(Delta_t) = y(Delta_t) / "Std"[y],
$
which follows a standard normal distribution if the trajectories are sampled from the correct distribution.

This hypothesis is tested using the one-sample Cramér-von Mises (CvM) test with
$
  H_0 : z_i tilde.op cal(N)(0, 1)
$
The test statistic is calculated using
$
T = 1/(12 N_"samples") + sum_(i = 1)^N_"samples" [(2i-1)/(2N_"samples") - F^*(z_i)]^2
$
where $F^*(z_i)$ is the theoretical distribution evaluated at the empirical data points,
and $N_"samples"$ is the number of samples $z_i$ at a given $Delta_t$.

The time lags $Delta_t$ are sampled non-uniformly,
with dense coverage at short times and progressively sparser coverage at longer times,
since small $Delta_t$ contribute most strongly to the covariance.
This is achieved using the recursive construction
$
  Delta_t^((k+1)) = max(Delta_t^((k)) + 1, floor(gamma Delta_t^((k))))
$
with $gamma gt 1$,
starting from $Delta_t^((0)) = 1$.

The resulting $p$-values are evaluated as a function of $Delta_t$ in @fig-acf-consist.
Comparison of these $p$-values against a conventional threshold such as $alpha = 0.05$ provides a first indication of agreement with the expected distribution.

However, individual $p$-values must be interpreted with care.
Even when the null hypothesis is correct,
$p$-values are random variables that are uniformly distributed on $[0,1]$,
so that a fraction $alpha$ of all tests will yield $p lt alpha$ @murdoch2008p @wasserstein2016asa.
Consequently, isolated "significant" values are expected and do not in themselves indicate a deviation from the model.
Likewise,
large $p$-values correspond to observations that are not unusual under the assumed distribution,
but they should not be interpreted as direct evidence for its correctness @greenland2016statistical.

For this reason,
the validation focuses on the distribution of $p$-values across all considered $Delta_t$.
Under $H_0$,
these should follow a uniform distribution
$
  H_0 : p_i tilde.op U(0, 1),
$
which is tested using a second CvM test,
shown in the bottom panel of @fig-acf-consist.


#figure(
  image("output/acf_consist.svg"),
  caption: [
ACF consistency validation.
Top panels: $p$-values of the CvM test as a function of $Delta_t$,
with $alpha = 0.05$ (red dashed)
and low-covariance points in light gray.
Bottom panels: distributions of the $p$-values.
The $p_(U(0,1))$ corresponds to the CvM test for $U(0,1)$.
  ],
) <fig-acf-consist>

= Stationarity
Stationarity is assessed by evaluating the distribution of $x(t)$ at seven different relative times.
For each relative time,
samples are pooled across all trajectories of the longest available sequence length ($N=65536$) for each kernel.

Under stationarity,
the distribution of $x(t)$ must be independent of $t$ and follow
$
  x_i tilde.op cal(N)(0, sigma^2)
$

To test this,
a Cramér-von Mises test is applied on the normalized variables
$
  z_i = x_i / sigma
$
with
$
  H_0 : z_i tilde.op cal(N)(0, 1)
$

The resulting $p$-values are reported for each relative time in @tab-stat.

As in the ACF consistency analysis,
individual $p$-values should be interpreted with care:
even under $H_0$,
the $p$-values follow a $U(0,1)$ distribution.
As a result,
a fraction $alpha$ of all tests are expected to have $p lt alpha$.
Consequently,
the occurrence of a $p$-value below $0.05$ does not in itself indicate a violation of stationarity.

Instead of relying on individual $p$-values,
the assessment focuses on consistency across the full range of relative times.

#let stat = csv(sys.inputs.stationarity)
#let header_row = stat.at(0)
#let data_rows = stat.slice(1)

#figure(
  table(
    columns: 8,
    align: (left, center, center, center, center, center, center, center),
    stroke: none,
    table.hline(y: 0),
    table.hline(y: 2),
    table.hline(y: stat.len() + 1),
    table.header(
      table.cell(rowspan: 2, align: horizon)[Kernel],
      table.cell(colspan: 7, align: center)[*Relative Time*],
      ..header_row.slice(1).map(label => [*#label*])
    ),
    ..data_rows.flatten(),
  ),
  caption: [
    Cramér-von Mises $p$-values for stationarity, evaluated at seven relative times $t\/N$,
    pooled across all trajectories of the longest available sequence length ($N=65536$) for each kernel.
  ],
) <tab-stat>

= Encoding/decoding scheme

To reduce storage requirements,
the sequences are not stored as floating-point values,
but as unsigned integers.
Each floating-point value is mapped through the cumulative distribution function (CDF) of a Gaussian distribution and subsequently discretized on a uniform grid of $2^16$ points in the interval $[0,1]$.
This discretization yields an integer index representing the position on the grid.

Decoding is performed using a fixed lookup table constructed from the corresponding percent point function (inverse CDF).
Each stored index is mapped back to a floating-point value via the midpoint of the associated bin,
yielding a reconstructed trajectory $x_"codec" (t)$.

To quantify the impact of this discretization,
the power spectral density (PSD) of the trajectories is compared against a reference PSD.

Using the analytical ACF,
the covariance matrix ($ten(C)$) is constructed as
$
  ten(C)_(i j) = "ACF"(abs(i-j)),
$
with dimensions $N times N$.
The resulting reference PSD is obtained from the diagonal of the Fourier-transformed covariance matrix
$
  "PSD" = 1/N diag(ten(F)ten(C)ten(F)^dagger)
$
where $ten(F)$ denotes the discrete Fourier transform matrix:
$
  ten(F)_(j m) = exp(-i 2 pi thin j m \/ N)
$
This reference PSD construction incorporates the same finite-size and FFT-related artifacts as the sampled trajectories.

The contraction of the covariance with the Fourier transform matrices can be rewritten as a single FFT.
To show how this is achieved, the PSD is first written out in full:
$
  "PSD"_j = 1/N sum_(m=1)^N sum_(n=1)^N exp(-i 2 pi j(m - n) \/ N) "ACF"(m - n)
$
In this form, it is clear that the double summation can be rewritten as a single sum over $Delta = m - n$.
The second sum can be replaced by an integer counting the number of terms with a given $Delta$:
$
  "PSD"_j = sum_(Delta = -(N-1))^(N-1) exp(-i 2 pi j Delta \/ N) "ACF"(Delta) (N - abs(Delta))/N
$
Finally, we wrap the summation over $Delta$ into a sum from $0$ to $N-1$, to conform with the standard DFT definition, using the symmetry of the ACF and the exponential:
$
  "PSD"_j = sum_(Delta = 0)^(N-1) F_(j Delta) (
    "ACF"(Delta) (N - Delta)
    + "ACF"(N-Delta) Delta
  )/N
$

In parallel,
sampled trajectories are generated in full floating-point precision,
and their PSD is estimated.
This provides a baseline error,
defined as the root-mean-square error (RMSE) with respect to the reference PSD,
$
  "RMSE"_"float,ref" = sqrt(1/(M N_f) sum_(f=1)^N_f sum_(k=1)^M ("PSD"_("float")^((k)) (f) - "PSD"_("reference") (f))^2)
$
where $"PSD"_("float")^((k)) (f)$ is the floating-point precision PSD of sequence $k$ at frequency $f$,
$M$ is the number of independent sequences,
and $N_f$ is the number of non-negative frequency points.

In addition,
the $"RMSE"$ between the codec and the floating-point PSD is evaluated.
$
  "RMSE"_"codec,float"^((R)) = sqrt(1/(M N_f) sum_(f=1)^N_f sum_(k=1)^M ("PSD"_("codec")^((k,R))(f) - "PSD"_("float")^((k))(f))^2)
$
This measure isolates the deviations introduced by the codec itself,
independently of sampling noise.
The $"RMSE"_"codec,float"$ should converge to zero as the resolution increases.

@fig-codec demonstrates the scenario with the largest number of independent sequences considered in ACID 2: $M = 256$ and $"nseed" = 64$.
Even under these conditions,
the error introduced by the codec using $2^16$ bins remains significantly smaller than the intrinsic sampling error.
This comparison ensures that residual discrepancies are dominated by finite-sampling effects rather than by the discretization itself.

#figure(
  image("output/codec.svg"),
  caption: [
RMSE of the codec PSDs relative to the floating-point PSDs as a function of resolution,
with the production resolution ($2^16$ bins) highlighted by a red marker.
  ],
) <fig-codec>

#bibliography("references.bib")
