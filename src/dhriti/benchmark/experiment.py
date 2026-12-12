"""Experiment runner and evaluation metrics for DHṚTI.

Supports:
- GroupKFold cross-validation grouped by circuit_id (zero data leakage)
- Leave-One-Family-Out (LOFO) cross-algorithm generalization
- End-to-end sequential circuit repair benchmarking (repair rate %, fidelity
  restored, oracle calls saved, runtime) across Random, Frequency,
  Bio-Pathway, QRep, ML-Only, and BioAdaptive selectors.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Optional

import numpy as np
from qiskit.qasm2 import LEGACY_CUSTOM_INSTRUCTIONS, loads as qasm2_loads
from sklearn.metrics import classification_report, confusion_matrix
from sklearn.model_selection import GroupKFold

from dhriti.benchmark.dataset import DatasetRecord
from dhriti.core.config import DhritiConfig
from dhriti.core.fault import FaultFeatureVector, RepairOperator
from dhriti.detection.oracle import TestOracle
from dhriti.localization.spectrum import SpectrumLocalizer
from dhriti.memory.history import RepairHistory
from dhriti.parser.qiskit_parser import parse_circuit
from dhriti.repair.generator import RepairGenerator
from dhriti.selection.baselines import FrequencySelector, RandomSelector
from dhriti.selection.ml_selector import MLRepairSelector
from dhriti.selection.pathway_selector import BioAdaptiveSelector, PathwaySelector
from dhriti.selection.qrep_baseline import run_qrep_baseline
from dhriti.selection.selector import RepairSelector


@dataclass
class ExperimentResult:
    """Operator-ranking evaluation metrics for one selector."""

    selector_name: str
    top1_accuracy: float = 0.0
    top3_accuracy: float = 0.0
    mrr: float = 0.0  # Mean Reciprocal Rank
    avg_rank: float = 0.0
    avg_search_cost: float = 0.0
    per_class_report: dict = field(default_factory=dict)
    confusion: list = field(default_factory=list)
    feature_importances: dict = field(default_factory=dict)
    train_time_seconds: float = 0.0
    eval_time_seconds: float = 0.0
    n_train: int = 0
    n_test: int = 0


@dataclass
class EndToEndSummary:
    """Aggregated end-to-end repair metrics across a circuit test suite."""

    strategy: str
    n_circuits: int
    n_repaired: int
    repair_rate: float
    mean_final_fidelity: float
    mean_candidates_eval: float
    mean_total_oracle_calls: float
    mean_wall_seconds: float
    per_fault_repaired: dict[str, tuple[int, int]] = field(default_factory=dict)


def _records_to_features_labels(
    records: list[DatasetRecord],
    use_sbfl_top1: bool = False,
) -> tuple[list[FaultFeatureVector], list[RepairOperator]]:
    """Convert DatasetRecords to FaultFeatureVector and RepairOperator lists."""
    features: list[FaultFeatureVector] = []
    labels: list[RepairOperator] = []
    for r in records:
        arr = r.features_at_sbfl_top1 if (use_sbfl_top1 and r.features_at_sbfl_top1) else r.features
        features.append(FaultFeatureVector.from_array(arr))
        labels.append(RepairOperator(r.ground_truth_repair))
    return features, labels


def evaluate_selector(
    selector: RepairSelector,
    test_features: list[FaultFeatureVector],
    test_labels: list[RepairOperator],
) -> ExperimentResult:
    """Evaluate a selector's operator ranking accuracy on test records."""
    t0 = time.perf_counter()

    correct_top1 = 0
    correct_top3 = 0
    total_rr = 0.0
    total_rank = 0
    y_true: list[str] = []
    y_pred: list[str] = []

    for features, true_label in zip(test_features, test_labels):
        ranked = selector.select(features)
        predicted_ops = [op for op, _ in ranked]

        if predicted_ops and predicted_ops[0] == true_label:
            correct_top1 += 1
        if true_label in predicted_ops[:3]:
            correct_top3 += 1

        if true_label in predicted_ops:
            rank = predicted_ops.index(true_label) + 1
        else:
            rank = len(RepairOperator)
        total_rank += rank
        total_rr += 1.0 / rank

        y_true.append(true_label.value)
        y_pred.append(predicted_ops[0].value if predicted_ops else "unknown")

    n = max(1, len(test_labels))
    eval_time = time.perf_counter() - t0

    try:
        report = classification_report(y_true, y_pred, output_dict=True, zero_division=0)
    except Exception:
        report = {}
    try:
        cm = confusion_matrix(y_true, y_pred).tolist()
    except Exception:
        cm = []

    importances = {}
    if hasattr(selector, "feature_importances"):
        try:
            importances = selector.feature_importances()
        except Exception:
            pass

    return ExperimentResult(
        selector_name=selector.name(),
        top1_accuracy=correct_top1 / n,
        top3_accuracy=correct_top3 / n,
        mrr=total_rr / n,
        avg_rank=total_rank / n,
        avg_search_cost=total_rank / n,
        per_class_report=report,
        confusion=cm,
        feature_importances=importances,
        eval_time_seconds=eval_time,
        n_test=len(test_labels),
    )


def run_group_kfold_comparison(
    records: list[DatasetRecord],
    k: int = 5,
    seed: int = 42,
) -> dict:
    """Run leak-free GroupKFold CV grouped by circuit_id across baselines & ML families."""
    features, labels = _records_to_features_labels(records, use_sbfl_top1=False)
    groups = np.array([r.circuit_id for r in records])
    y_str = np.array([op.value for op in labels])

    gkf = GroupKFold(n_splits=k)

    strategies = [
        "random",
        "frequency",
        "bio_pathway_triage",
        "ml_logistic",
        "ml_mlp",
        "ml_hist_gb",
        "ml_extra_trees",
        "ml_random_forest",
        "dhriti_bio_adaptive",
    ]
    fold_metrics: dict[str, list[dict[str, float]]] = {s: [] for s in strategies}

    for fold_idx, (tr_idx, te_idx) in enumerate(gkf.split(features, y_str, groups)):
        tr_cids = {records[i].circuit_id for i in tr_idx}
        te_cids = {records[i].circuit_id for i in te_idx}
        assert tr_cids.isdisjoint(te_cids), "Circuit leakage detected across GroupKFold!"

        tr_feat = [features[i] for i in tr_idx]
        tr_lab = [labels[i] for i in tr_idx]
        te_feat = [features[i] for i in te_idx]
        te_lab = [labels[i] for i in te_idx]

        # Non-ML baselines
        rand_sel = RandomSelector(seed=seed + fold_idx)
        freq_sel = FrequencySelector()
        freq_sel.fit(tr_lab)
        path_sel = PathwaySelector()

        trained_selectors: dict[str, RepairSelector] = {
            "random": rand_sel,
            "frequency": freq_sel,
            "bio_pathway_triage": path_sel,
        }

        rf_sel = None
        for mtype in MLRepairSelector.SUPPORTED_MODELS:
            sel = MLRepairSelector(model_type=mtype, n_estimators=200, random_state=seed)
            sel.train(tr_feat, tr_lab)
            trained_selectors[f"ml_{mtype}"] = sel
            if mtype == "random_forest":
                rf_sel = sel

        # BioAdaptive fusing RF + pathway feasibility mask + priors
        # Note: static fold-level eval uses zero prior online memory; online memory is tested sequentially
        bio_sel = BioAdaptiveSelector(
            ml_selector=rf_sel,
            history=None,
            bio_weight=0.15,
            memory_weight=0.0,
            use_feasibility_mask=True,
        )
        trained_selectors["dhriti_bio_adaptive"] = bio_sel

        for sname, sel in trained_selectors.items():
            r = evaluate_selector(sel, te_feat, te_lab)
            fold_metrics[sname].append({
                "top1": r.top1_accuracy,
                "top3": r.top3_accuracy,
                "mrr": r.mrr,
                "rank": r.avg_rank,
            })

    summary = {}
    for sname, folds in fold_metrics.items():
        summary[sname] = {
            "top1_mean": float(np.mean([f["top1"] for f in folds])),
            "top1_std": float(np.std([f["top1"] for f in folds])),
            "top3_mean": float(np.mean([f["top3"] for f in folds])),
            "top3_std": float(np.std([f["top3"] for f in folds])),
            "mrr_mean": float(np.mean([f["mrr"] for f in folds])),
            "mrr_std": float(np.std([f["mrr"] for f in folds])),
            "rank_mean": float(np.mean([f["rank"] for f in folds])),
        }
    return {"k": k, "summary": summary, "fold_metrics": fold_metrics}


def run_leave_one_family_out(
    records: list[DatasetRecord],
    seed: int = 42,
) -> dict[str, dict[str, dict[str, float]]]:
    """Evaluate zero-shot generalization to entirely unseen quantum algorithm families."""
    families = sorted({r.circuit_family for r in records})
    out: dict[str, dict[str, dict[str, float]]] = {}

    for held_family in families:
        tr_recs = [r for r in records if r.circuit_family != held_family]
        te_recs = [r for r in records if r.circuit_family == held_family]
        tr_feat, tr_lab = _records_to_features_labels(tr_recs)
        te_feat, te_lab = _records_to_features_labels(te_recs)

        freq = FrequencySelector()
        freq.fit(tr_lab)
        rf = MLRepairSelector(model_type="random_forest", n_estimators=200, random_state=seed)
        rf.train(tr_feat, tr_lab)
        et = MLRepairSelector(model_type="extra_trees", n_estimators=200, random_state=seed)
        et.train(tr_feat, tr_lab)
        bio = BioAdaptiveSelector(ml_selector=rf, bio_weight=0.15, memory_weight=0.0)

        out[held_family] = {}
        for name, sel in [
            ("frequency", freq),
            ("bio_pathway_triage", PathwaySelector()),
            ("ml_random_forest", rf),
            ("ml_extra_trees", et),
            ("dhriti_bio_adaptive", bio),
        ]:
            res = evaluate_selector(sel, te_feat, te_lab)
            out[held_family][name] = {
                "n_test": len(te_recs),
                "top1": res.top1_accuracy,
                "top3": res.top3_accuracy,
                "mrr": res.mrr,
            }
    return out


def evaluate_end_to_end_suite(
    train_records: list[DatasetRecord],
    test_records: list[DatasetRecord],
    config: Optional[DhritiConfig] = None,
    max_test_circuits: Optional[int] = None,
    include_qrep: bool = True,
) -> dict[str, EndToEndSummary]:
    """Run full end-to-end sequential repair (with REAL SBFL localization) on test circuits."""
    cfg = config or DhritiConfig()
    subset = test_records[:max_test_circuits] if max_test_circuits else test_records

    tr_feat, tr_lab = _records_to_features_labels(train_records)
    rf_sel = MLRepairSelector(model_type="random_forest", n_estimators=200, random_state=cfg.random_seed)
    rf_sel.train(tr_feat, tr_lab)

    freq_sel = FrequencySelector()
    freq_sel.fit(tr_lab)

    history = RepairHistory()
    # Warm-start/online immune memory updates ONLY during sequential test pass (no label leak)
    bio_sel = BioAdaptiveSelector(
        ml_selector=rf_sel,
        history=history,
        bio_weight=0.15,
        memory_weight=0.15,
        use_feasibility_mask=True,
    )

    strategies: list[tuple[str, Optional[RepairSelector]]] = [
        ("random", RandomSelector(seed=cfg.random_seed)),
        ("frequency", freq_sel),
        ("bio_pathway_triage", PathwaySelector()),
        ("ml_random_forest", rf_sel),
        ("dhriti_bio_adaptive", bio_sel),
    ]
    if include_qrep:
        strategies.append(("qrep_baseline", None))

    # Precompute reference distributions and SBFL localization once per test circuit
    # so oracle calls for localization are deterministic and shared fairly across DHṚTI selectors.
    prepared: list[tuple[DatasetRecord, object, object, dict[str, float], object]] = []
    oracle_prep = TestOracle(config=cfg)
    localizer = SpectrumLocalizer(config=cfg)

    for rec in subset:
        if not rec.original_qasm or not rec.mutated_qasm:
            continue
        orig_qc = qasm2_loads(rec.original_qasm, custom_instructions=LEGACY_CUSTOM_INSTRUCTIONS)
        mut_qc = qasm2_loads(rec.mutated_qasm, custom_instructions=LEGACY_CUSTOM_INSTRUCTIONS)
        expected = oracle_prep.run_circuit(orig_qc)
        ir = parse_circuit(mut_qc)
        susp_res = localizer.localize(ir, expected, metric="impact_gain")
        prepared.append((rec, mut_qc, ir, expected, susp_res))

    summaries: dict[str, EndToEndSummary] = {}

    for strat_name, selector in strategies:
        repaired_count = 0
        fidelities: list[float] = []
        cand_evals: list[int] = []
        total_calls: list[int] = []
        wall_times: list[float] = []
        per_fault: dict[str, list[bool]] = {}

        if strat_name == "dhriti_bio_adaptive":
            history._records.clear()

        for rec, mut_qc, ir, expected, susp_res in prepared:
            if strat_name == "qrep_baseline":
                res = run_qrep_baseline(
                    mut_qc,
                    expected,
                    config=cfg,
                    n_iterations=3,
                    max_oracle_budget=cfg.max_repair_attempts,
                )
            else:
                oracle = TestOracle(config=cfg)
                gen = RepairGenerator(selector=selector, config=cfg)
                suspects = localizer.get_top_suspects(susp_res, k=cfg.top_k_locations)
                res = gen.repair_sequential(
                    mut_qc,
                    ir,
                    expected,
                    suspects,
                    oracle,
                    susp_result=susp_res,
                    use_cobyla=True,
                )
                if strat_name == "dhriti_bio_adaptive" and res.best_features is not None and res.best_outcome is not None:
                    history.record(res.best_features, res.best_outcome)

            if res.repaired:
                repaired_count += 1
            fidelities.append(res.best_outcome.fidelity if res.best_outcome else 0.0)
            cand_evals.append(res.candidates_evaluated)
            total_calls.append(res.total_oracle_calls)
            wall_times.append(res.wall_time_seconds)
            per_fault.setdefault(rec.fault_type, []).append(res.repaired)

        n_c = max(1, len(prepared))
        summaries[strat_name] = EndToEndSummary(
            strategy=strat_name,
            n_circuits=len(prepared),
            n_repaired=repaired_count,
            repair_rate=repaired_count / n_c,
            mean_final_fidelity=float(np.mean(fidelities)) if fidelities else 0.0,
            mean_candidates_eval=float(np.mean(cand_evals)) if cand_evals else 0.0,
            mean_total_oracle_calls=float(np.mean(total_calls)) if total_calls else 0.0,
            mean_wall_seconds=float(np.mean(wall_times)) if wall_times else 0.0,
            per_fault_repaired={
                ft: (sum(vals), len(vals)) for ft, vals in sorted(per_fault.items())
            },
        )

    return summaries


def run_all_experiments(
    split,
    config: Optional[DhritiConfig] = None,
    verbose: bool = True,
) -> list[ExperimentResult]:
    """Train and evaluate baseline, ML, and bio-adaptive selectors on a split."""
    cfg = config or DhritiConfig()
    tr_feat, tr_lab = _records_to_features_labels(split.train)
    te_feat, te_lab = _records_to_features_labels(split.test)

    freq = FrequencySelector()
    freq.fit(tr_lab)

    rf = MLRepairSelector(
        model_type="random_forest",
        n_estimators=cfg.ml_n_estimators,
        max_depth=cfg.ml_max_depth,
        random_state=cfg.random_seed,
    )
    rf.train(tr_feat, tr_lab)

    bio_adaptive = BioAdaptiveSelector(ml_selector=rf, bio_weight=0.15, memory_weight=0.0)

    selectors: list[RepairSelector] = [
        RandomSelector(seed=cfg.random_seed),
        freq,
        PathwaySelector(),
        rf,
        bio_adaptive,
    ]
    results: list[ExperimentResult] = []
    for sel in selectors:
        res = evaluate_selector(sel, te_feat, te_lab)
        res.n_train = len(tr_feat)
        results.append(res)
        if verbose:
            print(f"  {res.selector_name:<22} top1={res.top1_accuracy:.3f} top3={res.top3_accuracy:.3f}")
    return results


def print_comparison_table(results: list[ExperimentResult]) -> None:
    """Pretty-print selector comparison metrics."""
    print("\n" + "=" * 78)
    print(f"{'Selector':<25} {'Top-1':>10} {'Top-3':>10} {'MRR':>10} {'Avg Rank':>12}")
    print("-" * 78)
    for r in results:
        print(
            f"{r.selector_name:<25} {r.top1_accuracy:>10.3f} {r.top3_accuracy:>10.3f} "
            f"{r.mrr:>10.3f} {r.avg_rank:>12.2f}"
        )
    print("=" * 78)


def save_results(results: list[ExperimentResult], path) -> None:
    """Save list of ExperimentResult objects to JSON."""
    import json
    from dataclasses import asdict
    from pathlib import Path

    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w") as f:
        json.dump([asdict(r) for r in results], f, indent=2, default=str)

