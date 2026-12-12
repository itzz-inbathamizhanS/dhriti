"""Synthetic benchmark dataset generation and management for DHṚTI.

Generates (original_qasm, mutated_qasm, features, ground_truth_operator)
records across 8 diverse quantum circuit families using in-place mutations
and REAL Spectrum-Based Fault Localization (no ground-truth score leakage).
"""

from __future__ import annotations

import json
import random
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

import numpy as np
from qiskit.circuit import QuantumCircuit
from qiskit.circuit.library import EfficientSU2, QFT
from qiskit.qasm2 import dumps as qasm2_dumps

from dhriti.characterization.features import extract_features
from dhriti.core.config import DhritiConfig
from dhriti.core.fault import FaultDescriptor, FaultFeatureVector, FaultType, RepairOperator
from dhriti.detection.oracle import TestOracle
from dhriti.localization.spectrum import SpectrumLocalizer
from dhriti.parser.qiskit_parser import parse_circuit
from dhriti.benchmark.mutation import MutationEngine


@dataclass
class DatasetRecord:
    """A single faulty quantum circuit record with observable SBFL features."""

    circuit_id: str
    circuit_family: str
    num_qubits: int
    circuit_depth: int
    fault_type: str
    fault_location: int  # Ground-truth index (evaluation metadata ONLY, never a feature)
    predicted_location: int  # Top-1 SBFL predicted index
    fault_in_top_k: bool
    ground_truth_repair: str
    features: list[float]  # 32-dim observable features at true/localized gate
    features_at_sbfl_top1: list[float]  # 32-dim features at SBFL top-1 gate
    fidelity_drop: float
    original_qasm: str = ""
    mutated_qasm: str = ""
    mutation_details: dict = field(default_factory=dict)


@dataclass
class DatasetSplit:
    """Train/val/test split grouped by base circuit_id to prevent leakage."""

    train: list[DatasetRecord]
    val: list[DatasetRecord]
    test: list[DatasetRecord]


def _build_bell_state(n_qubits: int) -> QuantumCircuit:
    qc = QuantumCircuit(n_qubits)
    qc.h(0)
    for i in range(n_qubits - 1):
        qc.cx(i, i + 1)
    return qc


def _build_superposition(n_qubits: int) -> QuantumCircuit:
    qc = QuantumCircuit(n_qubits)
    for i in range(n_qubits):
        qc.h(i)
    return qc


def _build_entangled_chain(n_qubits: int, rng: random.Random) -> QuantumCircuit:
    qc = QuantumCircuit(n_qubits)
    single_gates = ["h", "x", "y", "z", "s", "t"]
    for i in range(n_qubits):
        getattr(qc, rng.choice(single_gates))(i)
    for i in range(n_qubits - 1):
        qc.cx(i, i + 1)
    for i in range(n_qubits):
        getattr(qc, rng.choice(single_gates))(i)
    return qc


def _build_rotation_circuit(n_qubits: int, rng: random.Random) -> QuantumCircuit:
    qc = QuantumCircuit(n_qubits)
    rot_gates = ["rx", "ry", "rz"]
    for i in range(n_qubits):
        getattr(qc, rng.choice(rot_gates))(rng.uniform(0.2, 2 * np.pi - 0.2), i)
    for i in range(0, n_qubits - 1, 2):
        qc.cx(i, i + 1)
    for i in range(n_qubits):
        getattr(qc, rng.choice(rot_gates))(rng.uniform(0.2, 2 * np.pi - 0.2), i)
    return qc


def _build_qft_like(n_qubits: int) -> QuantumCircuit:
    try:
        qc = QuantumCircuit(n_qubits)
        # Non-trivial input superposition so phase errors manifest in Z-basis
        qc.x(0)
        if n_qubits > 1:
            qc.h(1)
        qft = QFT(n_qubits).decompose()
        qc.compose(qft, inplace=True)
        # Keep gate set QASM2-clean
        return qc.decompose()
    except Exception:
        return _build_bell_state(n_qubits)


def _build_vqe_ansatz(n_qubits: int, rng: random.Random) -> QuantumCircuit:
    """Parameterized EfficientSU2-style hardware-efficient VQE ansatz."""
    qc = QuantumCircuit(n_qubits)
    for _layer in range(2):
        for q in range(n_qubits):
            qc.ry(rng.uniform(0.2, np.pi * 1.8), q)
            qc.rz(rng.uniform(0.2, np.pi * 1.8), q)
        for q in range(n_qubits - 1):
            qc.cx(q, q + 1)
    for q in range(n_qubits):
        qc.ry(rng.uniform(0.2, np.pi * 1.8), q)
    return qc


def _build_qaoa_like(n_qubits: int, rng: random.Random) -> QuantumCircuit:
    """QAOA-style cost-separator (CX-RZ-CX) + RX mixer layer."""
    qc = QuantumCircuit(n_qubits)
    for q in range(n_qubits):
        qc.h(q)
    gamma = rng.uniform(0.3, np.pi * 0.9)
    beta = rng.uniform(0.3, np.pi * 0.9)
    for q in range(n_qubits - 1):
        qc.cx(q, q + 1)
        qc.rz(gamma, q + 1)
        qc.cx(q, q + 1)
    for q in range(n_qubits):
        qc.rx(beta, q)
    return qc


def _build_random_deep(n_qubits: int, rng: random.Random) -> QuantumCircuit:
    qc = QuantumCircuit(n_qubits)
    single_gates = ["h", "x", "y", "z", "s", "t"]
    depth_layers = rng.randint(3, 6)
    for _ in range(depth_layers):
        for i in range(n_qubits):
            getattr(qc, rng.choice(single_gates))(i)
        for i in range(0, n_qubits - 1, 2):
            if rng.random() < 0.7:
                qc.cx(i, i + 1)
    return qc


CIRCUIT_FAMILIES = {
    "bell_ghz": _build_bell_state,
    "superposition": _build_superposition,
    "entangled_chain": _build_entangled_chain,
    "rotation": _build_rotation_circuit,
    "qft_like": _build_qft_like,
    "vqe_ansatz": _build_vqe_ansatz,
    "qaoa_like": _build_qaoa_like,
    "random_deep": _build_random_deep,
}

_FAMILIES_WITH_RNG = {"entangled_chain", "rotation", "vqe_ansatz", "qaoa_like", "random_deep"}


def generate_circuit_suite(
    min_qubits: int = 3,
    max_qubits: int = 12,
    circuits_per_config: int = 2,
    seed: int = 42,
) -> list[tuple[str, str, QuantumCircuit]]:
    """Generate a diverse suite of (circuit_id, family, QuantumCircuit)."""
    rng = random.Random(seed)
    circuits: list[tuple[str, str, QuantumCircuit]] = []

    for n_qubits in range(min_qubits, max_qubits + 1):
        for family_name, builder in CIRCUIT_FAMILIES.items():
            for variant in range(circuits_per_config):
                circuit_id = f"{family_name}_q{n_qubits}_v{variant}"
                try:
                    if family_name in _FAMILIES_WITH_RNG:
                        circuit = builder(n_qubits, rng)
                    else:
                        circuit = builder(n_qubits)
                    circuits.append((circuit_id, family_name, circuit))
                except Exception:
                    pass
    return circuits


def generate_dataset(
    config: Optional[DhritiConfig] = None,
    min_qubits: int = 3,
    max_qubits: int = 12,
    circuits_per_config: int = 2,
    mutations_per_circuit: int = 7,
    verbose: bool = True,
) -> list[DatasetRecord]:
    """Generate benchmark records with real SBFL localization & no equivalent mutants."""
    config = config or DhritiConfig()
    config.seed_all()

    oracle = TestOracle(config=config)
    localizer = SpectrumLocalizer(config=config)
    engine = MutationEngine(seed=config.random_seed)

    circuits = generate_circuit_suite(
        min_qubits=min_qubits,
        max_qubits=max_qubits,
        circuits_per_config=circuits_per_config,
        seed=config.random_seed,
    )
    if verbose:
        print(f"Generated {len(circuits)} correct base circuits")

    fault_types = [
        FaultType.MISSING_GATE,
        FaultType.EXTRA_GATE,
        FaultType.WRONG_GATE,
        FaultType.WRONG_QUBIT,
        FaultType.WRONG_PARAMETER,
        FaultType.WRONG_CONTROL,
        FaultType.WRONG_GATE_ORDER,
    ]

    records: list[DatasetRecord] = []
    equivalent_skipped = 0
    errors = 0

    for idx, (circuit_id, family_name, circuit) in enumerate(circuits):
        if verbose and idx % 20 == 0:
            print(f"  Processing circuit {idx + 1}/{len(circuits)}: {circuit_id}")

        try:
            expected = oracle.run_circuit(circuit)
            orig_qasm = qasm2_dumps(circuit)

            for m_idx in range(mutations_per_circuit):
                fault_type = fault_types[m_idx % len(fault_types)]
                try:
                    mutation = engine.mutate(circuit, fault_type=fault_type)
                    if mutation is None:
                        continue

                    det_res = oracle.compare(mutation.mutated, expected)
                    if not det_res.is_faulty:
                        # Skip equivalent mutants that do not alter observable output
                        equivalent_skipped += 1
                        continue

                    mutated_ir = parse_circuit(mutation.mutated)
                    if mutated_ir.total_gate_count == 0:
                        continue

                    gate_idx = max(
                        0, min(mutation.fault_location, mutated_ir.total_gate_count - 1)
                    )

                    # Run real SBFL on the mutated circuit
                    susp_res = localizer.localize(
                        mutated_ir,
                        expected,
                        metric="impact_gain",
                        baseline_fidelity=det_res.fidelity,
                    )
                    top_k = [g for g, _ in localizer.get_top_suspects(susp_res, k=config.top_k_locations)]
                    top1_idx = top_k[0] if top_k else 0

                    # For missing_gate, adjacent slot +/-1 is also exact localization
                    if mutation.fault_type == FaultType.MISSING_GATE:
                        fault_in_topk = any(abs(t - gate_idx) <= 1 for t in top_k)
                    else:
                        fault_in_topk = gate_idx in top_k

                    # Extract observable features at ground-truth gate (with REAL SBFL signals)
                    gm_gt = susp_res.gate_metrics.get(gate_idx)
                    fault_desc_gt = FaultDescriptor(
                        suspected_gate_index=gate_idx,
                        suspiciousness_score=gm_gt.score if gm_gt else 0.0,
                        output_deviation=1.0 - det_res.fidelity,
                        baseline_fidelity=det_res.fidelity,
                        kl_divergence=det_res.kl_divergence,
                        hellinger_distance=det_res.hellinger_distance,
                        sbfl_delta_fidelity=gm_gt.delta_fidelity if gm_gt else 0.0,
                        sbfl_abs_impact=gm_gt.abs_impact if gm_gt else 0.0,
                    )
                    features_gt = extract_features(mutated_ir, gate_idx, fault_desc_gt)

                    # Extract observable features at SBFL top-1 gate (pure inference view)
                    gm_top1 = susp_res.gate_metrics.get(top1_idx)
                    fault_desc_top1 = FaultDescriptor(
                        suspected_gate_index=top1_idx,
                        suspiciousness_score=gm_top1.score if gm_top1 else 0.0,
                        output_deviation=1.0 - det_res.fidelity,
                        baseline_fidelity=det_res.fidelity,
                        kl_divergence=det_res.kl_divergence,
                        hellinger_distance=det_res.hellinger_distance,
                        sbfl_delta_fidelity=gm_top1.delta_fidelity if gm_top1 else 0.0,
                        sbfl_abs_impact=gm_top1.abs_impact if gm_top1 else 0.0,
                    )
                    features_top1 = extract_features(mutated_ir, top1_idx, fault_desc_top1)

                    records.append(
                        DatasetRecord(
                            circuit_id=circuit_id,
                            circuit_family=family_name,
                            num_qubits=circuit.num_qubits,
                            circuit_depth=circuit.depth(),
                            fault_type=mutation.fault_type.value,
                            fault_location=gate_idx,
                            predicted_location=top1_idx,
                            fault_in_top_k=fault_in_topk,
                            ground_truth_repair=mutation.ground_truth_repair.value,
                            features=features_gt.to_array(),
                            features_at_sbfl_top1=features_top1.to_array(),
                            fidelity_drop=float(1.0 - det_res.fidelity),
                            original_qasm=orig_qasm,
                            mutated_qasm=qasm2_dumps(mutation.mutated),
                            mutation_details=mutation.mutation_details,
                        )
                    )
                except Exception:
                    errors += 1
        except Exception:
            errors += 1

    if verbose:
        loc_acc = sum(1 for r in records if r.fault_in_top_k) / max(1, len(records))
        print(
            f"Dataset: {len(records)} faulty records "
            f"(skipped {equivalent_skipped} equivalent mutants, {errors} errors)"
        )
        print(f"SBFL top-{config.top_k_locations} localization recall: {loc_acc:.1%}")
        print(f"Repair distribution: {dict(Counter(r.ground_truth_repair for r in records))}")
        print(f"Fault distribution:  {dict(Counter(r.fault_type for r in records))}")

    return records


def split_dataset(
    records: list[DatasetRecord],
    train_ratio: float = 0.7,
    val_ratio: float = 0.15,
    seed: int = 42,
) -> DatasetSplit:
    """Group-aware split by circuit_id so zero circuits span train/val/test."""
    rng = random.Random(seed)
    by_circuit: dict[str, list[DatasetRecord]] = defaultdict(list)
    for r in records:
        by_circuit[r.circuit_id].append(r)

    circuit_ids = sorted(by_circuit.keys())
    rng.shuffle(circuit_ids)

    n = len(circuit_ids)
    n_train = max(1, int(n * train_ratio))
    n_val = max(1, int(n * val_ratio))

    train_ids = set(circuit_ids[:n_train])
    val_ids = set(circuit_ids[n_train : n_train + n_val])

    train, val, test = [], [], []
    for cid, grp in by_circuit.items():
        if cid in train_ids:
            train.extend(grp)
        elif cid in val_ids:
            val.extend(grp)
        else:
            test.extend(grp)

    rng.shuffle(train)
    rng.shuffle(val)
    rng.shuffle(test)
    return DatasetSplit(train=train, val=val, test=test)


def save_dataset(records: list[DatasetRecord], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        json.dump([asdict(r) for r in records], f, indent=2)


def load_dataset(path: Path) -> list[DatasetRecord]:
    with open(path) as f:
        data = json.load(f)
    return [DatasetRecord(**d) for d in data]
