---
name: mockcord
description: Write or troubleshoot offline tests for Pycord bots using MockCord. Use when a project uses MockCord to simulate Discord interactions, commands, permissions, or events.
---

# MockCord

MockCord runs Pycord bots against a simulated Discord environment without a token or network. Install the distribution with `pip install mockcord-pycord` and import it as `mockcord`.

Use the project's existing test style. For pytest, define a `mockcord_bot` fixture returning a fresh bot and use the `mockcord_env` fixture. For other async code, use `async with mockcord.run(bot) as env`. Create guilds, channels, and members with environment builders, then act through a member handle. Sync application commands before invoking them. Assert on responses or state, not assumptions about a real Discord server.

Consult the documentation for exact APIs and limitations before inventing methods:

- [Quickstart](https://mockcord.readthedocs.io/en/latest/quickstart/) for setup and first tests.
- [Task guides](https://mockcord.readthedocs.io/en/latest/guides/) for commands, interactions, components, permissions, and timing.
- [Errors and diagnostics](https://mockcord.readthedocs.io/en/latest/guides/diagnostics/) for captured exceptions, request records, and error injection. Reading `env.errors` acknowledges the inspected prefix; use error cursors for non-consuming inspection.
- [API reference](https://mockcord.readthedocs.io/en/latest/api/) and [parity matrix](https://mockcord.readthedocs.io/en/latest/parity-matrix/) for signatures and simulated behavior limits.

Run the relevant tests after changes. A passing simulation does not verify live Discord credentials, network behavior, or unmodeled API behavior.
