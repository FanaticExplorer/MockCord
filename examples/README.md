# MockCord example

A small community bot and its test suite, showing how to drive several
interaction surfaces with MockCord.

- **`bot.py`**: the bot under test. `create_bot()` builds a `commands.Bot` with
  a message-event listener, a prefix command (`!ping`), a manual daily-reward
  cooldown (`!daily`), a persistent self-assign role panel (`!panel`), a
  permission-gated slash command (`/ban`), a slash command with an option
  (`/greet`), a deferred slash response and followup (`/report`), a modal
  (`/feedback`), and a button confirm flow (`/purge`).
- **`conftest.py`**: defines the async `mockcord_bot` fixture the pytest plugin
  picks up.
- **`test_bot.py`**: one test per feature, using the arrange, act, query style:
  arrange a world with builders, act as a user, and assert on what the bot did.

## Run it

From the MockCord checkout, with its development dependencies installed:

```bash
uv run pytest examples
```

Or, with the local package installed in your Python environment (`python -m pip install -e .` installs pytest, pytest-asyncio, and the other runtime dependencies):

```bash
python -m pytest examples
```

Run the `python -m pip install -e .` form from the MockCord checkout root (the folder containing MockCord's top-level `pyproject.toml`), not from inside `examples/`.

The verbose output lists each test and `PASSED`.

These are offline tests: no Discord token, network connection, or server is
needed. The tests use the bundled pytest plugin and its `mockcord_env` fixture,
so pytest-asyncio's automatic mode must be enabled. This coverage is included in
the repository's pytest configuration.

For more patterns, including selects, autocomplete, view timeouts, fault
injection, and DMs, see the [recipe cookbook](../docs/cookbook.md) and the
[documentation](../docs/index.md).

## Complete documentation scenarios

The `docs_scenarios/` folder is a second, self-contained project used by the
documentation's [complete example page](../docs/guides/example-scenarios.md).
It has its own bot factory, pytest configuration, fixture, six tests, and a
standalone script:

- **`bot.py`**: a notes bot with a button that opens a modal, an ephemeral
  response, a required slash option, a required role, an announcement command,
  and a 60-second cooldown.
- **`conftest.py`** and **`pyproject.toml`**: the bot fixture and pytest-asyncio
  settings needed to run the folder as its own project.
- **`test_scenarios.py`**: button-to-modal submit, ephemeral visibility, option
  validation, role denial, injected API failure diagnostics, and cooldown
  advance.
- **`run_scenarios.py`**: a no-pytest tour of the modal, private-status, and
  cooldown flows, using `asyncio.run` and `mockcord.run`. It asserts each
  response it prints.

From the MockCord checkout root:

```bash
python -m pytest examples/docs_scenarios
python examples/docs_scenarios/run_scenarios.py
```

To run from inside the sample folder in this repository, install the checkout
by path and use the folder's own pytest configuration:

```bash
cd examples/docs_scenarios
python -m pip install -e ../..
python -m pytest
python run_scenarios.py
```

The `-e ../..` command points at the MockCord checkout only while the folder is
still at `examples/docs_scenarios`. If you copy the folder elsewhere, install
MockCord with `python -m pip install -e "/path/to/mockcord-checkout"` instead.
Running `-e .` inside the sample folder would target the sample, not MockCord.
