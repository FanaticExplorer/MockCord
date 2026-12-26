# Changelog

## Unreleased

### Added

- Simulate messages from external bot members and webhooks, including modern interaction metadata and optional legacy interaction details. These fixture messages are delivered through the simulated gateway.
- Use `env.inject_cdn_error()` to simulate attachment download failures independently of REST API errors.

### Fixed

- Preserve pytest's async fixture context when using `mockcord.run()` across a fixture's `yield` with pytest-asyncio 0.25 or newer. The manual lifecycle remains available for pytest-asyncio 0.24.

### Documentation

- Clarified how short bot sleeps can finish during real-time settlement and how to control a wait in tests.
- Documented external-message fixtures, CDN error injection, and their limitations.

## 0.1.0

- Initial PyPI release of MockCord, an offline testing library for Pycord bots.
