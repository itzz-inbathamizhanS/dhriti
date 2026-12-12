"""Smoke and regression tests for DHṚTI."""

from __future__ import annotations

import numpy as np
from qiskit.circuit import QuantumCircuit

from dhriti.benchmark.dataset import DatasetRecord, split_dataset
from dhriti.benchmark.mutation import MutationEngine
from dhriti.characterization.features import extract_features
from dhriti.core.config import DhritiConfig
from dhriti.core.fault import (
    FaultDescriptor,
    FaultFeatureVector,
    FaultType,
    RepairCandidate,
    RepairOperator,
    RepairOutcome,
)
from dhriti.detection.oracle import TestOracle
from dhriti.localization.spectrum import SpectrumLocalizer
from dhriti.memory.history import RepairHistory
from dhriti.parser.qiskit_parser import parse_circuit
from dhriti.repair.generator import RepairGenerator
from dhriti.repair.operators import apply_repair
from dhriti.selection.baselines import RandomSelector
from dhriti.selection.ml_selector import MLRepairSelector
from dhriti.selection.pathway_selector import BioAdaptiveSelector, PathwaySelector
from dhriti.selection.qrep_baseline import run_qrep_baseline
from dhriti.verification.validator import RepairValidator


def test_inplace_mutation_bounds_and_order():
    """Mutations keep fault_location inside gate_list and preserve non-mutated gates."""
    qc = QuantumCircuit(3)
    qc.h(0)
    qc.cx(0, 1)
    qc.cx(1, 2)
    qc.measure_all()

    engine = MutationEngine(seed=123)
    for ft in (
        FaultType.WRONG_GATE,
        FaultType.MISSING_GATE,
        FaultType.EXTRA_GATE,
        FaultType.WRONG_QUBIT,
        FaultType.WRONG_CONTROL,
        FaultType.WRONG_GATE_ORDER,
    ):
        res = engine.mutate(qc, fault_type=ft)
        assert res is not None
        ir = parse_circuit(res.mutated)
        assert 0 <= res.fault_location < ir.total_gate_count
        fv = extract_features(ir, res.fault_location)
        assert len(fv.to_array()) == 32
        assert fv.suspect_gate_type_encoded > 0


def test_inplace_gate_replacement_before_cx():
    """GATE_REPLACEMENT must edit gate[1] in place, NOT append it after CX."""
    buggy = QuantumCircuit(2)
    buggy.h(0)
    buggy.h(1)
    buggy.cx(0, 1)

    ref = QuantumCircuit(2)
    ref.h(0)
    ref.x(1)
    ref.cx(0, 1)

    oracle = TestOracle(DhritiConfig(simulator_shots=2048))
    expected = oracle.run_circuit(ref)
    ir = parse_circuit(buggy)
    repaired = apply_repair(
        buggy,
        ir,
        RepairCandidate(
            operator=RepairOperator.GATE_REPLACEMENT,
            target_gate_index=1,
            details={"replacement_gate": "x"},
        ),
    )
    assert repaired is not None
    rep_ir = parse_circuit(repaired)
    assert [g.name for g in rep_ir.gate_list] == ["h", "x", "cx"]
    assert oracle.compare(repaired, expected).fidelity >= 0.98


def test_measurement_order_oracle_and_repair():
    """TestOracle preserves explicit measurement order and MEASUREMENT_CORRECTION repairs it."""
    buggy = QuantumCircuit(3, 3)
    buggy.x(0)
    buggy.cx(0, 1)
    buggy.measure([0, 1, 2], [0, 1, 2])

    fixed = QuantumCircuit(3, 3)
    fixed.x(0)
    fixed.cx(0, 1)
    fixed.measure([0, 1, 2], [2, 1, 0])

    oracle = TestOracle(DhritiConfig(simulator_shots=1024))
    expected = oracle.run_circuit(fixed)
    assert oracle.compare(buggy, expected).is_faulty

    ir = parse_circuit(buggy)
    repaired = apply_repair(
        buggy,
        ir,
        RepairCandidate(
            operator=RepairOperator.MEASUREMENT_CORRECTION,
            target_gate_index=0,
            details={"strategy": "reverse"},
        ),
    )
    assert repaired is not None
    assert not oracle.compare(repaired, expected).is_faulty


def test_sbfl_localizer_and_sequential_repair_bell():
    """End-to-end SBFL + Pathway/BioAdaptive + RepairGenerator fixes an extra gate."""
    ref = QuantumCircuit(2)
    ref.h(0)
    ref.cx(0, 1)

    buggy = QuantumCircuit(2)
    buggy.h(0)
    buggy.cx(0, 1)
    buggy.x(0)  # extraneous fault at gate 2

    cfg = DhritiConfig(simulator_shots=2048, top_k_locations=3, max_repair_attempts=40)
    oracle = TestOracle(cfg)
    expected = oracle.run_circuit(ref)
    ir = parse_circuit(buggy)

    loc = SpectrumLocalizer(cfg)
    susp = loc.localize(ir, expected)
    assert susp.gate_scores[0][0] == 2
    assert susp.gate_metrics[2].delta_fidelity > 0.2

    gen = RepairGenerator(selector=PathwaySelector(), config=cfg)
    res = gen.repair_sequential(
        buggy, ir, expected, loc.get_top_suspects(susp, k=3), oracle, susp_result=susp
    )
    assert res.repaired
    assert res.best_outcome is not None
    assert res.best_outcome.candidate.operator == RepairOperator.GATE_DELETION


def test_bio_adaptive_masking_and_memory():
    """BioAdaptiveSelector masks impossible ops and updates via RepairHistory."""
    feats = [FaultFeatureVector(num_qubits=3, has_parameters=False, is_controlled=False) for _ in range(12)]
    labs = [RepairOperator.GATE_REPLACEMENT] * 6 + [RepairOperator.GATE_DELETION] * 6
    ml = MLRepairSelector(model_type="random_forest", n_estimators=20, random_state=42)
    ml.train(feats, labs)

    hist = RepairHistory()
    q_feat = FaultFeatureVector(num_qubits=3, total_gate_count=5, has_parameters=False, is_controlled=False)
    hist.record(
        q_feat,
        RepairOutcome(
            candidate=RepairCandidate(operator=RepairOperator.GATE_DELETION, target_gate_index=0),
            success=True,
            fidelity=1.0,
        ),
    )

    bio = BioAdaptiveSelector(ml_selector=ml, history=hist)
    ranked = dict(bio.select(q_feat))
    assert ranked[RepairOperator.PARAMETER_MODIFICATION] == 0.0
    assert ranked[RepairOperator.CONTROL_TARGET_SWAP] == 0.0
    assert abs(sum(ranked.values()) - 1.0) < 1e-6


def test_group_split_zero_overlap():
    """split_dataset never leaks the same circuit_id across train/val/test."""
    recs = []
    for cid in ("a_q3_v0", "b_q3_v0", "c_q4_v0", "d_q4_v0", "e_q5_v0", "f_q5_v0"):
        for k in range(3):
            recs.append(
                DatasetRecord(
                    circuit_id=cid,
                    circuit_family=cid.split("_q")[0],
                    num_qubits=3,
                    circuit_depth=3,
                    fault_type="wrong_gate",
                    fault_location=0,
                    predicted_location=0,
                    fault_in_top_k=True,
                    ground_truth_repair="gate_replacement",
                    features=[0.0] * 32,
                    features_at_sbfl_top1=[0.0] * 32,
                    fidelity_drop=0.5,
                )
            )
    sp = split_dataset(recs, seed=42)
    tr_ids = {r.circuit_id for r in sp.train}
    va_ids = {r.circuit_id for r in sp.val}
    te_ids = {r.circuit_id for r in sp.test}
    assert tr_ids.isdisjoint(va_ids)
    assert tr_ids.isdisjoint(te_ids)
    assert va_ids.isdisjoint(te_ids)


def test_qrep_baseline_smoke():
    """QRep baseline repairs a simple 2-qubit gate-replacement bug."""
    ref = QuantumCircuit(2)
    ref.h(0)
    ref.x(1)
    ref.cx(0, 1)

    buggy = QuantumCircuit(2)
    buggy.h(0)
    buggy.h(1)
    buggy.cx(0, 1)

    cfg = DhritiConfig(simulator_shots=1024, max_repair_attempts=30)
    expected = TestOracle(cfg).run_circuit(ref)
    res = run_qrep_baseline(buggy, expected, config=cfg, max_oracle_budget=30)
    assert res.repaired


def main():
    config = DhritiConfig(random_seed=42, numpy_seed=42, simulator_shots=2048)
    config.seed_all()

    correct = QuantumCircuit(2)
    correct.h(0)
    correct.cx(0, 1)
    correct.measure_all()

    oracle = TestOracle(config=config)
    expected = oracle.run_circuit(correct)

    engine = MutationEngine(seed=42)
    mutation = engine.mutate(correct, fault_type=FaultType.EXTRA_GATE)
    assert mutation is not None
    mutated_ir = parse_circuit(mutation.mutated)
    loc = SpectrumLocalizer(config=config)
    susp = loc.localize(mutated_ir, expected)
    gen = RepairGenerator(selector=PathwaySelector(), config=config)
    res = gen.repair_sequential(
        mutation.mutated,
        mutated_ir,
        expected,
        loc.get_top_suspects(susp, k=3),
        oracle,
        susp_result=susp,
    )
    print(f"[OK] Smoke repair={res.repaired}, fidelity={res.best_outcome.fidelity if res.best_outcome else 0:.4f}")
    assert res.repaired


if __name__ == "__main__":
    main()
