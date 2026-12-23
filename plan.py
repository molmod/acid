#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 ACID Contributors <https://doi.org/10.5281/zenodo.15722902>
# SPDX-License-Identifier: CC-BY-SA-4.0 OR LGPL-3.0-or-later

from stepup.core.api import plan, run, static

# Write Git information to text file for inclusion in documents.
run(
    "git describe --tags --match 'v*' > git-version.txt",
    shell=True,
    out="git-version.txt",
    recheck=True,
)
run(
    "git log -n1 --pretty='format:(%cs %h)' > git-date.txt",
    shell=True,
    out="git-date.txt",
    recheck=True,
)

static("matplotlibrc", "acidic/")
for path_plan in static("?_*/plan.py"):
    plan("./plan.py", workdir=path_plan.parent)
