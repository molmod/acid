#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 ACID Contributors <https://doi.org/10.5281/zenodo.15722902>
# SPDX-License-Identifier: CC-BY-SA-4.0 OR LGPL-3.0-or-later

import os

from stepup.core.api import loadns, run, static
from stepup.data.api import make_inventory, sync_zenodo

# Zip the repo, as configured in .gitattributes.
static("../.gitattributes")
run(
    "git archive --format=zip --output 3_zenodo/main.zip HEAD",
    inp=".gitattributes",
    out="3_zenodo/main.zip",
    workdir="../",
    recheck=True,
)

# Make an inventory of the files to be uploaded with their MD5 hashes
used_settings = loadns("../1_dataset/output/settings.json")
archive_paths = [
    "../1_dataset/overview.pdf",
    "../2_validation/validation.pdf",
    "../1_dataset/output/codec.zip",
    "../1_dataset/output/kernels.csv",
    "../1_dataset/output/settings.json",
    *[f"../1_dataset/output/{kernel}.zip" for kernel in used_settings.kernels],
    "main.zip",
    *static("../LICENSES/*.txt"),
]
make_inventory("sync_zenodo_inventory.jsonl", paths=archive_paths)

# Perform the upload if the token is set and the configuration is the official one.
official_settings = loadns("../1_dataset/settings.json")
static("zenodo_description.md", "sync_zenodo.yaml")
if official_settings == used_settings:
    # Only schedule the sync step with official settings.
    # This guarantees that, even if plan.py is skipped upon restarting the workflow,
    # no results derived from local settings are accidentally uploaded.
    sync_zenodo("sync_zenodo.yaml", "zenodo_description.md", "sync_zenodo_inventory.jsonl")
elif "STEPUP_DATA_ZENODO_TOKEN" in os.environ:
    raise RuntimeError("Refusing to upload data generated with local settings.")
