"""Faithful baseline implementation of QRep (Mendiluze Usandizaga et al., 2026).

Implements Algorithm 1 from 'Quantum Circuit Repair by Gate Prioritisation':
- Fitness metric based on test pass/fail indicator + Hellinger distance
- Gate-removal localization loop updating suspiciousness scores sus(g)
- Uniformly distributed add/replace patches over circuit gates
- Iterative search pruning least-suspicious gates by (1 - i / I)
"""

from __future__ import annotations

import time
from typing import Optional

from qiskit.circuit import QuantumCircuit

from dhriti.core.circuit_ir import CircuitIR
from dhriti.core.circuit_ops import SINGLE_QUBIT_FIXED_GATES, TWO_QUBIT_FIXED_GATES
from dhriti.core.config import DhritiConfig
from dhriti.core.fault import RepairCandidate, RepairOperator, RepairOutcome
from dhriti.detection.oracle import TestOracle
from dhriti.parser.qiskit_parser import parse_circuit
from dhriti.repair.generator import PipelineRepairResult, _circuit_signature
from dhriti.repair.operators import apply_repair


def _fitness(oracle_res, fidelity_threshold: float) -> float:
    """QRep Eq. (1): fit(C) = #tc_fail + H(tc) (single aggregated test)."""
    tc_fail = 0.0 if oracle_res.fidelity >= fidelity_threshold else 1.0
    return tc_fail + oracle_res.hellinger_distance


def run_qrep_baseline(
    circuit: QuantumCircuit,
    expected_distribution: dict[str, float],
    config: Optional[DhritiConfig] = None,
    n_iterations: int = 3,
    max_oracle_budget: Optional[int] = None,
) -> PipelineRepairResult:
    """Run QRep-style iterative gate-prioritized circuit repair."""
    t0 = time.perf_counter()
    cfg = config or DhritiConfig()
    oracle = TestOracle(config=cfg)
    budget = max_oracle_budget if max_oracle_budget is not None else cfg.max_repair_attempts

    ir = parse_circuit(circuit)
    n_gates = len(ir.gate_list)
    if n_gates == 0:
        return PipelineRepairResult(
            repaired=False,
            best_outcome=None,
            best_circuit=None,
            best_features=None,
            candidates_evaluated=0,
            localization_oracle_calls=0,
            repair_oracle_calls=0,
            total_oracle_calls=0,
            wall_time_seconds=time.perf_counter() - t0,
        )

    init_res = oracle.compare(circuit, expected_distribution)
    init_fit = _fitness(init_res, cfg.fidelity_threshold)
    sus: dict[int, float] = {idx: 0.0 for idx in range(n_gates)}
    best_outcome: Optional[RepairOutcome] = None
    best_circuit: Optional[QuantumCircuit] = None

    # Phase 1: Fault localization via single-gate removal (Algorithm 1 lines 2-8)
    for idx in range(n_gates):
        cand = RepairCandidate(operator=RepairOperator.GATE_DELETION, target_gate_index=idx)
        mutant = apply_repair(circuit, ir, cand)
        if mutant is None:
            continue
        res = oracle.compare(mutant, expected_distribution)
        fit_mut = _fitness(res, cfg.fidelity_threshold)
        sus[idx] += (init_fit - fit_mut)
        passes = res.fidelity >= cfg.fidelity_threshold
        outcome = RepairOutcome(
            candidate=cand,
            success=passes,
            fidelity=res.fidelity,
            distribution_similarity=1.0 - res.kl_divergence,
            compilation_success=True,
            execution_success=True,
            passes_tests=passes,
        )
        if best_outcome is None or outcome.fidelity > best_outcome.fidelity:
            best_outcome = outcome
            best_circuit = mutant
        if passes:
            calls = oracle.oracle_calls
            return PipelineRepairResult(
                repaired=True,
                best_outcome=outcome,
                best_circuit=mutant,
                best_features=None,
                candidates_evaluated=1,
                localization_oracle_calls=calls,
                repair_oracle_calls=0,
                total_oracle_calls=calls,
                wall_time_seconds=time.perf_counter() - t0,
            )

    loc_calls = oracle.oracle_calls

    # Phase 2: Uniformly distributed add & replace patches across gates (Sect. III-B)
    per_gate_patches: dict[int, list[RepairCandidate]] = {idx: [] for idx in range(n_gates)}
    for idx, g in enumerate(ir.gate_list):
        if g.num_qubits == 1:
            for rep in SINGLE_QUBIT_FIXED_GATES:
                if rep != g.name:
                    per_gate_patches[idx].append(
                        RepairCandidate(
                            operator=RepairOperator.GATE_REPLACEMENT,
                            target_gate_index=idx,
                            details={"replacement_gate": rep},
                        )
                    )
        elif g.num_qubits == 2:
            for rep in TWO_QUBIT_FIXED_GATES:
                if rep != g.name:
                    per_gate_patches[idx].append(
                        RepairCandidate(
                            operator=RepairOperator.GATE_REPLACEMENT,
                            target_gate_index=idx,
                            details={"replacement_gate": rep},
                        )
                    )
        for q in g.qubits:
            for ins in ("h", "x", "z", "s", "t"):
                per_gate_patches[idx].append(
                    RepairCandidate(
                        operator=RepairOperator.GATE_INSERTION,
                        target_gate_index=idx,
                        details={"insert_gate": ins, "insert_qubit": q, "offset": 0},
                    )
                )

    # Phase 3: Iterative pruning (Algorithm 1 lines 13-22)
    seen_sigs: set[str] = {_circuit_signature(circuit)}
    eval_count = 0
    active_gates = list(range(n_gates))
    remaining_budget = max(1, budget)
    per_iter_budget = max(1, remaining_budget // max(1, n_iterations))

    for it in range(n_iterations):
        # Round-robin across active gates for uniform early coverage
        iter_evals = 0
        progress = True
        while progress and iter_evals < per_iter_budget and eval_count < remaining_budget:
            progress = False
            for idx in active_gates:
                if iter_evals >= per_iter_budget or eval_count >= remaining_budget:
                    break
                if not per_gate_patches[idx]:
                    continue
                cand = per_gate_patches[idx].pop(0)
                progress = True
                repaired = apply_repair(circuit, ir, cand)
                if repaired is None:
                    continue
                sig = _circuit_signature(repaired)
                if sig in seen_sigs:
                    continue
                seen_sigs.add(sig)

                res = oracle.compare(repaired, expected_distribution)
                eval_count += 1
                iter_evals += 1
                fit_cand = _fitness(res, cfg.fidelity_threshold)
                sus[idx] += (init_fit - fit_cand)

                passes = res.fidelity >= cfg.fidelity_threshold
                outcome = RepairOutcome(
                    candidate=cand,
                    success=passes,
                    fidelity=res.fidelity,
                    distribution_similarity=1.0 - res.kl_divergence,
                    compilation_success=True,
                    execution_success=True,
                    passes_tests=passes,
                )
                if best_outcome is None or outcome.fidelity > best_outcome.fidelity:
                    best_outcome = outcome
                    best_circuit = repaired
                if passes:
                    rep_calls = oracle.oracle_calls - loc_calls
                    return PipelineRepairResult(
                        repaired=True,
                        best_outcome=outcome,
                        best_circuit=repaired,
                        best_features=None,
                        candidates_evaluated=eval_count,
                        localization_oracle_calls=loc_calls,
                        repair_oracle_calls=rep_calls,
                        total_oracle_calls=oracle.oracle_calls,
                        wall_time_seconds=time.perf_counter() - t0,
                    )

        # Keep top (1 - (it+1)/I) most suspicious gates
        keep_frac = max(0.25, 1.0 - (it + 1) / max(1, n_iterations))
        keep_n = max(1, int(round(len(active_gates) * keep_frac)))
        active_gates = sorted(active_gates, key=lambda g: sus[g], reverse=True)[:keep_n]

    rep_calls = oracle.oracle_calls - loc_calls
    return PipelineRepairResult(
        repaired=False,
        best_outcome=best_outcome,
        best_circuit=best_circuit,
        best_features=None,
        candidates_evaluated=eval_count,
        localization_oracle_calls=loc_calls,
        repair_oracle_calls=rep_calls,
        total_oracle_calls=oracle.oracle_calls,
        wall_time_seconds=time.perf_counter() - t0,
    )
