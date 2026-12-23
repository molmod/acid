#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 ACID Contributors <https://doi.org/10.5281/zenodo.15722902>
# SPDX-License-Identifier: CC-BY-SA-4.0 OR LGPL-3.0-or-later

from stepup.core.api import copy, glob, plan, run, static

# Write Git information to text file for inclusion in documents.
run(
    "git log -n1 --pretty='%(describe:tags,match=v*) (%cs %h)' > git-version.txt",
    shell=True,
    out="git-version.txt",
    recheck=True,
)

# Local versus official settings
static("settings.json")
path_settings = "settings.json"
if glob("local-settings.json"):
    path_settings = "local-settings.json"
    static("local-settings.json")
copy(path_settings, "1_dataset/output/settings.json")

# Plan the three workflows
static("matplotlibrc", "acidic/")
for path_plan in static("?_*/plan.py"):
    plan("./plan.py", inp="../1_dataset/output/settings.json", workdir=path_plan.parent)
