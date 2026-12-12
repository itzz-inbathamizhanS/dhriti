"""Candidate repair generator and end-to-end sequential repair runner.

Combines fault localization metadata, feature extraction, strategy
selection, structured candidate enumeration, COBYLA parameter tuning,
and OpenQASM deduplication.
"""

from __future__ import annotations

import random as rand
import time
from dataclasses import dataclass, field
from typing import Optional

import numpy as np
from qiskit.circuit import QuantumCircuit
from qiskit.qasm2 import dumps as qasm2_dumps

from dhriti.characterization.features import extract_features
from dhriti.core.circuit_ir import CircuitIR
from dhriti.core.circuit_ops import (
    SINGLE_QUBIT_FIXED_GATES,
    TWO_QUBIT_FIXED_GATES,
    is_supported_parameterized_gate,
)
from dhriti.core.config import DhritiConfig
from dhriti.core.fault import (
    FaultDescriptor,
    FaultFeatureVector,
    RepairCandidate,
    RepairOperator,
    RepairOutcome,
)
from dhriti.detection.oracle import TestOracle
from dhriti.localization.spectrum import SuspiciousnessResult
from dhriti.repair.operators import apply_repair
from dhriti.selection.selector import RepairSelector
from dhriti.verification.validator import RepairValidator

_CANONICAL_ANGLES = [
    0.0,
    np.pi / 4,
    -np.pi / 4,
    np.pi / 2,
    -np.pi / 2,
    np.pi,
    3 * np.pi / 4,
    -3 * np.pi / 4,
    np.pi / 8,
    -np.pi / 8,
]


@dataclass
class GeneratorResult:
    """Result of candidate repair generation."""

    candidates: list[tuple[QuantumCircuit, RepairCandidate]] = field(
        default_factory=list
    )
    total_generated: int = 0
    operators_tried: list[RepairOperator] = field(default_factory=list)


@dataclass
class PipelineRepairResult:
    """Result of running end-to-end sequential generate-and-validate repair."""

    repaired: bool
    best_outcome: Optional[RepairOutcome]
    best_circuit: Optional[QuantumCircuit]
    best_features: Optional[FaultFeatureVector]
    candidates_evaluated: int
    localization_oracle_calls: int
    repair_oracle_calls: int
    total_oracle_calls: int
    wall_time_seconds: float


def _circuit_signature(circuit: QuantumCircuit) -> str:
    """Return a canonical string key to deduplicate identical candidate circuits."""
    try:
        return qasm2_dumps(circuit)
    except Exception:
        return repr([(inst.operation.name, tuple(circuit.qubits.index(q) for q in inst.qubits), tuple(getattr(inst.operation, "params", []))) for inst in circuit.data])


def _enumerate_operator_details(
    circuit: QuantumCircuit,
    circuit_ir: CircuitIR,
    gate_index: int,
    operator: RepairOperator,
) -> list[dict]:
    """Generate structured, non-redundant parameterizations for (gate_index, operator)."""
    n_gates = len(circuit_ir.gate_list)
    if gate_index < 0 or gate_index >= n_gates:
        if operator == RepairOperator.GATE_INSERTION:
            return [
                {"insert_gate": g, "insert_qubit": q, "offset": 0}
                for q in range(circuit.num_qubits)
                for g in ("h", "x", "z", "s", "t")
            ]
        return []

    gate = circuit_ir.gate_list[gate_index]
    details_list: list[dict] = []

    if operator == RepairOperator.GATE_DELETION:
        details_list.append({})

    elif operator == RepairOperator.GATE_REPLACEMENT:
        if gate.num_qubits == 1:
            pool = [g for g in SINGLE_QUBIT_FIXED_GATES if g != gate.name]
            for g in pool:
                details_list.append({"replacement_gate": g})
        elif gate.num_qubits == 2:
            pool = [g for g in TWO_QUBIT_FIXED_GATES if g != gate.name]
            for g in pool:
                details_list.append({"replacement_gate": g})

    elif operator == RepairOperator.GATE_INSERTION:
        # Prioritize target gate's own qubits first, then remaining qubits
        ordered_qubits = list(gate.qubits) + [
            q for q in range(circuit.num_qubits) if q not in gate.qubits
        ]
        # Before & after on primary qubit(s), before on secondary qubits
        for q in ordered_qubits[: min(4, len(ordered_qubits))]:
            offsets = (0, 1) if q in gate.qubits else (0,)
            for offset in offsets:
                for g in ("h", "x", "z", "s", "t", "y"):
                    details_list.append(
                        {"insert_gate": g, "insert_qubit": q, "offset": offset}
                    )
        if circuit.num_qubits >= 2 and gate.qubits:
            q0 = gate.qubits[0]
            for q1 in range(circuit.num_qubits):
                if q1 != q0:
                    details_list.append(
                        {"insert_gate": "cx", "insert_qubits": [q0, q1], "offset": 0}
                    )

    elif operator == RepairOperator.PARAMETER_MODIFICATION:
        if gate.is_parameterized and is_supported_parameterized_gate(gate.name):
            cur = float(gate.params[0]) if gate.params else 0.0
            seen_angles: set[float] = set()
            candidates_angles = (
                [cur + d for d in (np.pi, np.pi / 2, -np.pi / 2, np.pi / 4, -np.pi / 4)]
                + list(_CANONICAL_ANGLES)
            )
            for ang in candidates_angles:
                norm_ang = round(float(ang % (2 * np.pi)), 6)
                if norm_ang not in seen_angles:
                    seen_angles.add(norm_ang)
                    details_list.append({"new_param": float(norm_ang)})

    elif operator == RepairOperator.QUBIT_REASSIGNMENT:
        other_qubits = [q for q in range(circuit.num_qubits) if q not in gate.qubits]
        if gate.num_qubits == 1:
            for q in other_qubits:
                details_list.append({"new_qubit": q})
        elif gate.num_qubits == 2:
            for slot in (0, 1):
                for q in other_qubits:
                    details_list.append({"new_qubit": q, "replace_slot": slot})

    elif operator == RepairOperator.CONTROL_TARGET_SWAP:
        if gate.is_controlled:
            if gate.num_qubits == 2:
                details_list.append({})
            elif gate.num_qubits == 3:
                details_list.append({"ccx_mode": "reverse"})
                details_list.append({"ccx_mode": "cycle"})

    elif operator == RepairOperator.GATE_ORDER_SWAP:
        for neighbor in (gate_index + 1, gate_index - 1):
            if 0 <= neighbor < n_gates:
                details_list.append({"swap_with": neighbor})

    elif operator == RepairOperator.MEASUREMENT_CORRECTION:
        details_list.append({"strategy": "reverse"})
        for a in range(max(0, circuit.num_qubits - 1)):
            details_list.append({"strategy": "swap_pair", "pair_a": a, "pair_b": a + 1})

    return details_list


def _cobyla_parameter_tune(
    circuit: QuantumCircuit,
    circuit_ir: CircuitIR,
    gate_index: int,
    initial_param: float,
    expected_distribution: dict[str, float],
    oracle: TestOracle,
    max_evals: int = 20,
) -> Optional[tuple[QuantumCircuit, RepairCandidate, float]]:
    """Run COBYLA local parameter search when discrete angle grid is insufficient."""
    from scipy.optimize import minimize

    gate = circuit_ir.gate_list[gate_index]
    if not gate.is_parameterized or not is_supported_parameterized_gate(gate.name):
        return None

    best: dict[str, object] = {"fidelity": -1.0, "circuit": None, "param": initial_param}

    def objective(theta_arr: np.ndarray) -> float:
        theta = float(theta_arr[0] % (2 * np.pi))
        cand = RepairCandidate(
            operator=RepairOperator.PARAMETER_MODIFICATION,
            target_gate_index=gate_index,
            confidence=1.0,
            details={"new_param": theta, "tuned": "cobyla"},
        )
        repaired = apply_repair(circuit, circuit_ir, cand)
        if repaired is None:
            return 1.0
        res = oracle.compare(repaired, expected_distribution)
        if res.fidelity > float(best["fidelity"]):
            best["fidelity"] = res.fidelity
            best["circuit"] = repaired
            best["param"] = theta
        return 1.0 - res.fidelity

    minimize(
        objective,
        x0=np.array([initial_param]),
        method="COBYLA",
        options={"maxiter": max_evals, "rhobeg": 0.4},
    )

    if best["circuit"] is None:
        return None
    cand = RepairCandidate(
        operator=RepairOperator.PARAMETER_MODIFICATION,
        target_gate_index=gate_index,
        confidence=1.0,
        details={"new_param": float(best["param"]), "tuned": "cobyla"},
    )
    return best["circuit"], cand, float(best["fidelity"])


class RepairGenerator:
    """Generates prioritized, deduplicated candidate repairs."""

    def __init__(
        self,
        selector: RepairSelector,
        config: Optional[DhritiConfig] = None,
    ):
        self.selector = selector
        self.config = config or DhritiConfig()

    def _build_location_fault(
        self,
        gate_idx: int,
        susp_score: float,
        fault: Optional[FaultDescriptor],
        susp_result: Optional[SuspiciousnessResult],
    ) -> FaultDescriptor:
        if susp_result is not None and gate_idx in susp_result.gate_metrics:
            gm = susp_result.gate_metrics[gate_idx]
            return FaultDescriptor(
                suspected_gate_index=gate_idx,
                suspiciousness_score=gm.score,
                output_deviation=1.0 - susp_result.baseline_fidelity,
                baseline_fidelity=susp_result.baseline_fidelity,
                kl_divergence=susp_result.baseline_kl,
                hellinger_distance=susp_result.baseline_hellinger,
                sbfl_delta_fidelity=gm.delta_fidelity,
                sbfl_abs_impact=gm.abs_impact,
                sbfl_rank_norm=float(gm.rank),
            )
        return FaultDescriptor(
            suspected_gate_index=gate_idx,
            suspiciousness_score=susp_score,
            output_deviation=fault.output_deviation if fault else 0.0,
            baseline_fidelity=fault.baseline_fidelity if fault else 0.0,
            kl_divergence=fault.kl_divergence if fault else 0.0,
            hellinger_distance=fault.hellinger_distance if fault else 0.0,
            sbfl_delta_fidelity=fault.sbfl_delta_fidelity if fault else 0.0,
            sbfl_abs_impact=fault.sbfl_abs_impact if fault else 0.0,
        )

    def generate(
        self,
        circuit: QuantumCircuit,
        circuit_ir: CircuitIR,
        suspect_gates: list[tuple[int, float]],
        fault: Optional[FaultDescriptor] = None,
        susp_result: Optional[SuspiciousnessResult] = None,
    ) -> GeneratorResult:
        """Generate prioritized candidate repairs without duplicates."""
        rng = rand.Random(self.config.random_seed)
        result = GeneratorResult()
        seen_sigs: set[str] = {_circuit_signature(circuit)}

        top_suspects = suspect_gates[: self.config.top_k_locations]
        for gate_idx, susp_score in top_suspects:
            loc_fault = self._build_location_fault(
                gate_idx, susp_score, fault, susp_result
            )
            features = extract_features(circuit_ir, gate_idx, loc_fault)
            ranked_ops = self.selector.select(features)

            for operator, confidence in ranked_ops[: self.config.max_candidates_per_location]:
                if confidence <= 0.0:
                    continue
                detail_items = _enumerate_operator_details(
                    circuit, circuit_ir, gate_idx, operator
                )
                for details in detail_items:
                    cand = RepairCandidate(
                        operator=operator,
                        target_gate_index=gate_idx,
                        confidence=confidence,
                        details=details,
                    )
                    repaired = apply_repair(circuit, circuit_ir, cand, rng)
                    result.total_generated += 1
                    if repaired is None:
                        continue
                    sig = _circuit_signature(repaired)
                    if sig in seen_sigs:
                        continue
                    seen_sigs.add(sig)
                    result.candidates.append((repaired, cand))
                    result.operators_tried.append(operator)

                    if len(result.candidates) >= self.config.max_repair_attempts:
                        return result

        return result

    def repair_sequential(
        self,
        circuit: QuantumCircuit,
        circuit_ir: CircuitIR,
        expected_distribution: dict[str, float],
        suspect_gates: list[tuple[int, float]],
        oracle: TestOracle,
        susp_result: Optional[SuspiciousnessResult] = None,
        fault: Optional[FaultDescriptor] = None,
        use_cobyla: bool = True,
    ) -> PipelineRepairResult:
        """Execute sequential generate-and-validate with early stopping on fix."""
        t0 = time.perf_counter()
        rng = rand.Random(self.config.random_seed)
        validator = RepairValidator(config=self.config)
        validator.oracle = oracle  # Share oracle so all calls are counted accurately

        calls_start = oracle.oracle_calls
        loc_calls = susp_result.oracle_calls if susp_result is not None else 0
        seen_sigs: set[str] = {_circuit_signature(circuit)}

        best_outcome: Optional[RepairOutcome] = None
        best_circuit: Optional[QuantumCircuit] = None
        best_features: Optional[FaultFeatureVector] = None
        eval_count = 0

        top_suspects = suspect_gates[: self.config.top_k_locations]
        # Interleave across top-k locations by operator rank or location-major
        for gate_idx, susp_score in top_suspects:
            loc_fault = self._build_location_fault(
                gate_idx, susp_score, fault, susp_result
            )
            features = extract_features(circuit_ir, gate_idx, loc_fault)
            ranked_ops = self.selector.select(features)

            for operator, confidence in ranked_ops[: self.config.max_candidates_per_location]:
                if confidence <= 0.0:
                    continue
                detail_items = _enumerate_operator_details(
                    circuit, circuit_ir, gate_idx, operator
                )
                best_param_angle = None
                best_param_fid = -1.0

                for details in detail_items:
                    if eval_count >= self.config.max_repair_attempts:
                        break
                    cand = RepairCandidate(
                        operator=operator,
                        target_gate_index=gate_idx,
                        confidence=confidence,
                        details=details,
                    )
                    repaired = apply_repair(circuit, circuit_ir, cand, rng)
                    if repaired is None:
                        continue
                    sig = _circuit_signature(repaired)
                    if sig in seen_sigs:
                        continue
                    seen_sigs.add(sig)

                    outcome = validator.validate(repaired, cand, expected_distribution)
                    eval_count += 1

                    if best_outcome is None or outcome.fidelity > best_outcome.fidelity:
                        best_outcome = outcome
                        best_circuit = repaired
                        best_features = features

                    if operator == RepairOperator.PARAMETER_MODIFICATION:
                        if outcome.fidelity > best_param_fid:
                            best_param_fid = outcome.fidelity
                            best_param_angle = float(details.get("new_param", 0.0))

                    if outcome.success:
                        rep_calls = oracle.oracle_calls - calls_start
                        return PipelineRepairResult(
                            repaired=True,
                            best_outcome=outcome,
                            best_circuit=repaired,
                            best_features=features,
                            candidates_evaluated=eval_count,
                            localization_oracle_calls=loc_calls,
                            repair_oracle_calls=rep_calls,
                            total_oracle_calls=loc_calls + rep_calls,
                            wall_time_seconds=time.perf_counter() - t0,
                        )

                # Continuous COBYLA refinement if parameter grid got close but didn't pass
                if (
                    use_cobyla
                    and operator == RepairOperator.PARAMETER_MODIFICATION
                    and best_param_angle is not None
                    and eval_count + 5 <= self.config.max_repair_attempts
                ):
                    budget = min(15, self.config.max_repair_attempts - eval_count)
                    tuned = _cobyla_parameter_tune(
                        circuit,
                        circuit_ir,
                        gate_idx,
                        best_param_angle,
                        expected_distribution,
                        oracle,
                        max_evals=budget,
                    )
                    if tuned is not None:
                        t_circ, t_cand, _ = tuned
                        outcome = validator.validate(t_circ, t_cand, expected_distribution)
                        eval_count += 1
                        if best_outcome is None or outcome.fidelity > best_outcome.fidelity:
                            best_outcome = outcome
                            best_circuit = t_circ
                            best_features = features
                        if outcome.success:
                            rep_calls = oracle.oracle_calls - calls_start
                            return PipelineRepairResult(
                                repaired=True,
                                best_outcome=outcome,
                                best_circuit=t_circ,
                                best_features=features,
                                candidates_evaluated=eval_count,
                                localization_oracle_calls=loc_calls,
                                repair_oracle_calls=rep_calls,
                                total_oracle_calls=loc_calls + rep_calls,
                                wall_time_seconds=time.perf_counter() - t0,
                            )

                if eval_count >= self.config.max_repair_attempts:
                    break
            if eval_count >= self.config.max_repair_attempts:
                break

        rep_calls = oracle.oracle_calls - calls_start
        return PipelineRepairResult(
            repaired=bool(best_outcome and best_outcome.success),
            best_outcome=best_outcome,
            best_circuit=best_circuit,
            best_features=best_features,
            candidates_evaluated=eval_count,
            localization_oracle_calls=loc_calls,
            repair_oracle_calls=rep_calls,
            total_oracle_calls=loc_calls + rep_calls,
            wall_time_seconds=time.perf_counter() - t0,
        )
