# DHṚTI Experimental Results (Verified Run)

All experiments reported below were executed after resolving in-place DAG repair indexing, GroupKFold grouping by `circuit_id`, real Leave-One-Gate-Removal SBFL spectrum extraction (`impact_gain`), explicit classical measurement preservation, and OpenQASM 2.0 `LEGACY_CUSTOM_INSTRUCTIONS` parsing under Python 3.14.6 + Qiskit 2.5.2 (`StatevectorSampler`, 4096 shots). Raw outputs are archived in `experiments/results_kfold.json` and `experiments/bugs4q_results.json`.

## 1. Benchmark Corpus Summary (`experiments/dataset.json`)

- **Total faulty records:** 479 non-equivalent mutants (321 equivalent mutants filtered; 0 generation errors)
- **Unique base circuits:** 127 across 8 circuit families (`bell_ghz`: 91, `vqe_ansatz`: 86, `qaoa_like`: 69, `rotation`: 58, `superposition`: 49, `random_deep`: 46, `qft_like`: 41, `entangled_chain`: 39), spanning 3–10 qubits
- **Fault / Repair classes (7 synthetic classes):** `wrong_gate` / `gate_replacement` (94), `wrong_qubit` / `qubit_reassignment` (87), `missing_gate` / `gate_insertion` (82), `wrong_control` / `control_target_swap` (82), `extra_gate` / `gate_deletion` (53), `wrong_gate_order` / `gate_order_swap` (50), `wrong_parameter` / `parameter_modification` (31)
- **SBFL Localization Accuracy:** Top-1 = **18.8%** (`0.188`), Top-5 Recall = **54.5%** (`0.545`)
- **Group Split (`split_dataset`, zero `circuit_id` overlap):** Train = 328, Val = 65, Test = 86 (Stratified End-to-End sample = 38)

## 2. Leak-Free 5-Fold GroupKFold Operator Ranking

| Strategy | Top-1 Mean ± SD | Top-3 Mean ± SD | MRR Mean ± SD | Mean Rank |
|---|---|---|---|---|
| `random` | 0.086 ± 0.016 | 0.349 ± 0.056 | 0.308 ± 0.022 | 4.89 |
| `frequency` | 0.177 ± 0.014 | 0.534 ± 0.018 | 0.425 ± 0.015 | 3.74 |
| `bio_pathway_triage` | 0.261 ± 0.027 | 0.687 ± 0.026 | 0.507 ± 0.021 | 3.07 |
| `ml_mlp` | 0.355 ± 0.156 | 0.676 ± 0.165 | 0.565 ± 0.135 | 3.01 |
| `ml_logistic` | 0.478 ± 0.040 | 0.804 ± 0.025 | 0.663 ± 0.029 | 2.34 |
| `ml_random_forest` | 0.624 ± 0.046 | 0.889 ± 0.027 | 0.766 ± 0.029 | 1.85 |
| `dhriti_bio_adaptive` | 0.630 ± 0.042 | 0.883 ± 0.032 | 0.767 ± 0.025 | 1.86 |
| `ml_hist_gb` | 0.637 ± 0.032 | 0.896 ± 0.030 | 0.774 ± 0.021 | 1.79 |
| `ml_extra_trees` | **0.649 ± 0.033** | **0.906 ± 0.019** | **0.781 ± 0.021** | **1.77** |

## 3. Leave-One-Family-Out (LOFO) Zero-Shot Cross-Family Transfer

- Mean across 8 unseen algorithm families:
  - `ml_random_forest`: Top-1 range 0.385 (`bell_ghz`) to 0.612 (`superposition`); MRR range 0.598 to 0.772
  - `dhriti_bio_adaptive`: Top-1 range 0.385 (`bell_ghz`) to 0.571 (`superposition`); improves zero-shot Top-1 on `qft_like` (0.488 vs 0.463) and `random_deep` (0.457 vs 0.435) over base RF, while slightly trailing on simpler `superposition`/`vqe_ansatz`
- **SBFL-Top-1 Predicted-Location Sensitivity (5-Fold GroupKFold):** Evaluating strictly at SBFL's top-1 suspect gate rather than the oracle ground-truth gate yields RF Top-1 = 0.532 (MRR = 0.689) and BioAdaptive Top-1 = 0.493 (MRR = 0.649).

## 4. Held-Out End-to-End Repair Suite (`n = 38`, `max_repair_attempts = 60`)

| Strategy | Repaired | Mean Fidelity | Mean Cand. Eval | Mean Total Oracle Calls | Wall Time (s) |
|---|---|---|---|---|---|
| `random` | 25/38 (65.8%) | 0.897 | 26.7 | 57.3 | 0.30 |
| `frequency` | 25/38 (65.8%) | 0.896 | 25.5 | 54.6 | 0.28 |
| `bio_pathway_triage` | 26/38 (68.4%) | **0.911** | 24.2 | 55.3 | 0.28 |
| `ml_random_forest` | 26/38 (68.4%) | 0.909 | 23.9 | 55.0 | 0.31 |
| `dhriti_bio_adaptive` | 26/38 (68.4%) | 0.909 | 24.2 | 55.3 | 0.32 |
| `qrep_baseline` | 26/38 (68.4%) | 0.892 | **20.8** | **40.6** | 0.44 |

**Honest Interpretation:** When candidate budgets (`<= 60` evaluations) are large enough to search across top-5 suspect locations, repair ceiling is bottlenecked primarily by SBFL Top-5 recall (`54.5%` on the full corpus) rather than operator-ranking accuracy. Learned selection reduces candidate evaluations compared to `random` (`23.9` vs `26.7`) and repairs 1/1 `wrong_parameter` plus 8/8 `wrong_control` faults, whereas `QRep` fails `wrong_parameter` (0/1) and 2/8 `wrong_control` while achieving lower total oracle calls (`40.6`) by skipping duplicate deletion re-checks during Phase 1 screening.

## 5. Real-World Bugs4Q Validation (`n = 10` Quantum Circuit / Measurement Bugs out of 42 Total Entries)

- **32/42 entries excluded** as Qiskit API/syntax migrations, runtime exceptions, diagram drawing, or configuration errors.
- **10/42 circuit/measurement bugs evaluated** (`id8, id17, id25, id26, id27, id29, id30, id31, id34, id39`):
  - `qrep_baseline`: **4/10 (40.0%)**, Mean Fidelity = 0.681, Mean Oracle Calls = 47.8 (fails measurement bugs `id17`, `id31` and parameterized/multi-edit `id27`, `id29`, `id30`, `id39`)
  - `frequency` & `ml_random_forest`: **6/10 (60.0%)**, Mean Fidelity = 0.802 (fail out-of-distribution `measurement_correction` bugs `id27`, `id31` because synthetic training had 0 measurement labels)
  - `bio_pathway_triage`: **8/10 (80.0%)**, Mean Fidelity = 0.916, Mean Oracle Calls = 49.5
  - `dhriti_bio_adaptive` (1 round): **8/10 (80.0%)**, Mean Fidelity = 0.916, Mean Oracle Calls = **48.6** (fusing biological pathway priors rescues unseen OOD measurement defects!)
  - `dhriti_iterative_4round`: **9/10 (90.0%)**, Mean Fidelity = **0.983**, Mean Oracle Calls = 99.5 (additionally solves 4-gate missing Hadamard layer `Bugs4Q-id39` to `F = 1.000`; only 72-gate 8-qubit Grover `Bugs4Q-id30` requiring 12 coordinated uncomputation gates stops at `F = 0.897`)
