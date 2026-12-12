"""Fault and repair descriptors for DHṚTI."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class FaultType(Enum):
    """Types of quantum program faults (mutation operators)."""

    MISSING_GATE = "missing_gate"
    EXTRA_GATE = "extra_gate"
    WRONG_GATE = "wrong_gate"
    WRONG_QUBIT = "wrong_qubit"
    WRONG_PARAMETER = "wrong_parameter"
    WRONG_CONTROL = "wrong_control"
    WRONG_TARGET = "wrong_target"
    WRONG_GATE_ORDER = "wrong_gate_order"
    WRONG_MEASUREMENT = "wrong_measurement"
    UNKNOWN = "unknown"


class RepairOperator(Enum):
    """Available repair operators representing distinct repair strategies."""

    GATE_REPLACEMENT = "gate_replacement"
    GATE_INSERTION = "gate_insertion"
    GATE_DELETION = "gate_deletion"
    PARAMETER_MODIFICATION = "parameter_modification"
    QUBIT_REASSIGNMENT = "qubit_reassignment"
    CONTROL_TARGET_SWAP = "control_target_swap"
    GATE_ORDER_SWAP = "gate_order_swap"
    MEASUREMENT_CORRECTION = "measurement_correction"


@dataclass
class FaultDescriptor:
    """Describes a detected/suspected fault in a quantum circuit."""

    fault_type: FaultType = FaultType.UNKNOWN
    suspected_gate_index: Optional[int] = None
    suspected_qubit: Optional[int] = None
    suspiciousness_score: float = 0.0
    output_deviation: float = 0.0  # 1.0 - baseline_fidelity
    baseline_fidelity: float = 0.0
    kl_divergence: float = 0.0
    hellinger_distance: float = 0.0
    sbfl_delta_fidelity: float = 0.0  # F(C_{-g}) - F(C)
    sbfl_abs_impact: float = 0.0      # |F(C_{-g}) - F(C)|
    sbfl_rank_norm: float = 0.0       # rank / max(1, total_gates - 1)


@dataclass
class FaultFeatureVector:
    """30-dimensional structural and SBFL fault feature vector for ML selection.

    Contains strictly observable circuit-structural and fault-spectrum
    signals (no ground-truth fault labels or locations).
    """

    # Circuit-level structural features (15)
    num_qubits: int = 0
    circuit_depth: int = 0
    total_gate_count: int = 0
    parameter_count: int = 0
    measurement_count: int = 0
    cx_count: int = 0
    h_count: int = 0
    x_count: int = 0
    rz_count: int = 0
    ry_count: int = 0
    rx_count: int = 0
    t_count: int = 0
    s_count: int = 0
    other_gate_count: int = 0
    entangling_ratio: float = 0.0

    # Local features at suspected gate location (10)
    suspect_gate_type_encoded: int = 0
    relative_position: float = 0.0
    relative_depth: float = 0.0
    suspect_num_qubits: int = 0
    local_gate_density: float = 0.0
    has_parameters: bool = False
    is_controlled: bool = False
    is_entangling: bool = False
    same_qubit_entangling_neighbors: int = 0
    prev_same_qubit_gate_encoded: int = 0
    next_same_qubit_gate_encoded: int = 0

    # Quantum oracle & SBFL signals (6)
    suspiciousness_score: float = 0.0
    output_deviation: float = 0.0
    hellinger_distance: float = 0.0
    kl_divergence: float = 0.0
    sbfl_delta_fidelity: float = 0.0
    sbfl_abs_impact: float = 0.0

    def to_array(self) -> list[float]:
        """Convert to flat 32-dimensional float array for ML model input."""
        return [
            float(self.num_qubits),
            float(self.circuit_depth),
            float(self.total_gate_count),
            float(self.parameter_count),
            float(self.measurement_count),
            float(self.cx_count),
            float(self.h_count),
            float(self.x_count),
            float(self.rz_count),
            float(self.ry_count),
            float(self.rx_count),
            float(self.t_count),
            float(self.s_count),
            float(self.other_gate_count),
            float(self.entangling_ratio),
            float(self.suspect_gate_type_encoded),
            float(self.relative_position),
            float(self.relative_depth),
            float(self.suspect_num_qubits),
            float(self.local_gate_density),
            float(self.has_parameters),
            float(self.is_controlled),
            float(self.is_entangling),
            float(self.same_qubit_entangling_neighbors),
            float(self.prev_same_qubit_gate_encoded),
            float(self.next_same_qubit_gate_encoded),
            float(self.suspiciousness_score),
            float(self.output_deviation),
            float(self.hellinger_distance),
            float(self.kl_divergence),
            float(self.sbfl_delta_fidelity),
            float(self.sbfl_abs_impact),
        ]

    @staticmethod
    def feature_names() -> list[str]:
        """Return ordered feature names matching to_array()."""
        return [
            "num_qubits", "circuit_depth", "total_gate_count",
            "parameter_count", "measurement_count",
            "cx_count", "h_count", "x_count", "rz_count",
            "ry_count", "rx_count", "t_count", "s_count",
            "other_gate_count", "entangling_ratio",
            "suspect_gate_type_encoded", "relative_position",
            "relative_depth", "suspect_num_qubits",
            "local_gate_density", "has_parameters",
            "is_controlled", "is_entangling",
            "same_qubit_entangling_neighbors",
            "prev_same_qubit_gate_encoded",
            "next_same_qubit_gate_encoded",
            "suspiciousness_score", "output_deviation",
            "hellinger_distance", "kl_divergence",
            "sbfl_delta_fidelity", "sbfl_abs_impact",
        ]

    @classmethod
    def from_array(cls, arr: list[float]) -> FaultFeatureVector:
        """Reconstruct FaultFeatureVector from serialized feature array."""
        names = cls.feature_names()
        if len(arr) != len(names):
            raise ValueError(
                f"Expected {len(names)} features, got {len(arr)}."
            )
        bool_fields = {"has_parameters", "is_controlled", "is_entangling"}
        int_fields = {
            "num_qubits", "circuit_depth", "total_gate_count",
            "parameter_count", "measurement_count",
            "cx_count", "h_count", "x_count", "rz_count",
            "ry_count", "rx_count", "t_count", "s_count",
            "other_gate_count", "suspect_gate_type_encoded",
            "suspect_num_qubits", "same_qubit_entangling_neighbors",
            "prev_same_qubit_gate_encoded", "next_same_qubit_gate_encoded",
        }
        kwargs: dict[str, object] = {}
        for name, val in zip(names, arr):
            if name in bool_fields:
                kwargs[name] = bool(val)
            elif name in int_fields:
                kwargs[name] = int(round(val))
            else:
                kwargs[name] = float(val)
        return cls(**kwargs)


@dataclass
class RepairCandidate:
    """A candidate repair to apply to a faulty circuit."""

    operator: RepairOperator
    target_gate_index: int
    confidence: float = 0.0
    details: dict = field(default_factory=dict)


@dataclass
class RepairOutcome:
    """Result of applying a repair candidate."""

    candidate: RepairCandidate
    success: bool = False
    fidelity: float = 0.0
    distribution_similarity: float = 0.0
    compilation_success: bool = False
    execution_success: bool = False
    passes_tests: bool = False
