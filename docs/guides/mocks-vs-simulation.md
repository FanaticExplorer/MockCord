---
title: "Mocking Pycord vs simulating Discord"
description: "Choose between AsyncMock unit tests, MockCord integration tests, and a real Discord test server, and understand which bugs each one can catch."
---

# Mocking Pycord vs simulating Discord

Choose the tool by where the risk is. Faking an application-owned service is cheap and stable. Faking Pycord's dispatch or Discord's rules usually produces a test that agrees with its own assumptions.

## Direct answer

An `AsyncMock` test can show that a callback reached a method. A MockCord test asks a different question: did a user action travel through the real Pycord client and leave the simulated Discord in a valid state?

```python
# Mock test: verifies one call
ctx.send = AsyncMock()
await ping.callback(ctx)
ctx.send.assert_awaited_once_with("Pong!")
```

```python
# MockCord test: verifies observable behavior
await alice.send(channel, "!ping")
assert channel.last_message.content == "Pong!"
```

Along the way, the second test resolves the prefix, runs checks and converters, dispatches the command, serializes the REST request, parses gateway events, notifies listeners, and refreshes the cache.

## Comparison

| Capability | Direct mocks | MockCord | Real Discord server |
| --- | --- | --- | --- |
| Runs offline | Yes | Yes | No |
| Needs a token | No | No | Yes |
| Uses real Pycord dispatch | Usually no | Yes | Yes |
| Computes permissions and hierarchy | You program the mock | Yes | Yes |
| Tests interactions and component state | You program the mock | Yes | Yes |
| Deterministic and fast | Yes | Yes | No |
| Proves deployed credentials work | No | No | Yes |
| Subject to rate limits | No | No | Yes |
| Tests another Discord API version or a real client | Only if mocked | No | Yes |

## Use direct mocks for isolated code

Reach for a mock when the command talks to a seam your application owns:

```python
weather.current.return_value = Forecast(temperature=18)
await service.render_forecast("London")
weather.current.assert_awaited_once_with("London")
```

That boundary belongs to you, so assertions about it remain meaningful as the application changes. Keep the fake there instead of reproducing Pycord's internals.

## Use MockCord for Discord behavior

A simulator earns its keep when the suspected failure sits in one of these places:

- command registration or dispatch;
- argument conversion;
- checks and cooldowns;
- permission resolution;
- interaction acknowledgement;
- gateway event handling;
- Pycord cache state;
- the state behind buttons, selects, and modals;
- error handlers.

Building those paths by hand means writing a second implementation of Pycord and Discord inside the test. That implementation can pass because it shares the bot author's assumptions, not because Discord would behave the same way.

## Keep a small deployment check when needed

A live application still has a narrow job: checking that credentials work, that commands actually register, and that server-side behavior outside the [parity matrix](../parity-matrix.md) matches expectations. Avoid making a live guild the routine integration-test environment.

## Recommended test shape

1. Put pure business rules in unit tests.
2. Mock integrations at their interface when the application owns them.
3. Let MockCord exercise the Discord-facing path.
4. Use a tiny live smoke test only when deployment is itself what needs checking.

## Continue

- [Test a Pycord bot with pytest](testing-pycord-bots.md)
- [Test without a token](test-without-token.md)
- [Core concepts](../concepts.md)
- [Parity matrix](../parity-matrix.md)
