"""Bio-inspired pathway triage and adaptive repair selectors for DHṚTI.

Contains:
1. PathwaySelector: Rule-based biological DNA-repair pathway baseline
   (BER, NER, HR, MMR) used for ablation.
2. BioAdaptiveSelector: Hybrid computational-intelligence selector fusing
   structural pathway feasibility gating, DNA damage-pathway priors,
   ML posterior probabilities, and adaptive immune-memory recall from
   verified repair history.
"""

from __future__ import annotations

from typing import Optional

import numpy as np

from dhriti.core.fault import FaultFeatureVector, RepairOperator
from dhriti.memory.history import RepairHistory
from dhriti.selection.selector import RepairSelector


def _biological_feasibility_mask(
    features: FaultFeatureVector,
) -> dict[RepairOperator, float]:
    """Return hard structural eligibility mask (0.0 if impossible at gate)."""
    mask = {op: 1.0 for op in RepairOperator}
    if not features.has_parameters:
        mask[RepairOperator.PARAMETER_MODIFICATION] = 0.0
    if not features.is_controlled or features.num_qubits < 2:
        mask[RepairOperator.CONTROL_TARGET_SWAP] = 0.0
    if features.num_qubits < 2:
        mask[RepairOperator.QUBIT_REASSIGNMENT] = 0.0
    if features.total_gate_count < 2:
        mask[RepairOperator.GATE_ORDER_SWAP] = 0.0
        mask[RepairOperator.GATE_DELETION] = 0.0
    if features.measurement_count < 2:
        mask[RepairOperator.MEASUREMENT_CORRECTION] = 0.05
    return mask


def _compute_pathway_priors(
    features: FaultFeatureVector,
) -> dict[RepairOperator, float]:
    """Compute normalized damage-type pathway priors over repair operators."""
    scores: dict[RepairOperator, float] = {op: 0.05 for op in RepairOperator}

    # BER (Base Excision Repair): localized single-qubit point damage
    if features.suspect_num_qubits <= 1 and not features.is_entangling:
        if features.has_parameters:
            scores[RepairOperator.PARAMETER_MODIFICATION] += 0.55
            scores[RepairOperator.GATE_REPLACEMENT] += 0.25
        else:
            scores[RepairOperator.GATE_REPLACEMENT] += 0.45
            scores[RepairOperator.QUBIT_REASSIGNMENT] += 0.20

    # NER (Nucleotide Excision Repair): bulky/additive or missing lesion
    if features.sbfl_delta_fidelity > 0.02:
        # Removing the suspect gate actively improved fidelity -> strong excision cue
        scores[RepairOperator.GATE_DELETION] += 0.65
    elif features.local_gate_density > 0.30 or features.output_deviation > 0.40:
        scores[RepairOperator.GATE_INSERTION] += 0.35
        scores[RepairOperator.GATE_DELETION] += 0.25

    # HR (Homologous Recombination): structural/connectivity/entanglement lesions
    if features.is_entangling or features.is_controlled:
        scores[RepairOperator.CONTROL_TARGET_SWAP] += 0.45
        scores[RepairOperator.GATE_ORDER_SWAP] += 0.35
        scores[RepairOperator.GATE_REPLACEMENT] += 0.20

    # MMR (Mismatch Repair): subtle ordering or measurement-bit alignment
    if features.sbfl_abs_impact > 0.01 and features.output_deviation < 0.35:
        scores[RepairOperator.GATE_ORDER_SWAP] += 0.30
        scores[RepairOperator.QUBIT_REASSIGNMENT] += 0.25
    if features.measurement_count >= 2:
        scores[RepairOperator.MEASUREMENT_CORRECTION] += 0.10

    mask = _biological_feasibility_mask(features)
    masked = {op: scores[op] * mask[op] for op in RepairOperator}
    total = sum(masked.values())
    if total <= 0.0:
        return {op: 1.0 / len(RepairOperator) for op in RepairOperator}
    return {op: v / total for op, v in masked.items()}


class PathwaySelector(RepairSelector):
    """Static rule-based bio-inspired pathway triage baseline."""

    def select(
        self, features: FaultFeatureVector
    ) -> list[tuple[RepairOperator, float]]:
        priors = _compute_pathway_priors(features)
        results = list(priors.items())
        results.sort(key=lambda x: x[1], reverse=True)
        return results

    def name(self) -> str:
        return "bio_pathway_triage"


class BioAdaptiveSelector(RepairSelector):
    """Bio-inspired adaptive selector fusing ML, pathway gating, and immune memory.

    Combines:
      1. Structural DNA-pathway feasibility mask (eliminates inapplicable ops).
      2. ML classifier posterior P_ML(op | x).
      3. Biological damage-pathway prior P_bio(op | x).
      4. Online clonal immune memory M(op | x) recalled from RepairHistory.
    """

    def __init__(
        self,
        ml_selector: RepairSelector,
        history: Optional[RepairHistory] = None,
        bio_weight: float = 0.15,
        memory_weight: float = 0.15,
        use_feasibility_mask: bool = True,
    ):
        self.ml_selector = ml_selector
        self.history = history
        self.bio_weight = bio_weight
        self.memory_weight = memory_weight
        self.use_feasibility_mask = use_feasibility_mask

    def _immune_memory_scores(
        self, features: FaultFeatureVector
    ) -> dict[RepairOperator, float]:
        """Compute cosine-similarity clonal recall from prior verified repairs."""
        if self.history is None or self.history.size == 0:
            return {op: 0.0 for op in RepairOperator}

        query = np.array(features.to_array(), dtype=float)
        q_norm = np.linalg.norm(query)
        if q_norm < 1e-12:
            return {op: 0.0 for op in RepairOperator}

        weighted_hits = {op: 0.0 for op in RepairOperator}
        weighted_trials = {op: 0.0 for op in RepairOperator}

        for rec in self.history._records:
            if len(rec.features) != len(query):
                continue
            vec = np.array(rec.features, dtype=float)
            v_norm = np.linalg.norm(vec)
            if v_norm < 1e-12:
                continue
            sim = float(np.dot(query, vec) / (q_norm * v_norm))
            if sim <= 0.5:
                continue
            weight = sim ** 2
            try:
                op = RepairOperator(rec.operator)
            except ValueError:
                continue
            weighted_trials[op] += weight
            if rec.success:
                weighted_hits[op] += weight

        scores = {}
        for op in RepairOperator:
            if weighted_trials[op] > 0.0:
                scores[op] = weighted_hits[op] / (weighted_trials[op] + 1.0)
            else:
                scores[op] = 0.0

        total = sum(scores.values())
        if total <= 0.0:
            return {op: 0.0 for op in RepairOperator}
        return {op: v / total for op, v in scores.items()}

    def select(
        self, features: FaultFeatureVector
    ) -> list[tuple[RepairOperator, float]]:
        ml_ranked = dict(self.ml_selector.select(features))
        bio_priors = _compute_pathway_priors(features)
        mem_scores = self._immune_memory_scores(features)

        has_mem = any(v > 0.0 for v in mem_scores.values())
        eff_mem_w = self.memory_weight if has_mem else 0.0
        eff_bio_w = self.bio_weight
        eff_ml_w = max(0.0, 1.0 - eff_bio_w - eff_mem_w)

        mask = (
            _biological_feasibility_mask(features)
            if self.use_feasibility_mask
            else {op: 1.0 for op in RepairOperator}
        )

        combined: dict[RepairOperator, float] = {}
        for op in RepairOperator:
            raw = (
                eff_ml_w * ml_ranked.get(op, 0.0)
                + eff_bio_w * bio_priors.get(op, 0.0)
                + eff_mem_w * mem_scores.get(op, 0.0)
            )
            combined[op] = raw * mask[op]

        total = sum(combined.values())
        if total <= 0.0:
            # Fallback to unmasked ML ranking if mask zeroed everything
            fallback = list(ml_ranked.items())
            fallback.sort(key=lambda x: x[1], reverse=True)
            return fallback

        normalized = [(op, score / total) for op, score in combined.items()]
        normalized.sort(key=lambda x: x[1], reverse=True)
        return normalized

    def name(self) -> str:
        return "dhriti_bio_adaptive"
