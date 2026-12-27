# Agent instructions

Read in order: [AGENT_HANDOFF.md](AGENT_HANDOFF.md) → [Readme.md](Readme.md) (`R1`–`R7`, invariants) → [execution plan](DV%20Outfit%20Converter%20-%20Agent%20Execution%20Plan.md).

- **Token budget:** Do **not** read `docs/WS5_EXPERIMENT_HISTORY.md`, `docs/WS5_RETARGETING_PLAN.md`, or `docs/archive/DV_Outfit_Converter_Architecture_Analysis.md` in full. `grep` for headings/IDs or read only the targeted window (active decision: tail of `docs/WS5_RETARGETING_PLAN.md`).
- **Branch & safety:** Active WS5 branch `ws5/solver-v2-prototype` *(historically `solver`)*. Retain **H9b** on `main` and **Judge 1.4** frozen. No merge, production adoption, or golden re-record without owner approval.
- **Native tests & output:** Owner runs Windows/MO2 asset tests. Write verbose diagnostics to files (`probe.json`, `screening.json`, `conversion.log`); keep console output compact. Never claim native or visual validation from synthetic/cached tests.
- **Experiment discipline:** One hypothesis per run. Preserve experiment history, existing morphs, fixed fields, and per-shape fallback. Keep changes small and reviewable with exact copy-paste PowerShell commands.
