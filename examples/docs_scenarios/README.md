# Documentation scenarios: complete notes-bot project

This folder is a small, standalone Pycord project that the documentation uses
for copy-pastable, runnable examples. It contains:

- **`bot.py`**: the notes-bot factory with a button that opens a modal, an
  ephemeral status command, a required-option command, a role-checked command,
  an announcement command, and a prefix command with a 60-second cooldown.
- **`conftest.py`**: the `mockcord_bot` fixture that returns a fresh bot.
- **`pyproject.toml`**: pytest-asyncio settings for running this folder on its
  own; it contains no package definition and does not install MockCord.
- **`test_scenarios.py`**: six tests covering modal submit, ephemeral
  visibility, required-option validation, role denial, injected API failure
  diagnostics, and cooldown advance.
- **`run_scenarios.py`**: a no-pytest tour of the modal, private-status, and
  cooldown flows, using `asyncio.run` and `mockcord.run`. It asserts every
  response it prints; the six tests cover the remaining scenarios.

## Run from the MockCord checkout root

The checkout root is the folder that contains MockCord's top-level
`pyproject.toml`. Install MockCord there once, then run the project:

```bash
python -m pip install -e .
python -m pytest examples/docs_scenarios
```

The `-e .` install must be run from the MockCord checkout root. Do not run it
inside this folder.

Run the standalone script from the checkout root:

```bash
python examples/docs_scenarios/run_scenarios.py
```

## Run from this folder inside the MockCord checkout

If this folder is still at `examples/docs_scenarios` in the checkout, point pip
at the checkout instead of using `.`:

```bash
python -m pip install -e ../..
python -m pytest
python run_scenarios.py
```

The `-e ../..` form assumes this folder is still inside the MockCord checkout.
If you copied this folder elsewhere, install MockCord by its checkout path
instead:

```bash
python -m pip install -e "/path/to/mockcord-checkout"
python -m pytest
python run_scenarios.py
```

Replace `python` with the interpreter of the environment where you want the
tests to run. No Discord token, network connection, or test server is needed.

## Coverage

| Scenario | Test |
| --- | --- |
| A button opens a modal, submitting it returns an asserted response, and status reflects the saved note | `test_button_opens_modal_and_submit_returns_response` |
| An ephemeral response is visible to its invoker and not another member | `test_ephemeral_response_is_visible_to_invoker_but_not_another_member` |
| A missing required slash option raises the expected `OptionError` | `test_missing_required_slash_option_raises_option_error` |
| A required role denies one member and allows another | `test_moderator_role_is_required_for_moderator_note` |
| An injected Discord API failure is captured and inspectable | `test_injected_api_failure_is_captured_and_visible_in_diagnostics` |
| A 60-second cooldown blocks, then resets after virtual time advances | `test_cooldown_blocks_then_resets_after_sixty_seconds` |

The full walkthrough, including the source files and commands, is on the
[complete example page](../../docs/guides/example-scenarios.md). The bot stores
notes only in memory and is not a deployable bot. MockCord covers the Discord
side; unsupported routes and fields still raise `RouteNotImplemented` or
`UnsupportedField` as described in the
[parity matrix](../../docs/parity-matrix.md).
