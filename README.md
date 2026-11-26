# creature_dive

A creature-collecting game where every rule is an integer formula, every
random result comes from public dice, and every save is a log you can
replay and verify. Nothing can be bought, and nothing earned can be traded.

This repository holds the prototype engine, a text client for playing it,
and a simulator for tuning it.

- Design: [`docs/design-doc.md`](docs/design-doc.md)
- Build spec: [`docs/prototype-spec.md`](docs/prototype-spec.md)

## Commands

```
python -m pytest            # every test
python -m cli               # play a dive (saves to saves/<account>.json)
python -m sim --help        # the simulator; writes CSVs to sim_out/
python -m tests.make_vectors  # check the frozen golden vectors
```

Set up with `uv venv .venv && uv pip install --python .venv/bin/python pytest hypothesis`,
then activate `.venv` (or prefix commands with `.venv/bin/`).

- Rules: [`docs/prototype-spec.md`](docs/prototype-spec.md), including Appendix A (clarifications)
- Byte formats for ports: [`docs/engine-format.md`](docs/engine-format.md)
