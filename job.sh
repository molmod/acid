#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 ACID Contributors <https://doi.org/10.5281/zenodo.15722902>
# SPDX-License-Identifier: CC-BY-SA-4.0
#SBATCH --job-name=acid
#SBATCH --nodes=1
#SBATCH --ntasks-per-node=1
#SBATCH --cpus-per-task=8
#SBATCH --time=12:00:00
#SBATCH --mem=20G

# Optional argument: file with the Zenodo token, to upload a draft release.
if [[ -n "$1" ]]; then
  STEPUP_DATA_ZENODO_TOKEN=$(< "$1") || exit 1
  export STEPUP_DATA_ZENODO_TOKEN
fi

module use .venv/modules
module load acid
time stepup build -j ${SLURM_CPUS_PER_TASK}
