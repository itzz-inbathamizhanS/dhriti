"""Shared in-place quantum circuit editing utilities for DHṚTI.

Provides position-preserving DAG/circuit reconstruction so mutations
and repair operators edit gates at their exact topological slots while
preserving registers, resets, barriers, and measurements.
"""

from __future__ import annotations

from typing import Optional, Sequence

from qiskit.circuit import Gate, Instruction, QuantumCircuit
from qiskit.circuit.library import (
    CCXGate,
    CHGate,
    CPhaseGate,
    CRXGate,
    CRYGate,
    CRZGate,
    CSwapGate,
    CXGate,
    CYGate,
    CZGate,
    HGate,
    IGate,
    PhaseGate,
    RXGate,
    RYGate,
    RZZGate,
    RZGate,
    SGate,
    SXGate,
    SdgGate,
    SwapGate,
    TGate,
    TdgGate,
    UGate,
    XGate,
    YGate,
    ZGate,
)
from qiskit.converters import circuit_to_dag

from dhriti.core.circuit_ir import META_OPS

SINGLE_QUBIT_FIXED_GATES = ["h", "x", "y", "z", "s", "t", "sdg", "tdg"]
SINGLE_QUBIT_ROTATION_GATES = ["rx", "ry", "rz", "p"]
TWO_QUBIT_FIXED_GATES = ["cx", "cz", "swap", "ch"]
TWO_QUBIT_PARAM_GATES = ["cp", "crx", "cry", "crz", "rzz"]

_FIXED_GATE_CLASSES: dict[str, type[Gate]] = {
    "h": HGate,
    "x": XGate,
    "y": YGate,
    "z": ZGate,
    "s": SGate,
    "t": TGate,
    "sdg": SdgGate,
    "tdg": TdgGate,
    "sx": SXGate,
    "id": IGate,
    "iden": IGate,
    "cx": CXGate,
    "cy": CYGate,
    "cz": CZGate,
    "ch": CHGate,
    "swap": SwapGate,
    "ccx": CCXGate,
    "cswap": CSwapGate,
}

_PARAM_GATE_CLASSES: dict[str, type[Gate]] = {
    "rx": RXGate,
    "ry": RYGate,
    "rz": RZGate,
    "p": PhaseGate,
    "u1": PhaseGate,
    "cp": CPhaseGate,
    "cu1": CPhaseGate,
    "crx": CRXGate,
    "cry": CRYGate,
    "crz": CRZGate,
    "rzz": RZZGate,
}


def build_gate(name: str, params: Optional[Sequence[float]] = None) -> Optional[Gate]:
    """Instantiate a Qiskit Gate object by name and parameter values."""
    lname = name.lower()
    if lname in _FIXED_GATE_CLASSES:
        return _FIXED_GATE_CLASSES[lname]()
    if lname in _PARAM_GATE_CLASSES:
        theta = float(params[0]) if params else 0.0
        return _PARAM_GATE_CLASSES[lname](theta)
    if lname == "u":
        p = [float(v) for v in (params or (0.0, 0.0, 0.0))]
        while len(p) < 3:
            p.append(0.0)
        return UGate(p[0], p[1], p[2])
    return None


def is_supported_parameterized_gate(name: str) -> bool:
    """Return True if DHṚTI can inspect and tune this gate's parameter."""
    return name.lower() in _PARAM_GATE_CLASSES


def extract_sequence(
    circuit: QuantumCircuit,
) -> tuple[list[tuple[str, Optional[int], Instruction, list[int], list[int]]], int]:
    """Extract ordered DAG nodes tagged as ('gate', gate_idx, op, q_idx, c_idx) or ('meta', ...)."""
    dag = circuit_to_dag(circuit)
    qubit_map = {q: idx for idx, q in enumerate(circuit.qubits)}
    clbit_map = {c: idx for idx, c in enumerate(circuit.clbits)}

    sequence: list[tuple[str, Optional[int], Instruction, list[int], list[int]]] = []
    gate_idx = 0
    for node in dag.topological_op_nodes():
        q_indices = [qubit_map[q] for q in node.qargs]
        c_indices = [clbit_map[c] for c in node.cargs]
        if node.op.name in META_OPS:
            sequence.append(("meta", None, node.op, q_indices, c_indices))
        else:
            sequence.append(("gate", gate_idx, node.op, q_indices, c_indices))
            gate_idx += 1
    return sequence, gate_idx


def rebuild_from_sequence(
    template: QuantumCircuit,
    sequence: Sequence[tuple[str, Optional[int], Instruction, list[int], list[int]]],
) -> QuantumCircuit:
    """Rebuild a QuantumCircuit preserving registers, global phase, and exact ordering."""
    rebuilt = QuantumCircuit(
        *template.qregs,
        *template.cregs,
        name=template.name,
        global_phase=template.global_phase,
    )
    for _, _, op, q_indices, c_indices in sequence:
        qargs = [rebuilt.qubits[i] for i in q_indices]
        cargs = [rebuilt.clbits[i] for i in c_indices]
        rebuilt.append(op, qargs, cargs)
    return rebuilt


def seq_pos_for_gate(
    sequence: Sequence[tuple[str, Optional[int], Instruction, list[int], list[int]]],
    gate_index: int,
) -> Optional[int]:
    """Return index inside `sequence` corresponding to mutable gate `gate_index`."""
    for pos, item in enumerate(sequence):
        if item[0] == "gate" and item[1] == gate_index:
            return pos
    return None
