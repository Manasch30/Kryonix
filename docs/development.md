# Cryonix Development Guide

## Testing

Run unit and integration test suites:

```bash
PYTHONPATH=src pytest -v
```

## Adding New Providers

All providers adhere to the runtime checkable protocols in `src/cryonix/providers/base.py`:
- `LLMProvider`
- `SearchProvider`
- `SourceFetchProvider`

In Phase 1 Milestone 1, `MockLLMProvider`, `MockSearchProvider`, and `MockSourceFetchProvider` supply zero-token deterministic data for offline development.
