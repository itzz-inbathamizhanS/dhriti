"""Leak-free GroupKFold, Leave-One-Family-Out, End-to-End, and Ablation evaluation for DHRITI."""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from dataclasses import asdict
from pathlib import Path

import numpy as np
from sklearn.model_selection import GroupKFold

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from dhriti.benchmark.dataset import (  # noqa: E402
    DatasetRecord,
    generate_dataset,
    load_dataset,
    save_dataset,
    split_dataset,
)
from dhriti.benchmark.experiment import (  # noqa: E402
    _records_to_features_labels,
    evaluate_end_to_end_suite,
    evaluate_selector,
    run_group_kfold_comparison,
    run_leave_one_family_out,
)
from dhriti.core.config import DhritiConfig  # noqa: E402
from dhriti.selection.ml_selector import MLRepairSelector  # noqa: E402
from dhriti.selection.pathway_selector import BioAdaptiveSelector  # noqa: E402


def _stratified_test_sample(
    test_records: list[DatasetRecord],
    per_family: int = 6,
    seed: int = 42,
) -> list[DatasetRecord]:
    """Select balanced held-out test records spanning all circuit families and fault types."""
    rng = np.random.default_rng(seed)
    by_family: dict[str, list[DatasetRecord]] = {}
    for r in test_records:
        by_family.setdefault(r.circuit_family, []).append(r)

    chosen: list[DatasetRecord] = []
    for fam in sorted(by_family):
        pool = list(by_family[fam])
        rng.shuffle(pool)
        # Prioritize fault-type diversity within each family
        seen_ft: set[str] = set()
        fam_picks: list[DatasetRecord] = []
        for r in pool:
            if r.fault_type not in seen_ft and len(fam_picks) < per_family:
                fam_picks.append(r)
                seen_ft.add(r.fault_type)
        for r in pool:
            if r not in fam_picks and len(fam_picks) < per_family:
                fam_picks.append(r)
        chosen.extend(fam_picks)
    return chosen


def _run_sbfl_top1_ablation(records: list[DatasetRecord], k: int = 5, seed: int = 42) -> dict:
    """Compare GroupKFold ranking accuracy using oracle-gate features vs SBFL top-1 features."""
    feat_gt, labels = _records_to_features_labels(records, use_sbfl_top1=False)
    feat_sbfl, _ = _records_to_features_labels(records, use_sbfl_top1=True)
    groups = np.array([r.circuit_id for r in records])
    y_str = np.array([op.value for op in labels])

    gkf = GroupKFold(n_splits=k)
    res_map: dict[str, list[dict[str, float]]] = {
        "rf_at_gt_gate": [],
        "bio_at_gt_gate": [],
        "rf_at_sbfl_top1": [],
        "bio_at_sbfl_top1": [],
    }

    for tr_idx, te_idx in gkf.split(feat_gt, y_str, groups):
        tr_lab = [labels[i] for i in tr_idx]
        te_lab = [labels[i] for i in te_idx]

        # Trained on GT gate, evaluated at GT gate vs SBFL top-1 gate
        rf_gt = MLRepairSelector(model_type="random_forest", n_estimators=200, random_state=seed)
        rf_gt.train([feat_gt[i] for i in tr_idx], tr_lab)
        bio_gt = BioAdaptiveSelector(ml_selector=rf_gt, bio_weight=0.15, memory_weight=0.0)

        rf_sbfl = MLRepairSelector(model_type="random_forest", n_estimators=200, random_state=seed)
        rf_sbfl.train([feat_sbfl[i] for i in tr_idx], tr_lab)
        bio_sbfl = BioAdaptiveSelector(ml_selector=rf_sbfl, bio_weight=0.15, memory_weight=0.0)

        for key, sel, feats in [
            ("rf_at_gt_gate", rf_gt, [feat_gt[i] for i in te_idx]),
            ("bio_at_gt_gate", bio_gt, [feat_gt[i] for i in te_idx]),
            ("rf_at_sbfl_top1", rf_sbfl, [feat_sbfl[i] for i in te_idx]),
            ("bio_at_sbfl_top1", bio_sbfl, [feat_sbfl[i] for i in te_idx]),
        ]:
            ev = evaluate_selector(sel, feats, te_lab)
            res_map[key].append({"top1": ev.top1_accuracy, "top3": ev.top3_accuracy, "mrr": ev.mrr})

    return {
        key: {
            "top1_mean": float(np.mean([f["top1"] for f in folds])),
            "top1_std": float(np.std([f["top1"] for f in folds])),
            "top3_mean": float(np.mean([f["top3"] for f in folds])),
            "mrr_mean": float(np.mean([f["mrr"] for f in folds])),
        }
        for key, folds in res_map.items()
    }


def _run_bio_ablation(records: list[DatasetRecord], k: int = 5, seed: int = 42) -> dict:
    """Ablate feasibility masking and bio-prior fusion weights under GroupKFold."""
    feats, labels = _records_to_features_labels(records, use_sbfl_top1=False)
    groups = np.array([r.circuit_id for r in records])
    y_str = np.array([op.value for op in labels])
    gkf = GroupKFold(n_splits=k)

    configs = [
        ("rf_only", 0.0, 0.0, False),
        ("rf_plus_feasibility_mask", 0.0, 0.0, True),
        ("bio_adaptive_w0.10", 0.10, 0.0, True),
        ("bio_adaptive_w0.15", 0.15, 0.0, True),
        ("bio_adaptive_w0.25", 0.25, 0.0, True),
        ("bio_adaptive_w0.35", 0.35, 0.0, True),
    ]
    out_folds: dict[str, list[dict[str, float]]] = {name: [] for name, *_ in configs}

    for tr_idx, te_idx in gkf.split(feats, y_str, groups):
        rf = MLRepairSelector(model_type="random_forest", n_estimators=200, random_state=seed)
        rf.train([feats[i] for i in tr_idx], [labels[i] for i in tr_idx])
        te_f = [feats[i] for i in te_idx]
        te_l = [labels[i] for i in te_idx]

        for name, bw, mw, mask in configs:
            sel = BioAdaptiveSelector(
                ml_selector=rf,
                history=None,
                bio_weight=bw,
                memory_weight=mw,
                use_feasibility_mask=mask,
            )
            ev = evaluate_selector(sel, te_f, te_l)
            out_folds[name].append({"top1": ev.top1_accuracy, "top3": ev.top3_accuracy, "mrr": ev.mrr})

    return {
        name: {
            "top1_mean": float(np.mean([f["top1"] for f in folds])),
            "top1_std": float(np.std([f["top1"] for f in folds])),
            "top3_mean": float(np.mean([f["top3"] for f in folds])),
            "mrr_mean": float(np.mean([f["mrr"] for f in folds])),
        }
        for name, folds in out_folds.items()
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run DHRITI QMI benchmark evaluation")
    parser.add_argument("--reuse-dataset", action="store_true", help="Load experiments/dataset.json if present")
    parser.add_argument("--max-qubits", type=int, default=10, help="Max circuit qubit count (default: 10)")
    parser.add_argument("--e2e-per-family", type=int, default=6, help="Held-out test circuits per family for E2E")
    args = parser.parse_args()

    cfg = DhritiConfig(
        random_seed=42,
        numpy_seed=42,
        simulator_shots=4096,
        fidelity_threshold=0.95,
        top_k_locations=5,
        max_repair_attempts=60,
        min_qubits=3,
        max_qubits=args.max_qubits,
    )

    dataset_path = ROOT / "experiments" / "dataset.json"
    t_start = time.perf_counter()

    if args.reuse_dataset and dataset_path.exists():
        print(f"Loading existing dataset from {dataset_path}...")
        records = load_dataset(dataset_path)
    else:
        print(f"Generating 8-family benchmark dataset (3..{args.max_qubits} qubits)...")
        records = generate_dataset(
            config=cfg,
            min_qubits=3,
            max_qubits=args.max_qubits,
            circuits_per_config=2,
            mutations_per_circuit=7,
            verbose=True,
        )
        save_dataset(records, dataset_path)
        print(f"Saved {len(records)} records to {dataset_path}")

    n_unique_circuits = len({r.circuit_id for r in records})
    sbfl_top1_rate = float(np.mean([r.predicted_location == r.fault_location for r in records]))
    sbfl_topk_rate = float(np.mean([r.fault_in_top_k for r in records]))
    family_counts = dict(sorted(Counter(r.circuit_family for r in records).items()))
    fault_counts = dict(sorted(Counter(r.fault_type for r in records).items()))
    operator_counts = dict(sorted(Counter(r.ground_truth_repair for r in records).items()))

    print(
        f"\nDataset summary: {len(records)} records across {n_unique_circuits} unique circuits | "
        f"SBFL Top-1={sbfl_top1_rate:.3f}, Top-{cfg.top_k_locations}={sbfl_topk_rate:.3f}"
    )

    print("\n[1/5] Running 5-fold GroupKFold comparison (grouped by circuit_id)...")
    gkf_results = run_group_kfold_comparison(records, k=5, seed=cfg.random_seed)
    for s, m in gkf_results["summary"].items():
        print(
            f"  {s:<22} Top1={m['top1_mean']:.3f}+/-{m['top1_std']:.3f} "
            f"Top3={m['top3_mean']:.3f} MRR={m['mrr_mean']:.3f}"
        )

    print("\n[2/5] Running Leave-One-Family-Out (LOFO) zero-shot generalization...")
    lofo_results = run_leave_one_family_out(records, seed=cfg.random_seed)
    for fam, d in lofo_results.items():
        rf_m = d["ml_random_forest"]
        bio_m = d["dhriti_bio_adaptive"]
        print(
            f"  Held={fam:<16} (n={rf_m['n_test']:>3}) | "
            f"RF Top1={rf_m['top1']:.3f} MRR={rf_m['mrr']:.3f} | "
            f"BioAdapt Top1={bio_m['top1']:.3f} MRR={bio_m['mrr']:.3f}"
        )

    print("\n[3/5] Running SBFL-predicted-location & BioAdaptive ablations...")
    sbfl_ablation = _run_sbfl_top1_ablation(records, k=5, seed=cfg.random_seed)
    bio_ablation = _run_bio_ablation(records, k=5, seed=cfg.random_seed)

    print("\n[4/5] Running held-out End-to-End sequential repair benchmark (incl. QRep baseline)...")
    split = split_dataset(records, train_ratio=0.70, val_ratio=0.15, seed=cfg.random_seed)
    train_cids = {r.circuit_id for r in split.train}
    test_cids = {r.circuit_id for r in split.test}
    assert train_cids.isdisjoint(test_cids), "Train/test circuit_id overlap detected!"

    test_subset = _stratified_test_sample(split.test, per_family=args.e2e_per_family, seed=cfg.random_seed)
    print(f"  Train records={len(split.train)}, Val={len(split.val)}, Test pool={len(split.test)}, Stratified E2E={len(test_subset)}")
    e2e_summaries = evaluate_end_to_end_suite(
        split.train,
        test_subset,
        config=cfg,
        max_test_circuits=None,
        include_qrep=True,
    )
    for sname, summ in e2e_summaries.items():
        print(
            f"  {sname:<22} Repaired={summ.n_repaired}/{summ.n_circuits} ({summ.repair_rate:.1%}) "
            f"Fid={summ.mean_final_fidelity:.3f} CandEval={summ.mean_candidates_eval:.1f} "
            f"TotalOracle={summ.mean_total_oracle_calls:.1f} Time={summ.mean_wall_seconds:.2f}s"
        )

    print("\n[5/5] Training full ML model & computing feature importances...")
    tr_feat, tr_lab = _records_to_features_labels(split.train, use_sbfl_top1=False)
    rf_full = MLRepairSelector(model_type="random_forest", n_estimators=200, random_state=cfg.random_seed)
    rf_full.train(tr_feat, tr_lab)
    rf_full.save(ROOT / "experiments" / "ml_model.joblib")
    importances = rf_full.feature_importances()

    payload = {
        "config": asdict(cfg),
        "dataset_stats": {
            "total_records": len(records),
            "unique_circuits": n_unique_circuits,
            "families": family_counts,
            "fault_types": fault_counts,
            "repair_operators": operator_counts,
            "sbfl_top1_localization_rate": sbfl_top1_rate,
            "sbfl_topk_localization_rate": sbfl_topk_rate,
            "split_sizes": {
                "train": len(split.train),
                "val": len(split.val),
                "test": len(split.test),
                "e2e_stratified_test": len(test_subset),
            },
        },
        "group_kfold": gkf_results,
        "leave_one_family_out": lofo_results,
        "sbfl_location_ablation": sbfl_ablation,
        "bio_weight_ablation": bio_ablation,
        "end_to_end": {k: asdict(v) for k, v in e2e_summaries.items()},
        "feature_importances": importances,
        "total_runtime_seconds": time.perf_counter() - t_start,
    }

    out_path = ROOT / "experiments" / "results_kfold.json"
    with open(out_path, "w") as f:
        json.dump(payload, f, indent=2)
    print(f"\nSaved full evaluation results to {out_path} in {payload['total_runtime_seconds']:.1f}s")


if __name__ == "__main__":
    main()
