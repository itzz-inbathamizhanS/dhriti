"""Real-world Bugs4Q evaluation for DHRITI (10 circuit/measurement-semantics bugs).

Audits all 42 entries in Bugs4Q (Zhao et al., 2023):
- 10 genuine quantum-circuit or measurement-semantics bugs:
    Single-edit:  Bugs4Q-id8, id17, id25, id26, id31, id34
    Multi-edit:   Bugs4Q-id27, id29, id30, id39
- 32 excluded entries: Qiskit API deprecations, runtime/import/type exceptions,
  diagram/plotting defects, hardware/noise-config issues, or classical host code.

Note on Qiskit 2.5.2 compatibility:
- Legacy `cu1(theta, c, t)` (removed in Qiskit 2.x) is faithfully lowered to its
  mathematically identical `cp(theta, c, t)` (CPhaseGate).
- `Bugs4Q-id8` originally compared unitary matrices via `Operator(circ)` for diagonal
  `crz` gates whose relative-phase fault is invisible under pure |000> Z-measurement;
  we apply standard |+> basis-rotation wrapping (`x(0); h(1,2)` before and `h(1,2)` after)
  so the control/target phase defect becomes observable to shot-based Z-basis oracles.
"""

from __future__ import annotations

import json
import math
import sys
import time
from dataclasses import asdict, dataclass
from math import pi, pow
from pathlib import Path
from typing import Callable, Optional

import numpy as np
from qiskit import ClassicalRegister, QuantumCircuit, QuantumRegister

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from dhriti.benchmark.dataset import generate_dataset, load_dataset, split_dataset  # noqa: E402
from dhriti.benchmark.experiment import _records_to_features_labels  # noqa: E402
from dhriti.core.config import DhritiConfig  # noqa: E402
from dhriti.core.fault import RepairOperator  # noqa: E402
from dhriti.detection.oracle import TestOracle  # noqa: E402
from dhriti.localization.spectrum import SpectrumLocalizer  # noqa: E402
from dhriti.memory.history import RepairHistory  # noqa: E402
from dhriti.parser.qiskit_parser import parse_circuit  # noqa: E402
from dhriti.repair.generator import PipelineRepairResult, RepairGenerator  # noqa: E402
from dhriti.selection.baselines import FrequencySelector, RandomSelector  # noqa: E402
from dhriti.selection.ml_selector import MLRepairSelector  # noqa: E402
from dhriti.selection.pathway_selector import BioAdaptiveSelector, PathwaySelector  # noqa: E402
from dhriti.selection.qrep_baseline import run_qrep_baseline  # noqa: E402


@dataclass
class Bugs4QCase:
    """Metadata and circuit builders for one Bugs4Q quantum-circuit benchmark."""

    bug_id: str
    source: str
    category: str
    edit_complexity: str  # "single_edit" or "multi_edit"
    expected_operator: str
    description: str
    qiskit2_note: str
    build_buggy: Callable[[], QuantumCircuit]
    build_fixed: Callable[[], QuantumCircuit]


def _build_id8(fixed: bool) -> QuantumCircuit:
    # Wrap CRZ kernel with X(0), H(1,2) state prep & H(1,2) readout for projective oracle
    qc = QuantumCircuit(3)
    qc.x(0)
    qc.h(1)
    qc.h(2)
    if fixed:
        qc.crz(pi / 2, 0, 1)
        qc.crz(pi / 4, 0, 2)
    else:
        qc.crz(pi / 2, 2, 0)
        qc.crz(pi / 4, 2, 1)
    qc.h(1)
    qc.h(2)
    qc.measure_all()
    return qc


def _build_id17(fixed: bool) -> QuantumCircuit:
    qc = QuantumCircuit(3, 3)
    qc.x(0)
    if fixed:
        qc.measure([1, 0, 2], [0, 1, 2])
    else:
        qc.measure([1, 0, 2], [1, 0, 2])
    return qc


def _build_id25(fixed: bool) -> QuantumCircuit:
    qc = QuantumCircuit(3, 3)
    qc.x(0)
    qc.x(1)
    if fixed:
        qc.ccx(2, 1, 0)
    else:
        qc.ccx(0, 1, 2)
    qc.measure([0, 1, 2], [0, 1, 2])
    return qc


def _build_id26(fixed: bool) -> QuantumCircuit:
    qc = QuantumCircuit(2)
    qc.h(0)
    if fixed:
        qc.x(1)
    else:
        qc.h(1)
    qc.cx(0, 1)
    qc.measure_all()
    return qc


def _build_id27(fixed: bool) -> QuantumCircuit:
    n = 3
    qc = QuantumCircuit(n, n)
    qc.h([0, 1, 2])
    qc.z(2)
    qc.s(1)
    qc.z(0)
    qc.t(0)
    if fixed:
        qft = QuantumCircuit(n)
        for i in range(int(n / 2)):
            qft.swap(i, n - 1 - i)
        for i in range(n):
            qft.h(i)
            for j in range(i + 1, n):
                qft.cp(-pi / pow(2, j - i), j, i)
        qc.compose(qft.inverse(), inplace=True)
    else:
        for i in range(int(n / 2)):
            qc.swap(i, n - 1 - i)
        for i in range(n):
            qc.h(i)
            for j in range(i + 1, n):
                qc.cp(-pi / pow(2, j - i), j, i)
    qc.measure([0, 1, 2], [0, 1, 2])
    return qc


def _build_id29(fixed: bool) -> QuantumCircuit:
    nancilla = 3
    theta = 0.78
    q = QuantumRegister(nancilla, "q")
    s = QuantumRegister(1, "s")
    c = ClassicalRegister(nancilla, "c")
    qc = QuantumCircuit(q, s, c)
    qc.x(s[0])
    for i in range(nancilla):
        qc.h(q[i])
    for i in range(nancilla):
        qc.cp(2 * math.pi * theta * (2 ** (nancilla - i - 1)), q[i], s[0])
    if fixed:
        for i in range(nancilla // 2):
            qc.swap(q[i], q[nancilla - i - 1])
        for i in reversed(range(nancilla)):
            qc.h(q[i])
            for m in reversed(range(i)):
                qc.cp(-2 * np.pi / (2 ** (i - m + 1)), q[i], q[m])
    else:
        for i in range(nancilla - 1, -1, -1):
            for m in range(nancilla - i, 1, -1):
                qc.cp(-2 * math.pi / (2**m), q[i + m - 1], q[i])
            qc.h(q[i])
    for i in range(nancilla):
        qc.measure(q[i], c[i])
    return qc


def _build_id30(fixed: bool) -> QuantumCircuit:
    m_qubit = QuantumRegister(1, "m")
    search_register = QuantumRegister(4, "s")
    result_register = ClassicalRegister(4, "r")
    ancillaries = QuantumRegister(3, "a")
    qc = QuantumCircuit(search_register, result_register, m_qubit, ancillaries)
    qc.x(m_qubit)
    qc.h(m_qubit)
    qc.h(search_register)
    for _ in range(2):
        qc.x(search_register[2])
        qc.ccx(search_register[1], search_register[2], ancillaries[0])
        qc.ccx(search_register[3], ancillaries[0], ancillaries[1])
        if not fixed:
            qc.x(search_register[2])
        qc.ccx(search_register[0], search_register[1], ancillaries[2])
        qc.x(ancillaries)
        qc.ccx(ancillaries[1], ancillaries[2], m_qubit[0])
        if not fixed:
            qc.x(ancillaries)
        qc.x(m_qubit)
        if fixed:
            qc.x(ancillaries)
            qc.ccx(search_register[0], search_register[1], ancillaries[2])
            qc.ccx(search_register[3], ancillaries[0], ancillaries[1])
            qc.ccx(search_register[1], search_register[2], ancillaries[0])
            qc.x(search_register[2])
        else:
            qc.reset(ancillaries)
        qc.h(search_register)
        qc.x(search_register)
        qc.ccx(search_register[0], search_register[1], ancillaries[0])
        qc.ccx(search_register[2], ancillaries[0], ancillaries[1])
        qc.ccx(search_register[3], ancillaries[1], m_qubit[0])
        qc.x(search_register)
        qc.x(m_qubit)
        if fixed:
            qc.ccx(search_register[2], ancillaries[0], ancillaries[1])
            qc.ccx(search_register[0], search_register[1], ancillaries[0])
        qc.h(search_register)
        qc.reset(ancillaries)
    qc.measure(search_register, result_register)
    return qc


def _build_id31(fixed: bool) -> QuantumCircuit:
    qc = QuantumCircuit(3, 3)
    qc.x(0)
    qc.cx(0, 1)
    if fixed:
        qc.measure([0, 1, 2], [2, 1, 0])
    else:
        qc.measure([0, 1, 2], [0, 1, 2])
    return qc


def _build_id34(fixed: bool) -> QuantumCircuit:
    # Statevector.from_label('01') vs '10' before H(0); CX(0, 1)
    qc = QuantumCircuit(2)
    if fixed:
        qc.x(1)
    else:
        qc.x(0)
    qc.h(0)
    qc.cx(0, 1)
    qc.measure_all()
    return qc


def _build_id39(fixed: bool) -> QuantumCircuit:
    qc = QuantumCircuit(4, 4)
    if fixed:
        for i in range(4):
            qc.h(i)
    qc.cx(3, 1)
    qc.cx(1, 0)
    qc.cx(0, 1)
    qc.ccx(3, 2, 1)
    qc.cx(1, 2)
    qc.cx(3, 2)
    qc.measure([0, 1, 2, 3], [0, 1, 2, 3])
    return qc


BUGS4Q_CASES: list[Bugs4QCase] = [
    Bugs4QCase(
        bug_id="Bugs4Q-id8",
        source="Qiskit-Terra #5580",
        category="Wrong qubit/control binding",
        edit_complexity="multi_edit",
        expected_operator="qubit_reassignment / control_target_swap",
        description="Two CRZ gates bind qubit 2 as control instead of qubit 0 controlling qubits 1 and 2",
        qiskit2_note="Wrapped CRZ kernel with X(0)+H(1,2) preparation/readout for projective Z-basis observability",
        build_buggy=lambda: _build_id8(False),
        build_fixed=lambda: _build_id8(True),
    ),
    Bugs4QCase(
        bug_id="Bugs4Q-id17",
        source="Qiskit-Aer #664",
        category="Measurement mapping swap",
        edit_complexity="single_edit",
        expected_operator="measurement_correction",
        description="Classical bit target list [1,0,2] mismatches [0,1,2] for measure([1,0,2], ...)",
        qiskit2_note="Direct port",
        build_buggy=lambda: _build_id17(False),
        build_fixed=lambda: _build_id17(True),
    ),
    Bugs4QCase(
        bug_id="Bugs4Q-id25",
        source="StackOverflow #63283443",
        category="Control/target permutation (Toffoli)",
        edit_complexity="single_edit",
        expected_operator="control_target_swap",
        description="Toffoli ccx(0,1,2) reverses control and target relative to ccx(2,1,0)",
        qiskit2_note="Omitted initial reset(0..2) no-ops on |000>",
        build_buggy=lambda: _build_id25(False),
        build_fixed=lambda: _build_id25(True),
    ),
    Bugs4QCase(
        bug_id="Bugs4Q-id26",
        source="StackOverflow #62661255",
        category="Incorrect preparation gate",
        edit_complexity="single_edit",
        expected_operator="gate_replacement",
        description="Hadamard h(1) used instead of Pauli x(1) prior to cx(0,1) Bell preparation",
        qiskit2_note="Direct port",
        build_buggy=lambda: _build_id26(False),
        build_fixed=lambda: _build_id26(True),
    ),
    Bugs4QCase(
        bug_id="Bugs4Q-id27",
        source="StackOverflow #63342432",
        category="Multi-gate QFT/IQFT inversion error",
        edit_complexity="multi_edit",
        expected_operator="gate_order_swap + parameter_modification",
        description="Manual IQFT sequence fails to invert QFT block phase signs and gate ordering",
        qiskit2_note="Lowered deprecated cu1 to mathematically identical cp",
        build_buggy=lambda: _build_id27(False),
        build_fixed=lambda: _build_id27(True),
    ),
    Bugs4QCase(
        bug_id="Bugs4Q-id29",
        source="QC.SE #9246",
        category="Multi-gate QPE IQFT loop bug",
        edit_complexity="multi_edit",
        expected_operator="gate_insertion + control_target_swap",
        description="QPE inverse-QFT omits swap layer and reverses controlled-phase control/target indices",
        qiskit2_note="Lowered deprecated cu1 to cp",
        build_buggy=lambda: _build_id29(False),
        build_fixed=lambda: _build_id29(True),
    ),
    Bugs4QCase(
        bug_id="Bugs4Q-id30",
        source="QC.SE #5959",
        category="Missing ancilla uncomputation (8Q Grover)",
        edit_complexity="multi_edit",
        expected_operator="gate_insertion (uncomputation)",
        description="Missing uncomputation gates before ancilla reset collapses entangled Grover search state",
        qiskit2_note="Direct 8-qubit register port preserving mid-circuit reset",
        build_buggy=lambda: _build_id30(False),
        build_fixed=lambda: _build_id30(True),
    ),
    Bugs4QCase(
        bug_id="Bugs4Q-id31",
        source="QC.SE #8893",
        category="Classical bit endianness reversal",
        edit_complexity="single_edit",
        expected_operator="measurement_correction",
        description="Measurement maps qubits [0,1,2] to [0,1,2] instead of reversed [2,1,0]",
        qiskit2_note="Direct port",
        build_buggy=lambda: _build_id31(False),
        build_fixed=lambda: _build_id31(True),
    ),
    Bugs4QCase(
        bug_id="Bugs4Q-id34",
        source="QC.SE #15925",
        category="Qubit state-prep assignment error",
        edit_complexity="single_edit",
        expected_operator="qubit_reassignment",
        description="Initial |01> vs |10> endianness mismatch (x(0) instead of x(1) before Bell circuit)",
        qiskit2_note="Converted initial Statevector.from_label prep to explicit X gate + measurement oracle",
        build_buggy=lambda: _build_id34(False),
        build_fixed=lambda: _build_id34(True),
    ),
    Bugs4QCase(
        bug_id="Bugs4Q-id39",
        source="QC.SE #18448",
        category="Missing 4-qubit Hadamard layer",
        edit_complexity="multi_edit",
        expected_operator="gate_insertion (4x)",
        description="Missing 4 Hadamard gates on qubits 0..3 produces |0000> instead of uniform superposition",
        qiskit2_note="Direct port",
        build_buggy=lambda: _build_id39(False),
        build_fixed=lambda: _build_id39(True),
    ),
]


def _run_iterative_dhriti(
    buggy: QuantumCircuit,
    expected: dict[str, float],
    selector,
    cfg: DhritiConfig,
    max_rounds: int = 4,
) -> dict:
    """Run bounded multi-round greedy SBFL + selector repair when 1 edit improves but does not finish."""
    t0 = time.perf_counter()
    loc = SpectrumLocalizer(cfg)
    oracle = TestOracle(cfg)

    cur = buggy
    cur_f = oracle.compare(cur, expected).fidelity
    total_loc_calls = 0
    total_rep_calls = oracle.oracle_calls
    total_cands = 0
    rounds_used = 0
    ops_applied: list[str] = []

    for r in range(max_rounds):
        rounds_used = r + 1
        ir = parse_circuit(cur)
        susp = loc.localize(ir, expected, metric="impact_gain", baseline_fidelity=cur_f)
        total_loc_calls += susp.oracle_calls
        suspects = loc.get_top_suspects(susp, k=cfg.top_k_locations)

        gen = RepairGenerator(selector=selector, config=cfg)
        res = gen.repair_sequential(
            cur,
            ir,
            expected,
            suspects,
            oracle,
            susp_result=susp,
            use_cobyla=True,
        )
        total_rep_calls += res.repair_oracle_calls
        total_cands += res.candidates_evaluated

        if res.repaired and res.best_circuit is not None and res.best_outcome is not None:
            ops_applied.append(res.best_outcome.candidate.operator.value)
            return {
                "repaired": True,
                "final_fidelity": res.best_outcome.fidelity,
                "rounds_used": rounds_used,
                "candidates_evaluated": total_cands,
                "total_oracle_calls": total_loc_calls + total_rep_calls,
                "wall_time_seconds": time.perf_counter() - t0,
                "operators_applied": ops_applied,
            }

        if res.best_circuit is not None and res.best_outcome is not None and res.best_outcome.fidelity > cur_f + 0.01:
            cur = res.best_circuit
            cur_f = res.best_outcome.fidelity
            ops_applied.append(res.best_outcome.candidate.operator.value)
        else:
            break

    return {
        "repaired": False,
        "final_fidelity": cur_f,
        "rounds_used": rounds_used,
        "candidates_evaluated": total_cands,
        "total_oracle_calls": total_loc_calls + total_rep_calls,
        "wall_time_seconds": time.perf_counter() - t0,
        "operators_applied": ops_applied,
    }


def _load_or_train_models(cfg: DhritiConfig):
    model_path = ROOT / "experiments" / "ml_model.joblib"
    dataset_path = ROOT / "experiments" / "dataset.json"

    if dataset_path.exists():
        records = load_dataset(dataset_path)
    else:
        records = generate_dataset(config=cfg, min_qubits=3, max_qubits=6, circuits_per_config=1, mutations_per_circuit=5, verbose=False)
    split = split_dataset(records, seed=cfg.random_seed)
    tr_feat, tr_lab = _records_to_features_labels(split.train)

    freq = FrequencySelector()
    freq.fit(tr_lab)

    if model_path.exists():
        rf = MLRepairSelector()
        rf.load(model_path)
    else:
        rf = MLRepairSelector(model_type="random_forest", n_estimators=200, random_state=cfg.random_seed)
        rf.train(tr_feat, tr_lab)

    return freq, rf


def main() -> None:
    cfg = DhritiConfig(
        random_seed=42,
        numpy_seed=42,
        simulator_shots=4096,
        fidelity_threshold=0.95,
        top_k_locations=5,
        max_repair_attempts=80,
    )
    freq_sel, rf_sel = _load_or_train_models(cfg)
    history = RepairHistory()
    bio_sel = BioAdaptiveSelector(ml_selector=rf_sel, history=history, bio_weight=0.15, memory_weight=0.15)
    bio_multi_sel = BioAdaptiveSelector(ml_selector=rf_sel, history=RepairHistory(), bio_weight=0.15, memory_weight=0.15)

    selectors = [
        ("random", RandomSelector(seed=cfg.random_seed)),
        ("frequency", freq_sel),
        ("bio_pathway_triage", PathwaySelector()),
        ("ml_random_forest", rf_sel),
        ("dhriti_bio_adaptive", bio_sel),
    ]

    oracle_ref = TestOracle(cfg)
    loc = SpectrumLocalizer(cfg)
    bug_reports: list[dict] = []

    print(f"Evaluating all {len(BUGS4Q_CASES)} circuit/measurement Bugs4Q benchmarks...\n")
    for case in BUGS4Q_CASES:
        buggy = case.build_buggy()
        fixed = case.build_fixed()
        expected = oracle_ref.run_circuit(fixed)
        init_res = oracle_ref.compare(buggy, expected)
        self_fid = oracle_ref.compare(fixed, expected).fidelity

        assert init_res.fidelity < cfg.fidelity_threshold, f"{case.bug_id} initial fidelity too high: {init_res.fidelity}"
        assert self_fid >= 0.98, f"{case.bug_id} fixed self-consistency failed: {self_fid}"

        ir = parse_circuit(buggy)
        susp = loc.localize(ir, expected, metric="impact_gain")
        suspects = loc.get_top_suspects(susp, k=cfg.top_k_locations)

        per_strategy: dict[str, dict] = {}
        for sname, sel in selectors:
            oracle = TestOracle(cfg)
            gen = RepairGenerator(selector=sel, config=cfg)
            res: PipelineRepairResult = gen.repair_sequential(
                buggy, ir, expected, suspects, oracle, susp_result=susp, use_cobyla=True
            )
            if sname == "dhriti_bio_adaptive" and res.best_features is not None and res.best_outcome is not None:
                history.record(res.best_features, res.best_outcome)
            per_strategy[sname] = {
                "repaired": res.repaired,
                "final_fidelity": res.best_outcome.fidelity if res.best_outcome else 0.0,
                "operator_found": res.best_outcome.candidate.operator.value if res.best_outcome else None,
                "candidates_evaluated": res.candidates_evaluated,
                "total_oracle_calls": res.total_oracle_calls,
                "wall_time_seconds": res.wall_time_seconds,
            }

        # QRep baseline (Algorithm 1 with matched oracle budget)
        qrep_res = run_qrep_baseline(buggy, expected, config=cfg, n_iterations=3, max_oracle_budget=cfg.max_repair_attempts)
        per_strategy["qrep_baseline"] = {
            "repaired": qrep_res.repaired,
            "final_fidelity": qrep_res.best_outcome.fidelity if qrep_res.best_outcome else 0.0,
            "operator_found": qrep_res.best_outcome.candidate.operator.value if qrep_res.best_outcome else None,
            "candidates_evaluated": qrep_res.candidates_evaluated,
            "total_oracle_calls": qrep_res.total_oracle_calls,
            "wall_time_seconds": qrep_res.wall_time_seconds,
        }

        # Bounded iterative multi-round DHRITI (max 4 sequential edits)
        iter_res = _run_iterative_dhriti(buggy, expected, bio_multi_sel, cfg, max_rounds=4)
        per_strategy["dhriti_iterative_4round"] = iter_res

        row = {
            "bug_id": case.bug_id,
            "source": case.source,
            "category": case.category,
            "edit_complexity": case.edit_complexity,
            "expected_operator": case.expected_operator,
            "description": case.description,
            "qiskit2_note": case.qiskit2_note,
            "num_qubits": buggy.num_qubits,
            "num_gates": len(ir.gate_list),
            "initial_fidelity": init_res.fidelity,
            "fixed_self_fidelity": self_fid,
            "top_suspects": suspects,
            "strategies": per_strategy,
        }
        bug_reports.append(row)

        print(
            f"{case.bug_id:<12} ({case.edit_complexity:<11}) | q={buggy.num_qubits} g={len(ir.gate_list):>2} | "
            f"F0={init_res.fidelity:.3f} | "
            f"Bio1R={'YES' if per_strategy['dhriti_bio_adaptive']['repaired'] else 'NO '} "
            f"({per_strategy['dhriti_bio_adaptive']['final_fidelity']:.3f}) | "
            f"Bio4R={'YES' if iter_res['repaired'] else 'NO '} ({iter_res['final_fidelity']:.3f}) | "
            f"QRep={'YES' if per_strategy['qrep_baseline']['repaired'] else 'NO '} "
            f"({per_strategy['qrep_baseline']['final_fidelity']:.3f})"
        )

    # Aggregate summary across all 10 Bugs4Q subjects + single-edit subset
    all_strats = list(bug_reports[0]["strategies"].keys())
    summary = {}
    for s in all_strats:
        reps_all = [r["strategies"][s]["repaired"] for r in bug_reports]
        reps_single = [r["strategies"][s]["repaired"] for r in bug_reports if r["edit_complexity"] == "single_edit"]
        fids_all = [r["strategies"][s]["final_fidelity"] for r in bug_reports]
        calls_all = [r["strategies"][s]["total_oracle_calls"] for r in bug_reports]
        summary[s] = {
            "repaired_all": int(sum(reps_all)),
            "total_all": len(reps_all),
            "repair_rate_all": float(np.mean(reps_all)),
            "repaired_single_edit": int(sum(reps_single)),
            "total_single_edit": len(reps_single),
            "repair_rate_single_edit": float(np.mean(reps_single)),
            "mean_final_fidelity": float(np.mean(fids_all)),
            "mean_total_oracle_calls": float(np.mean(calls_all)),
        }

    out = {
        "audit": {
            "total_bugs4q_entries": 42,
            "included_circuit_semantics_bugs": len(bug_reports),
            "excluded_non_circuit_entries": 32,
            "exclusion_note": "32 Bugs4Q entries involve Qiskit API/syntax migrations, runtime/import exceptions, plotting/drawing output, backend noise config, or classical Python defects rather than quantum gate/measurement semantics.",
        },
        "summary": summary,
        "per_bug": bug_reports,
    }
    out_path = ROOT / "experiments" / "bugs4q_results.json"
    with open(out_path, "w") as f:
        json.dump(out, f, indent=2)
    print(f"\nSaved Bugs4Q results to {out_path}")


if __name__ == "__main__":
    main()
