# Project rules (bioinfo mode)

This project uses bioinfo mode (`bioinfo` plugin). Before any action: load the `bioinfo` skill and respect the phase recorded in `.bioinfo/state.json` (shown on every message).

- Enforced order: SPEC → PLAN → tests (RED) → code (GREEN) → verification → scientific review → reproducibility.
- No code before approved tests seen failing; never modify a test to make it pass.
- Input data is read-only; outputs go to `results/`.
- Every script has a page in `docs/dev/` (inputs, outputs, what it does, its tests); every choice is logged in `.bioinfo/DECISIONS.md`; every analysis ends with an HTML report in `reports/`.
- Project conventions: see `.bioinfo/SPEC.md` (section 5); statistical analysis plan: section 7, frozen by the SPEC approval.
- Environment: managed with uv in `.venv` (`bioinfo setup`); never install into the global or conda base environment.

<!-- Add project specifics here: reference paths, environment modules, Slurm partition, etc. -->
