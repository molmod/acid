#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 ACID Contributors <https://doi.org/10.5281/zenodo.15722902>
# SPDX-License-Identifier: CC-BY-SA-4.0 OR LGPL-3.0-or-later
"""Definition of the StepUp workflow to validate the ACID dataset.

See the top-level README.md for instructions on how to run this workflow.
"""

from stepup.core.api import loadns, run, shq, static
from stepup.report.api import compile_typst

static("scripts/", "validation.typ", "references.bib")

acf_consist_paths = []
stat_paths = []
codec_paths = []
used_settings_path = "../1_dataset/output/settings.json"
settings = loadns(used_settings_path)
for kernel in settings.kernels:
    paths_inp = [
        f"../1_dataset/output/{kernel}.zip",
        "../1_dataset/output/codec.zip",
        used_settings_path,
    ]
    run(
        f"./scripts/check_acf_consistency.py {shq(paths_inp)} output/{kernel}_acf_consist.npz",
        inp=paths_inp,
        out=f"output/{kernel}_acf_consist.npz",
    )
    acf_consist_paths.append(f"output/{kernel}_acf_consist.npz")
    run(
        f"./scripts/check_stationarity.py {shq(paths_inp)} output/{kernel}_stationarity.npz",
        inp=paths_inp,
        out=f"output/{kernel}_stationarity.npz",
    )
    stat_paths.append(f"output/{kernel}_stationarity.npz")
    run(
        f"./scripts/check_codec.py {kernel} output/{kernel}_codec.npz",
        out=f"output/{kernel}_codec.npz",
    )
    codec_paths.append(f"output/{kernel}_codec.npz")

example_path = "../1_dataset/scripts/example_usage.py"
run(
    f"./scripts/run_example.py {example_path} ../1_dataset/output",
    inp=[
        example_path,
        "../1_dataset/output/exp1w.zip",
        "../1_dataset/output/codec.zip",
    ],
)

paths_svg_out = ["output/acf_consist.svg", "output/codec.svg"]
run(
    f"./scripts/plot.py ../matplotlibrc --acf_consist {shq(acf_consist_paths)} "
    f"--codec {shq(codec_paths)} -- {shq(paths_svg_out)}",
    inp=["../matplotlibrc", *acf_consist_paths, *codec_paths],
    out=paths_svg_out,
)

run(
    f"./scripts/tabulate_stat.py {shq(stat_paths)} output/stationarity.csv",
    inp=stat_paths,
    out=["output/stationarity.csv"],
)

compile_typst(
    "validation.typ",
    sys_input_paths={
        "official_settings": "../settings.json",
        "used_settings": used_settings_path,
        "stationarity": "output/stationarity.csv",
    },
    path_root="../",
)
