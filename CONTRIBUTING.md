<!--
SPDX-FileCopyrightText: 2026 ACID Contributors <https://doi.org/10.5281/zenodo.15722902>
SPDX-License-Identifier: CC-BY-SA-4.0
-->

# Contributor Guide

The instructions in [`README.md`](README.md) show how to reproduce the full ACID dataset.
This document assumes that you already have set up a software environment as explained there,
and only provides additional information for the development of ACID.

## How to Work With This Git Repository

Follow these guidelines to make clean commits to this repository:

1. Set up the software environment as explained in [`README.md`](README.md).
   It includes [pre-commit](https://pre-commit.com/).
1. Install the pre-commit hook by running `pre-commit install` in the root directory of this repository.
1. Update the file `CHANGELOG.md` to describe changes.
   If you make changes to the `acidic/` package, update its `CHANGELOG.md` instead,
   and if those changes affect the generated dataset, also update the top-level `CHANGELOG.md`.
1. Use `git commit` as you normally would.

With the environment activated, the unit tests in `acidic/tests/` can be run with `pytest`
in the root directory of this repository.

## How to Work With a Lighter Version of the Dataset

For development and testing, e.g. on a laptop,
it can be convenient to generate a lighter version of the dataset.
To facilitate such local development, you can create a file `local-settings.json`
in the top-level directory, next to `settings.json`.
Unlike `settings.json`, which is part of the Git repository, `local-settings.json` is ignored by Git.
If `local-settings.json` is present,
the top-level `plan.py` copies it to `1_dataset/output/settings.json`,
instead of using the official `settings.json`.

The consistency between `settings.json` and `1_dataset/output/settings.json`
is used throughout the repository to check if the settings match the official ones.
The PDFs will contain a warning in the footer when using local settings,
and the workflow fails with an error if the `STEPUP_DATA_ZENODO_TOKEN` is set.

For example, with the following settings, the workflow takes a few minutes to complete.
The `kernels` are copied unchanged from `settings.json`,
while `nseqs`, `nsteps` and `nseed` are reduced:

```json
{
  "kernels": [
    "exp1p",
    "exp1w",
    "exp2",
    "sho1pcrit",
    "sho1punder",
    "sho1wcrit",
    "sho1wunder",
    "sho2crit",
    "sho2under",
    "pow1p",
    "pow1exp",
    "pow1sho"
  ],
  "nseqs": [
    1,
    4,
    16,
    64
  ],
  "nsteps": [
    256,
    1024
  ],
  "nseed": 8
}
```

This covers the same code paths as the full set and should run without errors.
Of course, the resulting data are statistically much weaker.

If you make further modifications to the local settings,
note that the workflows require the following to work properly:

- (At most) 12 kernels can be used.
- `nseed` must be strictly positive.
- The usage script `example_usage.py` is tested as part of the validation workflow.
  It expects data for kernel `exp1w` with `nstep=1024` and `nseq=64`,
  so these must be included.
- Some figures reference `nsteps[1]` and `nseqs[-1]`.

## How to Update the Software Environment

The environment is managed with [uv](https://docs.astral.sh/uv/).
After activating the environment, the following commands are useful:

```bash
uv add somepackage     # Add a new package to the environment
uv remove somepackage  # Remove a package from the environment
uv lock --upgrade      # Upgrade all packages to their latest versions
uv sync --locked       # Make the environment match uv.lock, e.g. after a git pull
```

The first three commands update `pyproject.toml` and/or `uv.lock`.
The pre-commit hook regenerates `pylock.toml` from `uv.lock`.
Commit these files to Git, so that others get exactly the same package versions.
The supported platforms are listed under `required-environments` in `pyproject.toml`,
so that `uv lock` only selects package versions with wheels for all of them.

The Python, uv and Typst versions are set at the beginning of `setup.sh`:

- To change the Python version, update `PYTHON_VERSION` in `setup.sh`.
  For a new minor version (e.g. 3.15), also update `requires-python` in `pyproject.toml`
  and run `uv lock`.
  Then remove `.venv` and run `setup.sh` again.
- To upgrade uv, change `UV_VERSION` and the `UV_SHA256` checksums of both platforms in `setup.sh`,
  and the `rev` of `uv-pre-commit` in `.pre-commit-config.yaml`.
  Then run `setup.sh` again.
  The SHA256 checksums are listed in `uv-x86_64-unknown-linux-musl.tar.gz.sha256`
  and `uv-aarch64-apple-darwin.tar.gz.sha256`
  on the [uv releases page](https://github.com/astral-sh/uv/releases).
- To upgrade Typst, change `TYPST_VERSION` and the `TYPST_SHA256` checksums of both platforms
  in `setup.sh` and run it again.
  The SHA256 checksums are listed next to `typst-x86_64-unknown-linux-musl.tar.xz`
  and `typst-aarch64-apple-darwin.tar.xz`
  on the [Typst releases page](https://github.com/typst/typst/releases).

All documents and figures use only the fonts that come with Typst and Matplotlib,
so no fonts need to be installed on the system.
For Typst, this is enforced by `TYPST_IGNORE_SYSTEM_FONTS` in the activated environment.

## How to Make a New Release

After having updated actual contents of the dataset, the following steps are needed
to make a new release on GitHub and Zenodo:

- Update `CHANGELOG.md` with a new version section.
  Double check the changes since the last release.

- Increment the version number in `3_zenodo/sync_zenodo.yaml` and `pyproject.toml`,
  and run `uv lock` to update `uv.lock` accordingly.

- Create a
  [personal access token on zenodo.org](https://zenodo.org/account/settings/applications/)
  with scopes `deposit:write` and `deposit:actions`.
  Store it in `~/.zenodo-token` and make it readable only by you:

  ```bash
  chmod 600 ~/.zenodo-token
  ```

- Upload a draft release to Zenodo by running the workflow with the token:

  ```bash
  sbatch job.sh ~/.zenodo-token
  ```

- Visit the draft dataset page on [Zenodo](https://zenodo.org/).
  The files and metadata will already be present due to the previous step.
  Request the DOI for the new draft and add this information to `CHANGELOG.md`.

- Commit all changes to Git and run `git tag` with the new version number.

- Rerun the workflow to ensure that the frontmatter of `overview.pdf` and `validation.pdf`
  is updated with the final Git hash:

  ```bash
  sbatch job.sh ~/.zenodo-token
  ```

  This also uploads the updated PDFs to Zenodo.

- Log in to [Zenodo](https://zenodo.org/), go to your draft release,
  check that all files have been uploaded correctly, and publish the release.

- Push your commits and tags to GitHub.

- If you do not expect to upload another version in the near future,
  it is recommended to remove `~/.zenodo-token`.
