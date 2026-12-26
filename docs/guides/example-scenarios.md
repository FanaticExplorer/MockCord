---
title: "Complete example: test a notes bot"
description: "Run a complete Pycord notes-bot project with MockCord: button and modal, ephemeral visibility, option validation, role denial, injected API failure, cooldown, and a standalone script."
---

# Complete example: test a notes bot

This page shows a whole runnable project kept in `examples/docs_scenarios/` in the MockCord source checkout. Every file below is shown in full. The test suite is split into anchored sections so each scenario links to the exact test; all sections are extracted from the same `test_scenarios.py`. Copy the files into one folder and run them as described below.

!!! note "Complete files are the exception"
    Most snippets in the task guides are context-dependent: they assume the bot commands discussed on that page exist. A snippet is only a complete project when the page says so. The files here, and the [Quickstart](../quickstart.md), are complete and runnable.

## Run the project

If you do not already have a Python environment, follow [Create a virtual environment](../installation.md#create-a-virtual-environment) and activate it.

From the folder containing the copied files, install MockCord and run the project:

```bash
pip install mockcord-pycord
python -m pytest
python run_scenarios.py
```

No Discord token, network connection, or test server is involved.

**Contributors running the copies in the MockCord repository** can install the checkout in editable mode instead. From the checkout root (the folder containing MockCord's top-level `pyproject.toml`):

```bash
pip install -e .
python -m pytest examples/docs_scenarios
python examples/docs_scenarios/run_scenarios.py
```

The editable install tracks that checkout. Do not run `pip install -e .` inside `examples/docs_scenarios`: that folder's `pyproject.toml` contains pytest settings only and is not the MockCord package definition.

## What the suite covers

| Scenario | Test | Related guide |
| --- | --- | --- |
| A button opens a modal, submitting it returns an asserted response, and status reflects the saved note | [`test_button_opens_modal_and_submit_returns_response`](#test-button-opens-modal-and-submit-returns-response) | [Components and modals](components.md#submitting-modals) |
| An ephemeral response is visible to its invoker and not another member | [`test_ephemeral_response_is_visible_to_invoker_but_not_another_member`](#test-ephemeral-response-is-visible-to-invoker-but-not-another-member) | [Ephemeral visibility](interactions.md#ephemeral-visibility) |
| A missing required slash option raises the expected `OptionError` | [`test_missing_required_slash_option_raises_option_error`](#test-missing-required-slash-option-raises-option-error) | [Validate options](testing-slash-commands.md#validate-options) |
| A required role denies one member and allows another | [`test_moderator_role_is_required_for_moderator_note`](#test-moderator-role-is-required-for-moderator-note) | [Client-side checks](permissions.md#client-side-checks) |
| An injected Discord API failure is captured and inspectable | [`test_injected_api_failure_is_captured_and_visible_in_diagnostics`](#test-injected-api-failure-is-captured-and-visible-in-diagnostics) | [Injecting API failures](diagnostics.md#injecting-api-failures) |
| A 60-second cooldown blocks, then resets after virtual time advances | [`test_cooldown_blocks_then_resets_after_sixty_seconds`](#test-cooldown-blocks-then-resets-after-sixty-seconds) | [What time control fires](time-control.md#what-it-fires) |

## The bot factory

`bot.py` defines the real Pycord commands and views. It does not connect at import time; the `__main__` branch is the production entry point, and tests call `create_bot()` instead.

```python title="examples/docs_scenarios/bot.py"
--8<-- "examples/docs_scenarios/bot.py"
```

The button on the notes panel uses a real `discord.ui.View`; its callback sends a real `discord.ui.Modal`. The modal callback stores the note and responds ephemerally. The `/moderator_note` command uses Pycord's `@commands.has_role` check and a local error handler, and `!claim` uses Pycord's real cooldown bucket.

## pytest configuration and fixture

`pyproject.toml` enables bare async tests for this folder when pytest runs from inside it. It contains pytest settings only; it is not the MockCord package definition and does not install MockCord. The source checkout's top-level pytest configuration already enables the same mode for the bundled copy.

```toml title="examples/docs_scenarios/pyproject.toml"
--8<-- "examples/docs_scenarios/pyproject.toml"
```

`conftest.py` supplies the `mockcord_bot` factory fixture. The bundled plugin's `mockcord_env` fixture starts a fresh environment and bot for each test.

```python title="examples/docs_scenarios/conftest.py"
--8<-- "examples/docs_scenarios/conftest.py"
```

## The test suite

Each test arranges a guild and members, acts through a MockCord actor, and asserts on responses, Discord state, or diagnostics. The table above links to each test below. The test module's shared imports come first, followed by the six tests.

```python title="examples/docs_scenarios/test_scenarios.py (imports)"
--8<-- "examples/docs_scenarios/test_scenarios.py:imports"
```

### Button opens a modal and submits a note {#test-button-opens-modal-and-submit-returns-response}

```python title="examples/docs_scenarios/test_scenarios.py"
--8<-- "examples/docs_scenarios/test_scenarios.py:test_button_opens_modal_and_submit_returns_response"
```

### Ephemeral response visibility {#test-ephemeral-response-is-visible-to-invoker-but-not-another-member}

```python title="examples/docs_scenarios/test_scenarios.py"
--8<-- "examples/docs_scenarios/test_scenarios.py:test_ephemeral_response_is_visible_to_invoker_but_not_another_member"
```

### Missing required slash option {#test-missing-required-slash-option-raises-option-error}

```python title="examples/docs_scenarios/test_scenarios.py"
--8<-- "examples/docs_scenarios/test_scenarios.py:test_missing_required_slash_option_raises_option_error"
```

### Required role denial {#test-moderator-role-is-required-for-moderator-note}

```python title="examples/docs_scenarios/test_scenarios.py"
--8<-- "examples/docs_scenarios/test_scenarios.py:test_moderator_role_is_required_for_moderator_note"
```

### Injected API failure {#test-injected-api-failure-is-captured-and-visible-in-diagnostics}

```python title="examples/docs_scenarios/test_scenarios.py"
--8<-- "examples/docs_scenarios/test_scenarios.py:test_injected_api_failure_is_captured_and_visible_in_diagnostics"
```

### Cooldown reset {#test-cooldown-blocks-then-resets-after-sixty-seconds}

```python title="examples/docs_scenarios/test_scenarios.py"
--8<-- "examples/docs_scenarios/test_scenarios.py:test_cooldown_blocks_then_resets_after_sixty_seconds"
```

The slash commands use Pycord's default command auto-sync during startup. If your bot sets `auto_sync_commands=False`, call `await mockcord_env.bot.sync_commands()` before invoking a slash command or keep the corresponding production startup sync.

The injected failure is deliberate. `assert_error` both asserts the captured failure and acknowledges the inspected prefix, so teardown does not report it again. The moderator and cooldown tests likewise acknowledge the handled errors they expect. See [Test failed — what now?](diagnostics.md#test-failed-what-now) for the acknowledgement rules.

## Standalone script

`run_scenarios.py` drives the modal, private-status, and cooldown flows without pytest. It uses `asyncio.run()` for the driver and `mockcord.run()` for an environment that starts the bot, settles its work, and shuts it down. Each printed response is asserted; the six tests above cover the remaining scenarios.

```python title="examples/docs_scenarios/run_scenarios.py"
--8<-- "examples/docs_scenarios/run_scenarios.py"
```

The script acknowledges the expected cooldown error before advancing the virtual clock. Without that acknowledgement, `mockcord.run()` raises the captured error when the block exits.

## Limits

- The notes dictionary lives in memory; this is a test fixture bot, not a deployable service.
- The injected API failure and all Discord behavior come from MockCord. No real HTTP request or gateway connection is made.
- The cooldown advances only on MockCord's virtual clock. Application code with its own wall-clock dependency needs an injected clock seam, as described in [Time control](time-control.md).
- Unsupported Discord routes and request fields are not silently accepted. They raise `RouteNotImplemented` or `UnsupportedField`; see the [parity matrix](../parity-matrix.md) and the [Pycord route inventory](pycord-route-inventory.md).

## Next

- [Task guides](index.md)
- [Quickstart](../quickstart.md)
- [Error diagnostics](diagnostics.md)
