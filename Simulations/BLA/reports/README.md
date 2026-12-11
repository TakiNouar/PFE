# BLA Reports

| File | Content |
|------|---------|
| [00_clean_restart_policy.md](00_clean_restart_policy.md) | Clean restart: the next run is **Run 1**; what is kept from the archive and what is not |
| [01_research_dossier_review_and_fixes.md](01_research_dossier_review_and_fixes.md) | Review of the BLA dossier + architecture; remaining work before coding Run 1 |
| [02_cell_type_taxonomy_citation_check.md](02_cell_type_taxonomy_citation_check.md) | Per-row citations for the interneuron taxonomy |
| [03_paper_batch_2026_applied.md](03_paper_batch_2026_applied.md) | Where the 2026 paper batch was applied in the dossier |
| [04_run1_redesign_oct2026.md](04_run1_redesign_oct2026.md) | Why Run 1 was redesigned (1,000 cells, Feng's files unchanged, in-degree wiring, rat-rate gates), option D, Block A results and how the main-level cell was chosen |
| [06_engine_benchmark_oct2026.md](06_engine_benchmark_oct2026.md) | Simplified-model engine benchmark: GPU (GeNN) real time up to ~70,000 neurons, CPU (Brian2) ~2,000 per core; laptop toolchain notes |
| [07_blockB_reference_oct2026.md](07_blockB_reference_oct2026.md) | Block B: Feng's 200-cell network at rest and under ×2/×4/×8 threat, the reference for the simplified model; FSI 35 Hz and depolarization block (U30) |
| [08_simplified_cells_synapses_oct2026.md](08_simplified_cells_synapses_oct2026.md) | Simplified model: synapses (gate S2 passed) and cells (gate S1 passed with 2 approved exceptions), how the cell model was arrived at |
| [05_status_and_next_steps.md](05_status_and_next_steps.md) | **Start here:** current status, decisions in force, next steps, commands, key numbers |
| [test_run_1/](test_run_1/) | **Archive** of the failed first campaign (historically Runs 1–5) — lessons and anti-patterns only |

Clean Run 1 reports will go in a new `run_1/` folder next to `test_run_1/`.

Build spec: `../Research/architecture/`. Open items: `Research/reports/open_uncertainties.md`.
