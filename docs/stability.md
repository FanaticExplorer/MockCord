---
title: "Stability and versioning"
description: "What MockCord currently promises about its public API, supported Pycord and Python versions, and what is intentionally internal."
---

# Stability and versioning

MockCord is currently version **0.1.0**. This page describes the supported surface as it exists now and avoids promising compatibility that the project does not currently guarantee.

## Compatibility status

Before 1.0, MockCord does not promise semantic versioning, a deprecation window, or that every release preserves the public API. Incompatible changes may happen in a release when correctness or fidelity requires them. When the project adopts a formal compatibility policy, it will be documented here and in release notes.

The package does aim to keep the following distinctions stable in normal use:

- the public API is the top-level `mockcord` package surface;
- the bundled pytest plugin is part of the supported surface;
- the `Backend` and other internals are not.

## Supported Python and Pycord

MockCord requires Python **3.11 or newer** and supports Pycord **>=2.8.1,<2.9**. The project's CI covers Python 3.11 through 3.14 against the locked Pycord release.

A faithful fake must shadow a few Pycord internals, including view timeout tasks and parser entry points. MockCord verifies them at import through `mockcord._sdk_internals.verify()` and fails loudly with an `ImportError` naming what moved, rather than misbehaving later. The `<2.9` ceiling is deliberate: a new Pycord minor may move those internals, so the range widens only after a release has been tested.

Do not install `discord.py` alongside Pycord. Both provide the `discord` module.

## Public surface

The supported surface consists of the names in `mockcord.__all__` together with the documented pytest plugin options:

- entry through `run` and the resulting `Env`;
- `Env` options and lifecycle methods (`start_time`, `settle_timeout`, `strict_sync`, `check_errors`, `approved_intents`, `shard_count`);
- handles for the world (`GuildHandle`, `ChannelHandle`, `UserHandle`, `RoleHandle`, `WebhookHandle`) and `MemberActor` for user actions;
- `SKUHandle`, `EntitlementHandle`, `SubscriptionHandle`, and the environment's fixture methods for those resources;
- `Env.now()`, `Env.time_context()`, and the time-control options;
- result views `ResponseMessage` and `InteractionResult`;
- request records and error inspection through `HttpLogEntry`, `Env.http_requests`, `Env.transcript()`, `Env.errors`, and the error helpers;
- permission and fidelity tools: `explain_permissions`, `permission_checks`, `observed_permissions`, `degradations`, and `assert_no_degradations`;
- failure injection and scheduling calls `inject_error`, `inject_cdn_error`, `external_wait`, `settle`, and `advance_time`;
- the assertions `assert_responded`, `assert_sent`, `assert_message`, `assert_error`, and `assert_no_errors`;
- errors and parity signals `BackendError`, `SetupError`, `OptionError`, `RouteNotImplemented`, and `UnsupportedField`;
- the plugin's `mockcord_env` fixture, `mockcord_bot` contract, `mockcord` marker, and the `--mockcord-observed-permissions` and `--mockcord-sweep` switches.

Some environment attributes return live handles, while others return detached snapshots, and that difference is deliberate. A result handle reflects later state, but each read of a mutable payload yields a new copy. Reading `env.errors` acknowledges only the prefix captured at that moment. Tests rely on these semantics, so a saved snapshot is never expected to follow later changes.

## Intentionally internal

Any name or behavior outside that list is available without a compatibility promise and can change in a patch release:

- **`Backend`** and its methods, state dictionaries, and payload shapes. It remains importable for inspection, but reads carry no compatibility promise. Mutate indexed or derived state through backend operations rather than editing stored models or dictionaries.
- The **route table**, handler functions, and serializers under `mockcord.backend.serializers`.
- The **gateway payload shapes** MockCord emits and the drift checks in `mockcord.parity`.
- Every module with a leading underscore, including `mockcord._sdk_internals`, `mockcord._runtime`, and `mockcord._settlement`.
- Benchmark and evidence code under `scripts/` and `benchmarks/`, except where a page names a command as a supported reproduction step.

The exception classes are deliberately part of the public contract because tests often make assertions about them.

## Parity

MockCord deliberately fails loudly on behavior it does not implement:

- an unimplemented route raises `RouteNotImplemented`;
- an unrecognized request field raises `UnsupportedField`;
- a route or field that is known to be unsupported is not replaced with a silent success.

The [parity matrix](parity-matrix.md) lists implemented routes and modeled behavior. The [Pycord route inventory](guides/pycord-route-inventory.md) lists unrelated Pycord route literals that have no exact handler. Both are guarded by tests so they do not drift silently.

Parity is a moving target. A passing local test does not prove behavior against live Discord, and the evidence notes distinguish live observations, documented behavior, and simulator policies.

## API reference

The [API reference](api.md) renders signatures from the package and keeps its explanatory prose in this documentation. MockCord's source docstrings remain part of the codebase but are hidden from the public site, so wording on the site can be revised without editing production code. Update the page when a public signature changes.

## Tests and quality gates

The repository's normal checks include:

- the unit, integration, conformance, compatibility, and example suites;
- strict documentation build and discoverability checks;
- the parity route section and behavior-evidence table checks;
- the Pycord literal route inventory drift check;
- performance guards in the benchmark job.

These checks establish what the repository tests today. They do not certify every unrecorded Discord field or every simulated-human rule.

## Next

- [Parity matrix](parity-matrix.md)
- [Pycord route inventory](guides/pycord-route-inventory.md)
- [Architecture](architecture.md)
- [Performance](performance.md)
