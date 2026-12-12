"""Test oracle for fault detection.

Compares the output distribution of a quantum circuit against
an expected reference distribution to detect faults.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np
from qiskit.circuit import QuantumCircuit
from qiskit.converters import circuit_to_dag, dag_to_circuit
from qiskit.primitives import StatevectorSampler

from dhriti.core.config import DhritiConfig


@dataclass
class OracleResult:
    """Result of an oracle comparison."""

    is_faulty: bool
    fidelity: float  # Bhattacharyya coefficient in [0, 1]
    kl_divergence: float
    hellinger_distance: float
    actual_distribution: dict[str, float]
    expected_distribution: dict[str, float]


def distribution_metrics(
    actual: dict[str, float],
    expected: dict[str, float],
) -> tuple[float, float, float]:
    """Compute (fidelity, kl_divergence, hellinger_distance) between distributions."""
    all_keys = set(actual.keys()) | set(expected.keys())
    fidelity = float(
        sum(
            np.sqrt(max(0.0, actual.get(k, 0.0)) * max(0.0, expected.get(k, 0.0)))
            for k in all_keys
        )
    )
    fidelity = min(1.0, max(0.0, fidelity))
    hellinger = float(np.sqrt(max(0.0, 1.0 - fidelity)))

    epsilon = 1e-10
    kl_div = float(
        sum(
            expected.get(k, epsilon)
            * np.log(
                (expected.get(k, epsilon) + epsilon)
                / (actual.get(k, epsilon) + epsilon)
            )
            for k in all_keys
        )
    )
    return fidelity, max(0.0, kl_div), hellinger


def _has_terminal_measurements(circuit: QuantumCircuit) -> bool:
    """Return True if circuit has final measurements and no post-measure gates."""
    seen_measure = False
    measure_count = 0
    for inst in circuit.data:
        name = inst.operation.name
        if name == "measure":
            seen_measure = True
            measure_count += 1
        elif seen_measure and name != "barrier":
            return False
    return measure_count > 0 and len(circuit.clbits) > 0


class TestOracle:
    """Detects faults by comparing circuit output to expected behavior.

    Tracks the number of simulator executions (oracle_calls) to enable
    fair measurement of repair search efficiency.
    """

    def __init__(self, config: Optional[DhritiConfig] = None):
        self.config = config or DhritiConfig()
        self.sampler = StatevectorSampler(seed=self.config.numpy_seed)
        self.oracle_calls: int = 0

    def reset_call_count(self) -> None:
        """Reset the simulator call counter."""
        self.oracle_calls = 0

    def run_circuit(self, circuit: QuantumCircuit) -> dict[str, float]:
        """Execute a circuit and return the normalized output distribution."""
        if _has_terminal_measurements(circuit):
            meas_circuit = circuit
        else:
            meas_circuit = circuit.remove_final_measurements(inplace=False)
            dag = circuit_to_dag(meas_circuit)
            for node in list(dag.topological_op_nodes()):
                if node.op.name == "measure":
                    dag.remove_op_node(node)
            meas_circuit = dag_to_circuit(dag)
            meas_circuit.measure_all()

        self.oracle_calls += 1
        job = self.sampler.run([meas_circuit], shots=self.config.simulator_shots)
        result = job.result()[0]
        counts = result.join_data().get_counts()

        total = sum(counts.values())
        return {k: v / total for k, v in counts.items()}

    def compare(
        self,
        faulty_circuit: QuantumCircuit,
        expected_distribution: dict[str, float],
    ) -> OracleResult:
        """Compare a circuit against the expected output distribution."""
        actual = self.run_circuit(faulty_circuit)
        fidelity, kl_div, hellinger = distribution_metrics(actual, expected_distribution)
        is_faulty = fidelity < self.config.fidelity_threshold

        return OracleResult(
            is_faulty=is_faulty,
            fidelity=fidelity,
            kl_divergence=kl_div,
            hellinger_distance=hellinger,
            actual_distribution=actual,
            expected_distribution=expected_distribution,
        )
