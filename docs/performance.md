---
title: "Performance"
description: "Measure complete MockCord operations, understand setup and teardown costs, and compare changes without overstating what benchmarks prove."
---

# Performance

MockCord runs offline. REST requests route in memory and gateway payloads enter real Pycord parsers. There is no Discord socket, token, network retry, or backoff. That removes network latency; it does not make every complete bot operation a constant-time dictionary lookup.

## Measure the operation the test performs

A complete actor call pays for bot callbacks and settlement. A benchmark that calls a REST route directly leaves that cost out. Fetching the whole history requires building every requested message; `last_message` should only find and build the last visible message.

The benchmark suite covers synchronous send, edit, and history dispatch, plus full empty `Env` setup and teardown. Send, edit, and history samples use a newly reconstructed world for every measured round, so fixture setup is excluded. History starts with 200 messages and requests the newest 50.

The simulation benchmarks also include:

- a human-command to bot-reply journey;
- local TCP I/O beside six live Views;
- callback bursts beside parked timers;
- repeated settlement of live Views;
- staggered virtual callbacks.

Each fresh-world scenario includes setup, completed outputs, and shutdown. The I/O, callback-burst, and repeated-settlement scenarios are stress and scaling evidence, not claims about typical usage. Do not compare their scope with bare dispatch.

```bash
uv run --extra bench pytest benchmarks --benchmark-only
uv run --extra bench pytest benchmarks --benchmark-json=benchmark.json
```

The JSON invocation also includes the repository's catastrophe and scaling guards, and CI stores the JSON as a trend artifact. Timings move with Python and Pycord versions, hardware, fixture sizes, and the work the bot performs; no fixed startup or actor-call ceiling is guaranteed.

## Compare changes honestly

- Hold the reference source and dependency set fixed, and verify each worker's import path, especially for editable installs.
- Use seeded worlds that are equivalent and reach the same output. Restore mutable fixtures between samples so messages do not accumulate silently.
- Time cold import, setup, steady work, and teardown as separate phases, with focused probes and end-to-end scenarios.
- Use `perf_counter()` for wall-clock latency and `process_time()` for process CPU, and keep them apart; SDK monotonic clocks can be virtualized.
- Interleave reference and candidate batches on a single host, keep raw samples, and report uncertainty; noise on shared runners makes small differences meaningless.
- Profile in a separate run. `cProfile` totals overlap nested calls, and its overhead distorts loops; do not sum nested entries or describe instrumented numbers as unprofiled speedups. Allocation profiles belong in their own run.
- Exercise small worlds, writes, deletion and cancellation churn, and retained memory, not just read-heavy cases with large data.

The attribution script compares fresh processes in randomized forward and reverse order, covering plain and rich sends, edits, reply chains, parked listeners with callbacks, and exact searches through signed cursors. Point it at frozen source directories that contain `src/mockcord`; output paths must not already exist:

```bash
uv run python benchmarks/simulation_attribution.py \
  --original /absolute/original-source \
  --before /absolute/pre-repair-source \
  --output /absolute/new-evidence-directory
```

## What remains real work

Settlement joins runnable bot-owned work and real executor completion. Timeout values are ceilings, not fixed sleeps. Reducing them can change which work is joined or fail an operation rather than reducing CPU cost.

Declared external waits and recognized SDK waits retain virtual-time behavior. Wait classification, callback execution, executor handoff, message serialization, permission evaluation, and SDK parsing remain real work even when no network is involved.

The benchmark guards in `benchmarks/test_perf_guards.py` use a generous absolute budget and compare send latency in 100-message and 10,000-message channels. They are catastrophe guards, not proof that timer settlement, projections, memory use, or every end-to-end operation is fast. Behavioral and conformance checks must pass alongside performance evidence.

## Next

- [Architecture](architecture.md)
- [Parity matrix](parity-matrix.md)
- [Error diagnostics](guides/diagnostics.md)
