"""In-place repair operator implementations for DHṚTI.

Each operator modifies a faulty quantum circuit at the targeted gate
slot while preserving topological gate ordering and measurements.
"""

from __future__ import annotations

import random
from typing import Optional

import numpy as np
from qiskit.circuit import ClassicalRegister, Measure, QuantumCircuit

from dhriti.core.circuit_ir import CircuitIR
from dhriti.core.circuit_ops import (
    SINGLE_QUBIT_FIXED_GATES,
    SINGLE_QUBIT_ROTATION_GATES,
    TWO_QUBIT_FIXED_GATES,
    build_gate,
    extract_sequence,
    is_supported_parameterized_gate,
    rebuild_from_sequence,
    seq_pos_for_gate,
)
from dhriti.core.fault import RepairCandidate, RepairOperator

SINGLE_QUBIT_GATES = SINGLE_QUBIT_FIXED_GATES
TWO_QUBIT_GATES = TWO_QUBIT_FIXED_GATES
ROTATION_GATES = SINGLE_QUBIT_ROTATION_GATES


def apply_repair(
    circuit: QuantumCircuit,
    circuit_ir: CircuitIR,
    candidate: RepairCandidate,
    rng: Optional[random.Random] = None,
) -> Optional[QuantumCircuit]:
    """Apply a repair operator at candidate.target_gate_index in place."""
    rng = rng or random.Random(42)

    try:
        op = candidate.operator
        idx = candidate.target_gate_index

        if op == RepairOperator.GATE_REPLACEMENT:
            return _gate_replacement(circuit, circuit_ir, idx, candidate.details, rng)
        if op == RepairOperator.GATE_DELETION:
            return _gate_deletion(circuit, circuit_ir, idx)
        if op == RepairOperator.GATE_INSERTION:
            return _gate_insertion(circuit, circuit_ir, idx, candidate.details, rng)
        if op == RepairOperator.PARAMETER_MODIFICATION:
            return _parameter_modification(circuit, circuit_ir, idx, candidate.details, rng)
        if op == RepairOperator.QUBIT_REASSIGNMENT:
            return _qubit_reassignment(circuit, circuit_ir, idx, candidate.details, rng)
        if op == RepairOperator.CONTROL_TARGET_SWAP:
            return _control_target_swap(circuit, circuit_ir, idx, candidate.details)
        if op == RepairOperator.GATE_ORDER_SWAP:
            return _gate_order_swap(circuit, circuit_ir, idx, candidate.details)
        if op == RepairOperator.MEASUREMENT_CORRECTION:
            return _measurement_correction(circuit, idx, candidate.details, rng)
        return None
    except Exception:
        return None


def _gate_replacement(
    circuit: QuantumCircuit,
    circuit_ir: CircuitIR,
    gate_index: int,
    details: dict,
    rng: random.Random,
) -> Optional[QuantumCircuit]:
    """Replace a gate in-place with another gate of the same arity."""
    if gate_index < 0 or gate_index >= len(circuit_ir.gate_list):
        return None

    gate = circuit_ir.gate_list[gate_index]
    sequence, _ = extract_sequence(circuit)
    seq_pos = seq_pos_for_gate(sequence, gate_index)
    if seq_pos is None:
        return None

    replacement = details.get("replacement_gate")
    if not replacement:
        if gate.num_qubits == 1:
            candidates = [
                g for g in SINGLE_QUBIT_FIXED_GATES + SINGLE_QUBIT_ROTATION_GATES
                if g != gate.name
            ]
        elif gate.num_qubits == 2:
            candidates = [g for g in TWO_QUBIT_FIXED_GATES if g != gate.name]
        else:
            return None
        replacement = rng.choice(candidates) if candidates else gate.name

    param = details.get("new_param", rng.uniform(0, 2 * np.pi))
    new_op = build_gate(replacement, [param])
    if new_op is None or new_op.num_qubits != gate.num_qubits:
        return None

    new_seq = list(sequence)
    _, g_idx, _, q_indices, c_indices = new_seq[seq_pos]
    new_seq[seq_pos] = ("gate", g_idx, new_op, q_indices, c_indices)
    return rebuild_from_sequence(circuit, new_seq)


def _gate_deletion(
    circuit: QuantumCircuit,
    circuit_ir: CircuitIR,
    gate_index: int,
) -> Optional[QuantumCircuit]:
    """Remove the targeted gate in-place."""
    if gate_index < 0 or gate_index >= len(circuit_ir.gate_list):
        return None

    sequence, _ = extract_sequence(circuit)
    seq_pos = seq_pos_for_gate(sequence, gate_index)
    if seq_pos is None:
        return None

    new_seq = list(sequence)
    new_seq.pop(seq_pos)
    return rebuild_from_sequence(circuit, new_seq)


def _gate_insertion(
    circuit: QuantumCircuit,
    circuit_ir: CircuitIR,
    gate_index: int,
    details: dict,
    rng: random.Random,
) -> Optional[QuantumCircuit]:
    """Insert a gate at the specified gate slot (before or after gate_index)."""
    sequence, n_gates = extract_sequence(circuit)
    if n_gates == 0:
        insert_pos = 0
    else:
        clamped_idx = max(0, min(gate_index, n_gates - 1))
        seq_pos = seq_pos_for_gate(sequence, clamped_idx)
        if seq_pos is None:
            return None
        offset = int(details.get("offset", 0))
        insert_pos = seq_pos + (1 if offset > 0 else 0)

    gate_to_insert = details.get("insert_gate") or rng.choice(SINGLE_QUBIT_FIXED_GATES)
    insert_qubits = details.get("insert_qubits")
    param = details.get("new_param", rng.uniform(0, 2 * np.pi))

    new_op = build_gate(gate_to_insert, [param])
    if new_op is None:
        return None

    if insert_qubits is None:
        if new_op.num_qubits == 1:
            q = details.get("insert_qubit")
            if q is None:
                if 0 <= gate_index < len(circuit_ir.gate_list):
                    q = rng.choice(circuit_ir.gate_list[gate_index].qubits)
                else:
                    q = rng.randint(0, circuit.num_qubits - 1)
            insert_qubits = [int(q)]
        elif new_op.num_qubits == 2:
            if circuit.num_qubits < 2:
                return None
            q0 = rng.randint(0, circuit.num_qubits - 1)
            q1 = rng.choice([q for q in range(circuit.num_qubits) if q != q0])
            insert_qubits = [q0, q1]
        else:
            return None

    if len(insert_qubits) != new_op.num_qubits:
        return None
    if any(q < 0 or q >= circuit.num_qubits for q in insert_qubits):
        return None
    if len(set(insert_qubits)) != len(insert_qubits):
        return None

    new_seq = list(sequence)
    new_seq.insert(insert_pos, ("gate", None, new_op, list(insert_qubits), []))
    return rebuild_from_sequence(circuit, new_seq)


def _parameter_modification(
    circuit: QuantumCircuit,
    circuit_ir: CircuitIR,
    gate_index: int,
    details: dict,
    rng: random.Random,
) -> Optional[QuantumCircuit]:
    """Modify the rotation/phase parameter of a parameterized gate in place."""
    if gate_index < 0 or gate_index >= len(circuit_ir.gate_list):
        return None

    gate = circuit_ir.gate_list[gate_index]
    if not gate.is_parameterized or not is_supported_parameterized_gate(gate.name):
        return None

    sequence, _ = extract_sequence(circuit)
    seq_pos = seq_pos_for_gate(sequence, gate_index)
    if seq_pos is None:
        return None

    new_param = float(details.get("new_param", rng.uniform(0, 2 * np.pi)))
    new_op = build_gate(gate.name, [new_param])
    if new_op is None:
        return None

    new_seq = list(sequence)
    _, g_idx, _, q_indices, c_indices = new_seq[seq_pos]
    new_seq[seq_pos] = ("gate", g_idx, new_op, q_indices, c_indices)
    return rebuild_from_sequence(circuit, new_seq)


def _qubit_reassignment(
    circuit: QuantumCircuit,
    circuit_ir: CircuitIR,
    gate_index: int,
    details: dict,
    rng: random.Random,
) -> Optional[QuantumCircuit]:
    """Reassign a gate's qubit(s) in-place."""
    if gate_index < 0 or gate_index >= len(circuit_ir.gate_list):
        return None

    gate = circuit_ir.gate_list[gate_index]
    available = [q for q in range(circuit.num_qubits) if q not in gate.qubits]
    if not available:
        return None

    sequence, _ = extract_sequence(circuit)
    seq_pos = seq_pos_for_gate(sequence, gate_index)
    if seq_pos is None:
        return None

    new_qubits = details.get("new_qubits")
    if new_qubits is None:
        new_qubit = details.get("new_qubit")
        if new_qubit is None or new_qubit in gate.qubits:
            new_qubit = rng.choice(available)
        if gate.num_qubits == 1:
            new_qubits = [int(new_qubit)]
        elif gate.num_qubits == 2:
            old_qubits = list(gate.qubits)
            replace_idx = int(details.get("replace_slot", rng.randint(0, 1)))
            old_qubits[replace_idx % 2] = int(new_qubit)
            new_qubits = old_qubits
        else:
            return None

    if len(new_qubits) != gate.num_qubits or len(set(new_qubits)) != len(new_qubits):
        return None

    new_seq = list(sequence)
    _, g_idx, op, _, c_indices = new_seq[seq_pos]
    new_seq[seq_pos] = ("gate", g_idx, op, list(new_qubits), c_indices)
    return rebuild_from_sequence(circuit, new_seq)


def _control_target_swap(
    circuit: QuantumCircuit,
    circuit_ir: CircuitIR,
    gate_index: int,
    details: Optional[dict] = None,
) -> Optional[QuantumCircuit]:
    """Swap control/target qubits of a controlled gate in place."""
    if gate_index < 0 or gate_index >= len(circuit_ir.gate_list):
        return None

    gate = circuit_ir.gate_list[gate_index]
    if not gate.is_controlled or len(gate.qubits) < 2:
        return None

    sequence, _ = extract_sequence(circuit)
    seq_pos = seq_pos_for_gate(sequence, gate_index)
    if seq_pos is None:
        return None

    details = details or {}
    _, g_idx, op, q_indices, c_indices = sequence[seq_pos]
    if len(q_indices) == 2:
        swapped = [q_indices[1], q_indices[0]]
    elif len(q_indices) == 3:
        mode = details.get("ccx_mode", "reverse")
        if mode == "cycle":
            swapped = [q_indices[2], q_indices[0], q_indices[1]]
        else:
            swapped = [q_indices[2], q_indices[1], q_indices[0]]
    else:
        return None

    new_seq = list(sequence)
    new_seq[seq_pos] = ("gate", g_idx, op, swapped, c_indices)
    return rebuild_from_sequence(circuit, new_seq)


def _gate_order_swap(
    circuit: QuantumCircuit,
    circuit_ir: CircuitIR,
    gate_index: int,
    details: dict,
) -> Optional[QuantumCircuit]:
    """Swap two mutable gates in-place at their exact topological positions."""
    n_gates = len(circuit_ir.gate_list)
    swap_with = int(details.get("swap_with", gate_index + 1))
    if (
        gate_index < 0
        or swap_with < 0
        or gate_index >= n_gates
        or swap_with >= n_gates
        or gate_index == swap_with
    ):
        return None

    sequence, _ = extract_sequence(circuit)
    pos_a = seq_pos_for_gate(sequence, gate_index)
    pos_b = seq_pos_for_gate(sequence, swap_with)
    if pos_a is None or pos_b is None:
        return None

    new_seq = list(sequence)
    new_seq[pos_a], new_seq[pos_b] = new_seq[pos_b], new_seq[pos_a]
    return rebuild_from_sequence(circuit, new_seq)


def _measurement_correction(
    circuit: QuantumCircuit,
    gate_index: int,
    details: dict,
    rng: random.Random,
) -> Optional[QuantumCircuit]:
    """Correct measurement operations or classical bit mappings in place."""
    strategy = details.get("strategy", "reverse")
    sequence, _ = extract_sequence(circuit)
    meas_positions = [
        pos for pos, item in enumerate(sequence)
        if item[0] == "meta" and item[2].name == "measure"
    ]

    if strategy == "reverse":
        if len(meas_positions) < 2:
            return None
        new_seq = list(sequence)
        c_targets = [new_seq[pos][4][0] for pos in meas_positions]
        reversed_c = list(reversed(c_targets))
        if reversed_c == c_targets:
            return None
        for pos, new_c in zip(meas_positions, reversed_c):
            tag, g_idx, op, q_idx, _ = new_seq[pos]
            new_seq[pos] = (tag, g_idx, op, q_idx, [new_c])
        return rebuild_from_sequence(circuit, new_seq)

    if strategy == "swap_pair":
        if len(meas_positions) < 2:
            return None
        i = int(details.get("pair_a", 0)) % len(meas_positions)
        j = int(details.get("pair_b", 1)) % len(meas_positions)
        if i == j:
            return None
        new_seq = list(sequence)
        pa, pb = meas_positions[i], meas_positions[j]
        new_seq[pa] = (*new_seq[pa][:4], new_seq[pb][4])
        new_seq[pb] = (*new_seq[pb][:4], sequence[pa][4])
        return rebuild_from_sequence(circuit, new_seq)

    if strategy == "add":
        measured_qubits = {sequence[pos][3][0] for pos in meas_positions}
        unmeasured = [q for q in range(circuit.num_qubits) if q not in measured_qubits]
        if not unmeasured:
            return None
        qubit = int(details.get("qubit", rng.choice(unmeasured)))
        new_circuit = circuit.copy()
        cr = ClassicalRegister(1, f"repair_c{qubit}")
        new_circuit.add_register(cr)
        new_circuit.measure(new_circuit.qubits[qubit], cr[0])
        return new_circuit

    if strategy == "remove":
        if not meas_positions:
            return None
        new_seq = list(sequence)
        drop_pos = meas_positions[int(details.get("meas_idx", 0)) % len(meas_positions)]
        new_seq.pop(drop_pos)
        return rebuild_from_sequence(circuit, new_seq)

    return None
