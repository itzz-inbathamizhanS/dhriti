"""In-place mutation operator framework for benchmark generation.

Systematically introduces faults at exact topological gate locations
while keeping measurements intact and ensuring fault_location strictly
indexes into CircuitIR.gate_list of the mutated circuit.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Optional

import numpy as np
from qiskit.circuit import QuantumCircuit

from dhriti.core.circuit_ir import META_OPS
from dhriti.core.circuit_ops import (
    build_gate,
    extract_sequence,
    is_supported_parameterized_gate,
    rebuild_from_sequence,
    seq_pos_for_gate,
)
from dhriti.core.fault import FaultType, RepairOperator


@dataclass
class MutationResult:
    """Result of applying a mutation to a circuit."""

    original: QuantumCircuit
    mutated: QuantumCircuit
    fault_type: FaultType
    fault_location: int  # 0-based index in mutated CircuitIR.gate_list
    ground_truth_repair: RepairOperator
    mutation_details: dict


FAULT_TO_REPAIR: dict[FaultType, RepairOperator] = {
    FaultType.MISSING_GATE: RepairOperator.GATE_INSERTION,
    FaultType.EXTRA_GATE: RepairOperator.GATE_DELETION,
    FaultType.WRONG_GATE: RepairOperator.GATE_REPLACEMENT,
    FaultType.WRONG_QUBIT: RepairOperator.QUBIT_REASSIGNMENT,
    FaultType.WRONG_PARAMETER: RepairOperator.PARAMETER_MODIFICATION,
    FaultType.WRONG_CONTROL: RepairOperator.CONTROL_TARGET_SWAP,
    FaultType.WRONG_TARGET: RepairOperator.CONTROL_TARGET_SWAP,
    FaultType.WRONG_GATE_ORDER: RepairOperator.GATE_ORDER_SWAP,
    FaultType.WRONG_MEASUREMENT: RepairOperator.MEASUREMENT_CORRECTION,
}


class MutationEngine:
    """Generates faulty quantum circuits via in-place controlled mutations."""

    def __init__(self, seed: int = 42):
        self.rng = random.Random(seed)
        self.np_rng = np.random.RandomState(seed)

    def mutate(
        self,
        circuit: QuantumCircuit,
        fault_type: Optional[FaultType] = None,
    ) -> Optional[MutationResult]:
        """Apply a single in-place mutation to a circuit."""
        if fault_type is None:
            choices = [
                FaultType.WRONG_GATE,
                FaultType.MISSING_GATE,
                FaultType.EXTRA_GATE,
                FaultType.WRONG_PARAMETER,
                FaultType.WRONG_QUBIT,
                FaultType.WRONG_CONTROL,
                FaultType.WRONG_GATE_ORDER,
            ]
            fault_type = self.rng.choice(choices)

        sequence, n_gates = extract_sequence(circuit)
        if n_gates == 0:
            return None

        if fault_type == FaultType.WRONG_GATE:
            return self._wrong_gate(circuit, sequence, n_gates)
        if fault_type == FaultType.MISSING_GATE:
            return self._missing_gate(circuit, sequence, n_gates)
        if fault_type == FaultType.EXTRA_GATE:
            return self._extra_gate(circuit, sequence, n_gates)
        if fault_type == FaultType.WRONG_PARAMETER:
            return self._wrong_parameter(circuit, sequence)
        if fault_type == FaultType.WRONG_QUBIT:
            return self._wrong_qubit(circuit, sequence)
        if fault_type == FaultType.WRONG_CONTROL:
            return self._wrong_control(circuit, sequence)
        if fault_type == FaultType.WRONG_GATE_ORDER:
            return self._wrong_gate_order(circuit, sequence, n_gates)
        return None

    def _wrong_gate(self, circuit, sequence, n_gates) -> Optional[MutationResult]:
        """Replace a gate in-place with a different gate of the same arity."""
        target_idx = self.rng.randrange(n_gates)
        seq_pos = seq_pos_for_gate(sequence, target_idx)
        if seq_pos is None:
            return None

        _, g_idx, op, q_indices, c_indices = sequence[seq_pos]
        single_gates = ["h", "x", "y", "z", "s", "t"]
        two_gates = ["cx", "cz", "swap"]

        if len(q_indices) == 1:
            candidates = [g for g in single_gates if g != op.name]
            new_name = self.rng.choice(candidates)
        elif len(q_indices) == 2:
            candidates = [g for g in two_gates if g != op.name]
            new_name = self.rng.choice(candidates)
        else:
            return None

        new_op = build_gate(new_name)
        if new_op is None:
            return None

        new_seq = list(sequence)
        new_seq[seq_pos] = ("gate", g_idx, new_op, q_indices, c_indices)
        mutated = rebuild_from_sequence(circuit, new_seq)

        return MutationResult(
            original=circuit,
            mutated=mutated,
            fault_type=FaultType.WRONG_GATE,
            fault_location=target_idx,
            ground_truth_repair=RepairOperator.GATE_REPLACEMENT,
            mutation_details={
                "original_gate": op.name,
                "replacement_gate": new_name,
            },
        )

    def _missing_gate(self, circuit, sequence, n_gates) -> Optional[MutationResult]:
        """Delete a gate in-place; fault_location points to adjacent slot in mutated."""
        if n_gates < 2:
            return None
        target_idx = self.rng.randrange(n_gates)
        seq_pos = seq_pos_for_gate(sequence, target_idx)
        if seq_pos is None:
            return None

        removed_name = sequence[seq_pos][2].name
        new_seq = list(sequence)
        new_seq.pop(seq_pos)
        mutated = rebuild_from_sequence(circuit, new_seq)

        mutated_n_gates = n_gates - 1
        adj_location = min(target_idx, mutated_n_gates - 1)

        return MutationResult(
            original=circuit,
            mutated=mutated,
            fault_type=FaultType.MISSING_GATE,
            fault_location=adj_location,
            ground_truth_repair=RepairOperator.GATE_INSERTION,
            mutation_details={
                "removed_gate": removed_name,
                "removed_index": target_idx,
            },
        )

    def _extra_gate(self, circuit, sequence, n_gates) -> Optional[MutationResult]:
        """Insert a spurious single-qubit gate in-place at a valid gate slot."""
        insert_gate_idx = self.rng.randint(0, max(0, n_gates - 1))
        seq_pos = seq_pos_for_gate(sequence, insert_gate_idx)
        if seq_pos is None:
            return None

        gate_name = self.rng.choice(["h", "x", "y", "z", "s", "t"])
        qubit = self.rng.randrange(circuit.num_qubits)
        new_op = build_gate(gate_name)
        if new_op is None:
            return None

        new_seq = list(sequence)
        new_seq.insert(seq_pos, ("gate", None, new_op, [qubit], []))
        mutated = rebuild_from_sequence(circuit, new_seq)

        return MutationResult(
            original=circuit,
            mutated=mutated,
            fault_type=FaultType.EXTRA_GATE,
            fault_location=insert_gate_idx,
            ground_truth_repair=RepairOperator.GATE_DELETION,
            mutation_details={"added_gate": gate_name, "qubit": qubit},
        )

    def _wrong_parameter(self, circuit, sequence) -> Optional[MutationResult]:
        """Perturb a parameterized gate's angle in-place."""
        param_items = [
            (pos, item) for pos, item in enumerate(sequence)
            if item[0] == "gate"
            and item[2].params
            and is_supported_parameterized_gate(item[2].name)
        ]
        if not param_items:
            return None

        seq_pos, (_, gate_idx, op, q_indices, c_indices) = self.rng.choice(param_items)
        old_param = float(op.params[0])
        shift = float(self.np_rng.uniform(0.3, np.pi))
        new_param = (old_param + shift) % (2 * np.pi)
        new_op = build_gate(op.name, [new_param])
        if new_op is None:
            return None

        new_seq = list(sequence)
        new_seq[seq_pos] = ("gate", gate_idx, new_op, q_indices, c_indices)
        mutated = rebuild_from_sequence(circuit, new_seq)

        return MutationResult(
            original=circuit,
            mutated=mutated,
            fault_type=FaultType.WRONG_PARAMETER,
            fault_location=int(gate_idx),
            ground_truth_repair=RepairOperator.PARAMETER_MODIFICATION,
            mutation_details={
                "gate": op.name,
                "old_param": old_param,
                "new_param": new_param,
            },
        )

    def _wrong_qubit(self, circuit, sequence) -> Optional[MutationResult]:
        """Reassign a single-qubit gate to another qubit in-place."""
        if circuit.num_qubits < 2:
            return None
        single_items = [
            (pos, item) for pos, item in enumerate(sequence)
            if item[0] == "gate" and len(item[3]) == 1
        ]
        if not single_items:
            return None

        seq_pos, (_, gate_idx, op, q_indices, c_indices) = self.rng.choice(single_items)
        old_qubit = q_indices[0]
        new_qubit = self.rng.choice(
            [q for q in range(circuit.num_qubits) if q != old_qubit]
        )

        new_seq = list(sequence)
        new_seq[seq_pos] = ("gate", gate_idx, op, [new_qubit], c_indices)
        mutated = rebuild_from_sequence(circuit, new_seq)

        return MutationResult(
            original=circuit,
            mutated=mutated,
            fault_type=FaultType.WRONG_QUBIT,
            fault_location=int(gate_idx),
            ground_truth_repair=RepairOperator.QUBIT_REASSIGNMENT,
            mutation_details={
                "gate": op.name,
                "old_qubit": old_qubit,
                "new_qubit": new_qubit,
            },
        )

    def _wrong_control(self, circuit, sequence) -> Optional[MutationResult]:
        """Swap control and target qubits of a controlled gate in-place."""
        ctrl_items = [
            (pos, item) for pos, item in enumerate(sequence)
            if item[0] == "gate"
            and len(item[3]) == 2
            and item[2].name.startswith("c")
        ]
        if not ctrl_items:
            return None

        seq_pos, (_, gate_idx, op, q_indices, c_indices) = self.rng.choice(ctrl_items)
        q0, q1 = q_indices[0], q_indices[1]

        new_seq = list(sequence)
        new_seq[seq_pos] = ("gate", gate_idx, op, [q1, q0], c_indices)
        mutated = rebuild_from_sequence(circuit, new_seq)

        return MutationResult(
            original=circuit,
            mutated=mutated,
            fault_type=FaultType.WRONG_CONTROL,
            fault_location=int(gate_idx),
            ground_truth_repair=RepairOperator.CONTROL_TARGET_SWAP,
            mutation_details={
                "gate": op.name,
                "original_control": q0,
                "original_target": q1,
            },
        )

    def _wrong_gate_order(self, circuit, sequence, n_gates) -> Optional[MutationResult]:
        """Swap two adjacent mutable gates sharing a qubit in-place."""
        if n_gates < 2:
            return None
        gate_positions = [
            pos for pos, item in enumerate(sequence) if item[0] == "gate"
        ]
        candidate_pairs: list[tuple[int, int]] = []
        for idx in range(len(gate_positions) - 1):
            p1, p2 = gate_positions[idx], gate_positions[idx + 1]
            # Only adjacent if no non-barrier/meta separates them and they share a qubit
            if set(sequence[p1][3]) & set(sequence[p2][3]):
                candidate_pairs.append((p1, p2))

        if not candidate_pairs:
            return None

        p1, p2 = self.rng.choice(candidate_pairs)
        g1 = sequence[p1]
        g2 = sequence[p2]

        new_seq = list(sequence)
        new_seq[p1], new_seq[p2] = new_seq[p2], new_seq[p1]
        mutated = rebuild_from_sequence(circuit, new_seq)

        return MutationResult(
            original=circuit,
            mutated=mutated,
            fault_type=FaultType.WRONG_GATE_ORDER,
            fault_location=int(g1[1]),
            ground_truth_repair=RepairOperator.GATE_ORDER_SWAP,
            mutation_details={
                "gate1": g1[2].name,
                "gate2": g2[2].name,
                "position": int(g1[1]),
            },
        )
