---
title: "Installation"
description: "Install MockCord, configure pytest async tests, and use the bundled pytest plugin or the direct mockcord.run API."
---

# Installation

## Requirements

| Requirement | Version |
| --- | --- |
| Python | 3.11 or newer |
| Pycord | >=2.8.1,<2.9 |
| Sorted Containers | >=2.4,<3 (installed as a dependency) |
| Test tooling | pytest >=8 and pytest-asyncio >=0.24 (installed as dependencies) |

The project's CI covers Python 3.11 through 3.14 against the locked Pycord release. Do not install `discord.py` alongside Pycord in the same environment: both provide the `discord` package.

The distribution name is `mockcord-pycord`, and the import name is `mockcord`.

## Create a virtual environment

If your project does not already use a Python environment, create and activate one at the project root before installing.

Windows (PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

macOS or Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Use Python 3.11 or newer for the environment. The active environment supplies the `python` used by the install and pytest commands on this page. Run `deactivate` to leave it.

## Install MockCord

From the root of your bot project, install the package into the Python environment your tests use:

```bash
pip install mockcord-pycord
```

The default install includes pytest and pytest-asyncio, so the bundled pytest plugin works without an extra.

## Install from source (for contributors) {#install-from-source}

If you are working on MockCord itself or testing an unreleased change, install the source checkout instead of the published package. This is the contributor path, not the normal install for a bot project. From the checkout root (the folder containing MockCord's top-level `pyproject.toml`):

```bash
pip install -e .
```

An editable install tracks the checkout, so local edits take effect without reinstalling. To install that checkout into another project's environment, point pip at its path:

```bash
pip install -e "/path/to/mockcord-checkout"
```

If you use [uv](https://docs.astral.sh/uv/) inside the MockCord checkout, the equivalent setup is:

```bash
uv sync
```

The existing `pytest` extra remains as an empty alias, so older commands that use `.[pytest]` or `--extra pytest` continue to work. MockCord keeps its direct `mockcord.run(...)` async context manager as well; the pytest plugin is a supported entry point, not the only way to drive an environment.

## Configure pytest

The bundled plugin supplies `mockcord_env` once pytest-asyncio is installed and configured. It expects you to define `mockcord_bot` in your test project; if that fixture is missing, pytest reports a usage error naming what to add. Tell pytest to run async tests without decorating every one:

```toml
# pyproject.toml
[tool.pytest.ini_options]
asyncio_mode = "auto"
asyncio_default_fixture_loop_scope = "function"
```

If your project keeps pytest configuration elsewhere, put the same option in that configuration. The option is a pytest-asyncio setting, not something MockCord can set for your project.

## Verify the environment

```bash
python -c "import discord, mockcord; print(discord.__title__, discord.__version__); print(mockcord.__version__)"
```

The output should identify Pycord, a supported Pycord version, and the MockCord version. An editable source checkout without installed package metadata can report `0.0.0+unknown`.

At import time MockCord verifies the Pycord release and the private interfaces it relies on. A mismatch raises an error naming the problem instead of letting tests fail later in a confusing way.

## Extras

| Extra | Adds |
| --- | --- |
| `pytest` | Backward-compatible empty alias; pytest and pytest-asyncio are default dependencies |
| `dev` | coverage, Hypothesis, Ruff, Pyright, pre-commit, and the benchmark dependency |
| `docs` | Zensical, mkdocstrings, and MkDocs Material for extensions and the MkDocs fallback |
| `bench` | pytest-benchmark |

For example, from a source checkout, `pip install -e ".[dev]"` prepares the full development environment.

## Next

- [Quickstart](quickstart.md): define a bot factory and write the first test.
- [Fixtures and configuration](guides/fixtures.md): plugin fixtures, markers, and run options.
