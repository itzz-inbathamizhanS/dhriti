"""Feature extraction for fault characterization.

Extracts circuit-structural, qubit-neighborhood, and SBFL fault
characterization features from a CircuitIR and a suspected fault location.
"""

from __future__ import annotations

from typing import Optional

from dhriti.core.circuit_ir import CircuitIR
from dhriti.core.fault import FaultDescriptor, FaultFeatureVector

# Gate type encoding for ML features
GATE_TYPE_ENCODING: dict[str, int] = {
    "h": 1, "x": 2, "y": 3, "z": 4,
    "cx": 5, "cz": 6, "swap": 7,
    "rx": 8, "ry": 9, "rz": 10,
    "t": 11, "s": 12, "tdg": 13, "sdg": 14,
    "ccx": 15, "u": 16, "u1": 17, "u2": 18, "u3": 19,
    "p": 20, "cp": 21, "crx": 22, "cry": 23, "crz": 24,
    "ch": 25, "rzz": 26, "id": 27, "cu1": 28,
}


def extract_features(
    circuit_ir: CircuitIR,
    suspect_gate_index: int,
    fault: Optional[FaultDescriptor] = None,
) -> FaultFeatureVector:
    """Extract a 32-dimensional observable feature vector for ML selection.

    Args:
        circuit_ir: The parsed faulty circuit.
        suspect_gate_index: Index of the suspected faulty gate
            in circuit_ir.gate_list.
        fault: Optional fault descriptor with oracle and SBFL signals.

    Returns:
        FaultFeatureVector ready for ML model input.
    """
    features = FaultFeatureVector()

    # Circuit-level global features
    features.num_qubits = circuit_ir.num_qubits
    features.circuit_depth = circuit_ir.depth
    features.total_gate_count = circuit_ir.total_gate_count
    features.parameter_count = circuit_ir.parameter_count
    features.measurement_count = circuit_ir.measurement_count

    counts = circuit_ir.gate_type_counts
    features.cx_count = counts.get("cx", 0)
    features.h_count = counts.get("h", 0)
    features.x_count = counts.get("x", 0)
    features.rz_count = counts.get("rz", 0)
    features.ry_count = counts.get("ry", 0)
    features.rx_count = counts.get("rx", 0)
    features.t_count = counts.get("t", 0)
    features.s_count = counts.get("s", 0)
    known_gates = {"cx", "h", "x", "rz", "ry", "rx", "t", "s"}
    features.other_gate_count = sum(
        v for k, v in counts.items() if k not in known_gates
    )
    entangling_count = sum(1 for g in circuit_ir.gate_list if g.is_entangling)
    features.entangling_ratio = entangling_count / max(1, circuit_ir.total_gate_count)

    # Local structural & qubit-neighborhood features at suspected location
    n_gates = len(circuit_ir.gate_list)
    if 0 <= suspect_gate_index < n_gates:
        gate = circuit_ir.gate_list[suspect_gate_index]
        target_qubits = set(gate.qubits)

        features.suspect_gate_type_encoded = GATE_TYPE_ENCODING.get(gate.name, 0)
        features.relative_position = gate.position / max(1, n_gates)
        features.relative_depth = gate.depth_layer / max(1, circuit_ir.depth)
        features.suspect_num_qubits = gate.num_qubits
        features.has_parameters = gate.is_parameterized
        features.is_controlled = gate.is_controlled
        features.is_entangling = gate.is_entangling

        window = 2
        start = max(0, suspect_gate_index - window)
        end = min(n_gates, suspect_gate_index + window + 1)
        features.local_gate_density = (end - start) / max(1, n_gates)

        # Previous/next gates sharing at least one qubit with suspect gate
        prev_enc = 0
        for j in range(suspect_gate_index - 1, -1, -1):
            if target_qubits & set(circuit_ir.gate_list[j].qubits):
                prev_enc = GATE_TYPE_ENCODING.get(circuit_ir.gate_list[j].name, 0)
                break
        next_enc = 0
        for j in range(suspect_gate_index + 1, n_gates):
            if target_qubits & set(circuit_ir.gate_list[j].qubits):
                next_enc = GATE_TYPE_ENCODING.get(circuit_ir.gate_list[j].name, 0)
                break
        features.prev_same_qubit_gate_encoded = prev_enc
        features.next_same_qubit_gate_encoded = next_enc

        ent_neighbors = sum(
            1
            for j in range(max(0, suspect_gate_index - 3), min(n_gates, suspect_gate_index + 4))
            if j != suspect_gate_index
            and circuit_ir.gate_list[j].is_entangling
            and (target_qubits & set(circuit_ir.gate_list[j].qubits))
        )
        features.same_qubit_entangling_neighbors = ent_neighbors

    # Quantum oracle & SBFL fault-characterization signals
    if fault is not None:
        features.suspiciousness_score = fault.suspiciousness_score
        features.output_deviation = fault.output_deviation
        features.hellinger_distance = fault.hellinger_distance
        features.kl_divergence = fault.kl_divergence
        features.sbfl_delta_fidelity = fault.sbfl_delta_fidelity
        features.sbfl_abs_impact = fault.sbfl_abs_impact

    return features
