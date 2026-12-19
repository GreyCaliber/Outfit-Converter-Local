# Agent instructions

Read in order: [AGENT_HANDOFF.md](AGENT_HANDOFF.md) (current checkpoint) → [Readme.md](Readme.md) (`R1`–`R7` & mandatory invariants) → [execution plan](DV%20Outfit%20Converter%20-%20Agent%20Execution%20Plan.md). Prior runs live in [docs/WS5_EXPERIMENT_HISTORY.md](docs/WS5_EXPERIMENT_HISTORY.md).

- **Branch & safety:** Active WS5 branch is `solver` (historical docs/links also cite `ws5/solver-v2-prototype`). Retain H9b on `main`. No merge, production adoption, or golden re-record without owner approval.
- **Native tests & output style:** The owner runs native Windows/MO2 asset tests. Write verbose diagnostics to log/JSON files (`probe.json`, `screening.json`, `conversion.log`); keep console output to a **compact table or small summary block**. Never claim native or visual validation from synthetic/cached tests.
- **Experiment discipline:** One hypothesis per run. Preserve experiment history, existing morph definitions, fixed fields, and per-shape fallback. Keep changes small and reviewable with exact copy-paste PowerShell commands.

