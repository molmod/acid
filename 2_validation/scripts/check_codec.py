#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 ACID Contributors <https://doi.org/10.5281/zenodo.15722902>
# SPDX-License-Identifier: CC-BY-SA-4.0 OR LGPL-3.0-or-later
"""Validate the encoding and decoding scheme by comparing sampled PSDs against
the analytical PSD of the block averages.
"""

import argparse
from runpy import run_path

import numpy as np
from acidic.kernels import compute, sample
from acidic.utils import compute_amplitudes, generate_codec, lookup_integer
from path import Path
from stepup.core.api import amend

RESOLUTIONS = [2**10, 2**12, 2**14, 2**16, 2**18]

NSTEP = 1024
NSEQ = 256
NSEED = 64


def main():
    args = parse_args()
    run(args.kernel_name, args.npz_out)


def parse_args():
    parser = argparse.ArgumentParser(
        description="Validate the codec with the analytical PSD of the block averages."
    )
    parser.add_argument("kernel_name", type=str, help="The kernel name.")
    parser.add_argument("npz_out", type=Path, help="The output NPZ path.")
    return parser.parse_args()


def run(kernel_name: str, path_npz: Path):
    """
    Compare the PSD of sampled trajectories with the analytical PSD of the block averages,
    and quantify the error introduced by the codec at different resolutions.

    Parameters
    ----------
    kernel_name
        The name of the kernel.
    path_npz
        Output NPZ path to store the results.
    """
    path_py = f"../1_dataset/kernels/{kernel_name}.py"
    amend(inp=path_py)
    terms = run_path(path_py)["terms"]

    # Analytical PSD and std of the block averages
    psd_an, acf, _ = compute(terms, NSTEP)
    std = np.sqrt(acf[0])

    codecs = {resolution: generate_codec(resolution) for resolution in RESOLUTIONS}
    rmse_float_an_per_seed = np.zeros(NSEED)
    rmse_codec_float_per_seed = np.zeros((len(RESOLUTIONS), NSEED))

    for iseed in range(NSEED):
        # Sample trajectories
        seed = np.frombuffer(f"{kernel_name}-{iseed}".encode("ascii"), dtype=np.uint8)
        rng = np.random.default_rng(seed)
        traj_float = sample(terms, NSEQ, NSTEP, rng)

        # PSD of the floating-point trajectories
        psd_float = compute_amplitudes(traj_float)
        rmse_float_an_per_seed[iseed] = np.sqrt(np.mean((psd_float - psd_an) ** 2))

        # PSD of codec-encoded trajectories at each resolution
        for ires, resolution in enumerate(RESOLUTIONS):
            boundary, midpoint = codecs[resolution]
            indices = lookup_integer(traj_float, std, boundary)
            traj_codec = midpoint[indices] * std
            psd_codec = compute_amplitudes(traj_codec)
            rmse_codec_float_per_seed[ires, iseed] = np.sqrt(np.mean((psd_codec - psd_float) ** 2))

    np.savez(
        path_npz,
        resolutions=np.array(RESOLUTIONS),
        rmse_float_an_per_seed=rmse_float_an_per_seed,
        rmse_codec_float_per_seed=rmse_codec_float_per_seed,
        allow_pickle=False,
    )


if __name__ == "__main__":
    main()
