"""Spectrum-based fault localization for quantum circuits.

Computes per-gate suspiciousness scores from single-gate removal
mutants, capturing both fidelity recovery (delta_fidelity) and
causal output sensitivity (abs_impact).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from qiskit.circuit import QuantumCircuit
from qiskit.converters import circuit_to_dag, dag_to_circuit

from dhriti.core.circuit_ir import META_OPS, CircuitIR
from dhriti.core.config import DhritiConfig
from dhriti.detection.oracle import TestOracle


@dataclass
class GateSpectrumMetrics:
    """Detailed SBFL measurements for a single gate index."""

    gate_index: int
    score: float
    mutant_fidelity: float
    delta_fidelity: float
    abs_impact: float
    rank: int = 0


@dataclass
class SuspiciousnessResult:
    """Ranked list of suspicious gates with detailed per-gate SBFL metrics."""

    gate_scores: list[tuple[int, float]]  # (gate_index, score) sorted desc
    metric: str = "impact_gain"
    baseline_fidelity: float = 0.0
    baseline_kl: float = 0.0
    baseline_hellinger: float = 0.0
    gate_metrics: dict[int, GateSpectrumMetrics] = field(default_factory=dict)
    oracle_calls: int = 0


class SpectrumLocalizer:
    """Localizes faults using gate-removal spectrum analysis.

    For each non-metadata gate in the circuit, evaluates the mutant obtained
    by removing that gate and measures both:
      - delta_fidelity = F(C_{-g}, E) - F(C, E)
      - abs_impact     = |F(C_{-g}, E) - F(C, E)|

    Positive delta_fidelity directly exposes extraneous or destructive gates,
    while abs_impact separates active faulty/entangled gates from inert ones.
    """

    def __init__(self, config: Optional[DhritiConfig] = None):
        self.config = config or DhritiConfig()
        self.oracle = TestOracle(config=self.config)

    def localize(
        self,
        circuit_ir: CircuitIR,
        expected_distribution: dict[str, float],
        metric: str = "impact_gain",
        baseline_fidelity: Optional[float] = None,
    ) -> SuspiciousnessResult:
        """Compute suspiciousness scores for all gates in circuit_ir."""
        calls_before = self.oracle.oracle_calls

        base_res = self.oracle.compare(circuit_ir.circuit, expected_distribution)
        base_f = baseline_fidelity if baseline_fidelity is not None else base_res.fidelity

        raw_metrics: list[GateSpectrumMetrics] = []
        for idx in range(len(circuit_ir.gate_list)):
            mutant = self._remove_gate(circuit_ir.circuit, idx)
            if mutant is None:
                raw_metrics.append(
                    GateSpectrumMetrics(
                        gate_index=idx,
                        score=0.0,
                        mutant_fidelity=base_f,
                        delta_fidelity=0.0,
                        abs_impact=0.0,
                    )
                )
                continue

            res = self.oracle.compare(mutant, expected_distribution)
            delta_f = res.fidelity - base_f
            abs_imp = abs(delta_f)

            if metric == "fidelity":
                score = res.fidelity
            elif metric == "delta":
                score = max(0.0, delta_f)
            else:
                # Combined quantum suspiciousness: fidelity gain + causal sensitivity
                score = max(0.0, delta_f) + 0.35 * abs_imp

            raw_metrics.append(
                GateSpectrumMetrics(
                    gate_index=idx,
                    score=float(score),
                    mutant_fidelity=float(res.fidelity),
                    delta_fidelity=float(delta_f),
                    abs_impact=float(abs_imp),
                )
            )

        raw_metrics.sort(key=lambda m: m.score, reverse=True)
        gate_scores: list[tuple[int, float]] = []
        gate_metrics: dict[int, GateSpectrumMetrics] = {}
        for rank_idx, m in enumerate(raw_metrics):
            m.rank = rank_idx
            gate_scores.append((m.gate_index, m.score))
            gate_metrics[m.gate_index] = m

        return SuspiciousnessResult(
            gate_scores=gate_scores,
            metric=metric,
            baseline_fidelity=float(base_f),
            baseline_kl=float(base_res.kl_divergence),
            baseline_hellinger=float(base_res.hellinger_distance),
            gate_metrics=gate_metrics,
            oracle_calls=self.oracle.oracle_calls - calls_before,
        )

    def _remove_gate(
        self,
        circuit: QuantumCircuit,
        gate_index: int,
    ) -> Optional[QuantumCircuit]:
        """Return a copy of circuit with the gate_index-th mutable gate removed."""
        try:
            dag = circuit_to_dag(circuit)
            non_meta = [
                n for n in dag.topological_op_nodes()
                if n.op.name not in META_OPS
            ]
            if gate_index < 0 or gate_index >= len(non_meta):
                return None
            dag.remove_op_node(non_meta[gate_index])
            return dag_to_circuit(dag)
        except Exception:
            return None

    def get_top_suspects(
        self,
        result: SuspiciousnessResult,
        k: Optional[int] = None,
    ) -> list[tuple[int, float]]:
        """Return the top-k most suspicious gates."""
        k = k or self.config.top_k_locations
        return result.gate_scores[:k]
