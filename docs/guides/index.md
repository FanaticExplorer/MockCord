---
title: "Task guides"
description: "Find the MockCord guide for your task: first test, commands and interactions, guild features, time control, diagnostics, or API details."
---

# Task guides

Choose the task you are working on. Each guide uses the same environment, builders, actors, and queries described in [Core concepts](../concepts.md).

## Run a first test

- [Installation](../installation.md): requirements, installation, and pytest configuration.
- [Quickstart](../quickstart.md): a bot factory and two complete tests.
- [Complete example: a notes bot](example-scenarios.md): one runnable project with a modal, ephemeral visibility, option validation, role denial, injected API failure, cooldown, and a no-pytest script.
- [Test a Pycord bot with pytest](testing-pycord-bots.md): the full pytest workflow.
- [Test without a token or test server](test-without-token.md): the offline model and CI setup.

## Write tests for bot features

| Task | Guide |
| --- | --- |
| Test messages and prefix commands | [Messages and prefix commands](messages.md) |
| Test slash commands, context menus, autocomplete, and interaction responses | [Slash commands and interactions](testing-slash-commands.md) and [Interactions](interactions.md) |
| Test buttons, selects, modals, and persistent views | [Components and modals](components.md) |
| Check permissions, hierarchy, and channel access | [Permissions](permissions.md) |
| Test intent-dependent gateway behavior | [Intents](intents.md) |
| Test threads, reactions, and direct messages | [Threads, reactions, and DMs](threads-reactions-dms.md) |
| Test guild administration, voice, events, and auto-moderation | [Guild, voice, and extended features](moderation-and-guild.md) |
| Test SKUs, entitlements, and subscriptions | [SKUs, entitlements, and subscriptions](monetization.md) |
| Copy a test pattern | [Recipes by task](../cookbook.md#find-a-recipe-by-task) |

## Control the simulated world

- [Mocks vs. simulation](mocks-vs-simulation.md): when a simulator is a better fit than a mock.
- [Fixtures and configuration](fixtures.md): the plugin fixtures, the `mockcord` marker, and environment options.
- [Time control](time-control.md): the virtual clock, cooldowns, timeouts, and the initial UTC instant.
- [Pycord route inventory](pycord-route-inventory.md): routes and events that are not matched by an exact standalone handler.
- [Parity matrix](../parity-matrix.md): implemented behavior and known fidelity limits.

## Diagnose results

- [Test failed — what now?](diagnostics.md#test-failed-what-now): triage for bot errors, setup errors, failed assertions, and error acknowledgement.
- [Errors and diagnostics](diagnostics.md): captured errors, transcripts, HTTP records, assertions, fault injection, and failure sweeps.
- [Performance](../performance.md): benchmark and attribution tooling.

## Work with coding agents

- [Build and test Pycord bots with AI coding agents](ai-coding-agents.md): project instructions and a behavioral test loop.

## Look up APIs and internals

- [API reference](../api.md): public Python interfaces and generated signatures.
- [Architecture](../architecture.md): the transport seams and backend model.
- [Stability and versioning](../stability.md): supported surface and compatibility policy.
