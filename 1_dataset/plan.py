#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 ACID Contributors <https://doi.org/10.5281/zenodo.15722902>
# SPDX-License-Identifier: CC-BY-SA-4.0 OR LGPL-3.0-or-later
"""Definition of the StepUp workflow to rebuild the ACID dataset.

See README.md for instructions on how to run this workflow.
"""

from stepup.core.api import copy, glob, hold, loadns, run, shq, static
from stepup.report.api import compile_typst

# Declare static files
path_settings = "local-settings.json" if glob("local-settings.json") else "settings.json"
static(
    "overview.typ",
    "references.bib",
    "settings.json",
    "kernels/",
    "scripts/",
    path_settings,
)

# Select the settings file.
copy(path_settings, "output/settings.json")

# Generate codec.
run(
    "./scripts/generate_lookup.py output/codec.zip",
    out="output/codec.zip",
)

# Generate all ZIP files
settings = loadns(path_settings)
generate_inp = ["output/codec.zip", "output/settings.json"]
with hold():
    # Holding back the steps until they are all declared, so the slowest steps are run first.
    for kernel in settings.kernels:
        run(
            f"./scripts/generate.py {shq(generate_inp)} {kernel} output/{kernel}.zip",
            inp=generate_inp,
            out=f"output/{kernel}.zip",
            # Indicate that pow is slower, only needed for run from scratch.
            # Later, actual timings are used.
            duration=2 if "pow" in kernel else 1,
        )

# Generate summary plots, table and report.
run(
    "./scripts/summarize.py output/settings.json output/kernels.csv",
    inp="output/settings.json",
    out="output/kernels.csv",
)

plot_inp = [
    "../matplotlibrc",
    "output/codec.zip",
    "output/settings.json",
    *[f"output/{kernel}.zip" for kernel in settings.kernels],
]
plot_out = [
    "output/plot_seqs.svg",
    "output/plot_acs.svg",
    "output/plot_psds.svg",
    "output/plot_msds.svg",
]
run(f"./scripts/plot.py {shq(plot_inp)} {shq(plot_out)}", inp=plot_inp, out=plot_out)
compile_typst(
    "overview.typ",
    sys_input_paths={
        "official_settings": "settings.json",
        "used_settings": "output/settings.json",
        "kernels": "output/kernels.csv",
    },
    path_root="../",
)
