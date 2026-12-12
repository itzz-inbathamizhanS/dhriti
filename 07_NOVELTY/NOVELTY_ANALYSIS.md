# DHṚTI Novelty Analysis (Updated Post-Experiment & Literature Audit)

## Confirmed Contributions Over Prior Work

1. **First End-to-End Quantum Fault Characterization -> Learned + Bio-Adaptive Operator Selection -> In-Place Repair Architecture:**
   - Unlike **QRep** (Mendiluze Usandizaga et al., 2026), which ranks suspect gates via Hellinger suspiciousness (*WHERE*) and enumerates only uniformly distributed gate additions/replacements (*HOW*), **DHṚTI** combines leave-one-gate-removal impact-gain SBFL (`delta_fidelity` + `|delta_fidelity|`) with a 32-dimensional observable feature vector and hybrid ML + biological pathway operator triage (`BioAdaptiveSelector`), covering 8 structural, continuous-parameter (`COBYLA`), control-target (`cx`/`ccx`), ordering, and classical-measurement repair operators.
   - Unlike **UnitAR** (Li et al., 2024) and **HornBro** (Tan et al., 2025), which rely on unitary matrix synthesis or stabilizer/SMT solvers restricted to small qubit counts or Clifford regimes, DHṚTI operates purely from projective measurement shot statistics and DAG topological slot indexing up to 10 qubits in synthetic experiments and 8 qubits (72 gates) on Bugs4Q.

2. **Biological Tripartite Triage Mitigates Out-of-Distribution Failure in ML Repair:**
   - A key empirical finding of this work (not claimed from speculation) is *why* hybrid biological priors are necessary alongside supervised ML: on real Bugs4Q programs containing fault classes absent from the 7-class synthetic gate-mutation dataset (`measurement_correction` in `id27`, `id31`), standalone Random Forest drops to **6/10 (60.0%)**, whereas `BioAdaptiveSelector` preserves feasibility-masked DNA-pathway priors (MMR/NER/BER/HR) and online clonal memory, lifting solve rate to **8/10 (80.0%)** in single-round mode and **9/10 (90.0%)** with bounded 4-round sequential refinement.

3. **Methodological Hygiene Against Benchmark Pitfalls:**
   - Identifies and eliminates circuit-ID data leakage across folds via `GroupKFold` (reducing inflated naive accuracy from ~94% pre-fix to honest 62.4%–64.9% Top-1 / 88.3%–90.6% Top-3 / 0.766–0.781 MRR across 479 non-equivalent mutants on 127 circuits).
   - Evaluates Leave-One-Family-Out zero-shot transfer and SBFL-predicted-location sensitivity, aligning with recent reproducibility warnings on Bugs4Q (Brahmbhatt et al., 2026).

## Honest Limitations and Boundary Conditions

- **Synthetic End-to-End Tie with QRep:** When candidate search budget is 60 evaluations across top-5 suspects, repair rate converges to 26/38 (68.4%) across both DHṚTI and QRep because SBFL Top-5 recall (54.5%) caps reachability; QRep uses fewer total oracle calls on synthetic suites (40.6 vs. 55.3) because it reuses Phase-1 deletion checks directly without separate localization/repair accounting.
- **Plausible vs. Semantic Patches:** As observed in classical APR and Bugs4Q (`id8`, `id25`, `id27`), single-initial-state projective oracles can be satisfied (`F >= 0.95`) by alternative edits such as deleting an inactive Toffoli or reversing classical readout permutations unless multi-input state ensembles are supplied.
- **Uncomputation Scalability:** Multi-qubit ancilla uncomputation (`Bugs4Q-id30`, 12 coordinated missing gates across two Grover iterations) lies beyond greedy local edit search (`F = 0.897`).
