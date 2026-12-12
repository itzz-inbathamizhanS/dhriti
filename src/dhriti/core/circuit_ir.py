"""Circuit intermediate representation for DHṚTI.

Wraps Qiskit's QuantumCircuit and DAGCircuit to provide a unified
representation for fault analysis, feature extraction, and repair.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from qiskit.circuit import QuantumCircuit
from qiskit.converters import circuit_to_dag, dag_to_circuit
from qiskit.dagcircuit import DAGCircuit

META_OPS = frozenset({"barrier", "measure", "reset"})

CONTROLLED_OPS = frozenset({
    "cx", "cy", "cz", "ch", "cp", "cu", "cu1", "cu2", "cu3",
    "crx", "cry", "crz", "cs", "csx", "ccx", "cswap", "mcx", "rzz",
})


@dataclass
class GateInfo:
    """Metadata for a single non-metadata gate in the circuit."""

    name: str
    qubits: list[int]
    params: list[float]
    depth_layer: int
    position: int  # 0-based index in CircuitIR.gate_list
    is_parameterized: bool = False
    is_controlled: bool = False
    is_entangling: bool = False

    @property
    def num_qubits(self) -> int:
        return len(self.qubits)


@dataclass
class CircuitIR:
    """Intermediate representation of a quantum circuit.

    Provides both the high-level QuantumCircuit and the DAG
    representation, along with extracted structural metadata.
    """

    circuit: QuantumCircuit
    dag: DAGCircuit
    num_qubits: int
    depth: int
    gate_list: list[GateInfo] = field(default_factory=list)
    gate_type_counts: dict[str, int] = field(default_factory=dict)
    total_gate_count: int = 0
    parameter_count: int = 0
    measurement_count: int = 0

    @classmethod
    def from_circuit(cls, circuit: QuantumCircuit) -> CircuitIR:
        """Create CircuitIR from a Qiskit QuantumCircuit."""
        dag = circuit_to_dag(circuit)
        qubit_index = {q: idx for idx, q in enumerate(circuit.qubits)}

        # Map each DAG node ID to its exact DAG layer index.
        node_layer_map: dict[int, int] = {}
        for layer_idx, layer in enumerate(dag.layers()):
            for layer_node in layer["graph"].op_nodes():
                node_layer_map[id(layer_node)] = layer_idx

        gate_list: list[GateInfo] = []
        gate_type_counts: dict[str, int] = {}
        parameter_count = 0
        measurement_count = 0

        for node in dag.topological_op_nodes():
            if node.op.name == "measure":
                measurement_count += 1
                continue
            if node.op.name in META_OPS:
                continue

            qubit_indices = [qubit_index[q] for q in node.qargs]
            params = [float(p) for p in node.op.params] if node.op.params else []
            is_param = len(params) > 0
            is_entangling = len(qubit_indices) > 1
            is_controlled = (
                node.op.name in CONTROLLED_OPS
                or (node.op.name.startswith("c") and is_entangling)
            )

            gate_info = GateInfo(
                name=node.op.name,
                qubits=qubit_indices,
                params=params,
                depth_layer=node_layer_map.get(id(node), 0),
                position=len(gate_list),
                is_parameterized=is_param,
                is_controlled=is_controlled,
                is_entangling=is_entangling,
            )
            gate_list.append(gate_info)
            gate_type_counts[node.op.name] = gate_type_counts.get(node.op.name, 0) + 1
            if is_param:
                parameter_count += len(params)

        return cls(
            circuit=circuit,
            dag=dag,
            num_qubits=circuit.num_qubits,
            depth=circuit.depth(),
            gate_list=gate_list,
            gate_type_counts=gate_type_counts,
            total_gate_count=len(gate_list),
            parameter_count=parameter_count,
            measurement_count=measurement_count,
        )

    def to_circuit(self) -> QuantumCircuit:
        """Convert back to a Qiskit QuantumCircuit."""
        return dag_to_circuit(self.dag)
