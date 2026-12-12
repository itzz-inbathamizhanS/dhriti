"""Generate Springer Nature / Quantum Machine Intelligence publication figures.

Meets Snapp & Springer Nature artwork requirements:
- Raster PNG >= 1500 x 1200 px (7.4 x 5.2 in at 350 dpi -> 2590 x 1820 px)
- Vector EPS with embedded fonts (Type 42)
- Sans-serif typography (Arial / Helvetica / DejaVu Sans), >= 4.5:1 text contrast
- Okabe-Ito colorblind-safe palette paired with hatches/markers/annotations
- No embedded figure titles or captions inside artwork files
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
RESULTS_PATH = ROOT / "experiments" / "results_kfold.json"
BUGS4Q_PATH = ROOT / "experiments" / "bugs4q_results.json"
FIG_DIR = ROOT / "paper" / "figures"

plt.rcParams.update(
    {
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
        "font.size": 8.5,
        "axes.titlesize": 9.5,
        "axes.labelsize": 8.5,
        "xtick.labelsize": 7.8,
        "ytick.labelsize": 7.8,
        "legend.fontsize": 7.6,
        "axes.edgecolor": "#1F2937",
        "axes.labelcolor": "#111827",
        "xtick.color": "#111827",
        "ytick.color": "#111827",
        "text.color": "#111827",
        "ps.fonttype": 42,
        "pdf.fonttype": 42,
        "svg.fonttype": "none",
    }
)

# Okabe-Ito colorblind-safe palette
C_BLUE = "#0072B2"
C_ORANGE = "#D55E00"
C_GREEN = "#009E73"
C_PURPLE = "#CC79A7"
C_AMBER = "#E69F00"
C_SKY = "#56B4E9"
C_DARK = "#1F2937"
C_GRAY = "#6B7280"
C_LIGHT = "#F3F4F6"


def _save_fig(fig: plt.Figure, name: str) -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    png_path = FIG_DIR / f"{name}.png"
    eps_path = FIG_DIR / f"{name}.eps"
    fig.savefig(png_path, dpi=350, bbox_inches="tight", pad_inches=0.08, facecolor="white")
    fig.savefig(eps_path, format="eps", bbox_inches="tight", pad_inches=0.08, facecolor="white")
    plt.close(fig)


def make_fig1_architecture() -> None:
    """Fig. 1: Closed-loop architecture & bio-adaptive selector mechanism."""
    fig, ax = plt.subplots(figsize=(7.6, 5.8), dpi=350)
    ax.set_xlim(0, 102)
    ax.set_ylim(0, 78)
    ax.axis("off")

    def draw_box(x, y, w, h, title, body, fc, ec, title_fc=C_DARK, lw=1.4):
        box = FancyBboxPatch(
            (x, y),
            w,
            h,
            boxstyle="round,pad=0.45,rounding_size=1.2",
            facecolor=fc,
            edgecolor=ec,
            linewidth=lw,
        )
        ax.add_patch(box)
        ax.text(
            x + w / 2,
            y + h - 1.4,
            title,
            ha="center",
            va="top",
            fontsize=8.1,
            fontweight="bold",
            color=title_fc,
        )
        ax.text(
            x + w / 2,
            y + h - 4.3,
            body,
            ha="center",
            va="top",
            fontsize=6.9,
            color="#111827",
            linespacing=1.28,
        )

    def arrow(p1, p2, label="", rad=0.0, col=C_DARK, ls="-", lw=1.4, lpos=(0, 0)):
        arr = FancyArrowPatch(
            p1,
            p2,
            connectionstyle=f"arc3,rad={rad}",
            arrowstyle="-|>,head_length=5,head_width=3",
            color=col,
            linewidth=lw,
            linestyle=ls,
        )
        ax.add_patch(arr)
        if label:
            ax.text(
                lpos[0],
                lpos[1],
                label,
                fontsize=6.7,
                color=col,
                ha="center",
                va="center",
                fontweight="bold",
                bbox=dict(boxstyle="round,pad=0.18", facecolor="white", edgecolor="none"),
            )

    # Top row (y = 58..74): Detection & Localization pipeline
    draw_box(
        3,
        58,
        20.5,
        15.5,
        "1. Circuit IR & Parser",
        "DAG topological ordering\nIn-place slot indexing\nMeasurement map preserved\n32-D structural parsing",
        "#EFF6FF",
        C_BLUE,
    )
    draw_box(
        27.5,
        58,
        20.5,
        15.5,
        "2. Projective Oracle",
        "StatevectorSampler (4096)\nFidelity F(C, E) < 0.95\nKL & Hellinger divergence\nOracle call counter",
        "#FEF3C7",
        C_AMBER,
    )
    draw_box(
        52,
        58,
        20.5,
        15.5,
        "3. SBFL Localizer",
        "Leave-one-gate removal\nDelta-F & |Delta-F| score\nCombined impact gain\nTop-K suspect ranking",
        "#ECFDF5",
        C_GREEN,
    )
    draw_box(
        76.5,
        58,
        20.5,
        15.5,
        "4. Characterization",
        "32 observable features:\n- Global circuit topology\n- Suspect gate context\n- SBFL & oracle spectra",
        "#FDF2F8",
        C_PURPLE,
    )

    arrow((24.1, 65.8), (26.9, 65.8))
    arrow((48.6, 65.8), (51.4, 65.8))
    arrow((73.1, 65.8), (75.9, 65.8))

    # Middle center (y = 25..50): Bio-Adaptive Selector + Left Repair Synthesis
    outer = FancyBboxPatch(
        (28, 25),
        69,
        25.5,
        boxstyle="round,pad=0.45,rounding_size=1.5",
        facecolor="#F8FAFC",
        edgecolor=C_DARK,
        linewidth=1.5,
    )
    ax.add_patch(outer)
    ax.text(
        62.5,
        49.5,
        "5. Bio-Adaptive Strategy Selector (HOW)",
        ha="center",
        va="top",
        fontsize=8.6,
        fontweight="bold",
        color=C_DARK,
    )

    draw_box(
        29.8,
        29.2,
        14.8,
        16.5,
        "Feasibility Mask",
        "Hard biological gate\neligibility M(op | x)\nZeroes impossible ops\n(e.g. Swap on 1Q)",
        "#FFFFFF",
        C_DARK,
        lw=1.1,
    )
    draw_box(
        46.1,
        29.2,
        15.6,
        16.5,
        "ML Posterior P_ML",
        "Tree / ensemble model\nGroupKFold-trained\non 32-D fault vector\n(weight = 1-w_b-w_m)",
        "#EFF6FF",
        C_BLUE,
        lw=1.1,
    )
    draw_box(
        63.2,
        29.2,
        16.0,
        16.5,
        "DNA Pathway P_bio",
        "BER: Point / rotation\nNER: Excision / insert\nHR: Ctrl / order swap\nMMR: Readout align",
        "#ECFDF5",
        C_GREEN,
        lw=1.1,
    )
    draw_box(
        80.7,
        29.2,
        14.8,
        16.5,
        "Immune Memory",
        "Cosine clonal recall\nfrom RepairHistory\nOnline adaptation\n(weight w_m)",
        "#FFF7ED",
        C_ORANGE,
        lw=1.1,
    )

    ax.text(
        62.5,
        26.1,
        "Score(op | x) = Norm( M(op|x) * [ (1 - w_b - w_m) P_ML + w_b P_bio + w_m M_hist ] )",
        ha="center",
        va="bottom",
        fontsize=6.9,
        fontweight="bold",
        color=C_DARK,
    )

    arrow((86.8, 57.4), (86.8, 51.2), label="x in R^32", lpos=(91.5, 54.3), col=C_PURPLE)

    # Left middle box: In-Place Repair Synthesis (x = 3..21)
    draw_box(
        3,
        25,
        19.5,
        25.5,
        "6. In-Place Synthesis",
        "8 Quantum Repair Ops\n+ COBYLA tuning\nQASM sig. dedup\nSlot-preserving DAG\nStrict oracle check",
        "#FFF7ED",
        C_ORANGE,
    )

    arrow((27.4, 37.8), (23.1, 37.8), label="Ranked\nOps", lpos=(25.25, 41.2), col=C_DARK)

    # Bottom row (y = 3..15): 3 Clean Outcomes
    draw_box(
        3,
        3,
        27.5,
        12.5,
        "Verified Repaired Circuit",
        "F >= 0.95 validated patch\nLogged into RepairHistory",
        "#DCFCE7",
        C_GREEN,
    )
    draw_box(
        35.5,
        3,
        31.0,
        12.5,
        "Multi-Round Continuation",
        "If 0.95 > F_best > F_0 + 0.01 (<=4 rounds):\nAccept intermediate edit & re-localize",
        "#FEF9C3",
        C_AMBER,
    )
    draw_box(
        71.5,
        3,
        25.5,
        12.5,
        "Exhaustion Boundary",
        "Complex multi-gate synthesis\n(e.g. uncompute blocks) logged",
        "#FEE2E2",
        "#B91C1C",
    )

    # Orthogonal non-crossing arrows from Synthesis (bottom y=25) to Bottom outcomes (top y=15.5)
    arrow((12.7, 24.4), (12.7, 16.1), label="F >= 0.95", lpos=(12.7, 20.3), col=C_GREEN)
    arrow((16.5, 24.4), (43.0, 16.1), label="Partial Gain", lpos=(30.0, 20.6), col=C_AMBER)
    arrow((20.0, 24.4), (78.0, 16.1), label="Budget Limit", lpos=(55.5, 20.6), col="#B91C1C", ls="--")

    # Clean outer routing channels for feedbacks (zero box intersections!)
    # 1. Immune memory feedback along right corridor x=99.6
    pts_imm_x = [16.5, 16.5, 99.6, 99.6, 96.2]
    pts_imm_y = [2.6, 1.0, 1.0, 37.4, 37.4]
    ax.plot(pts_imm_x[:-1], pts_imm_y[:-1], color=C_ORANGE, ls="--", lw=1.4)
    arrow((99.6, 37.4), (96.0, 37.4), col=C_ORANGE, ls="--", lw=1.4)
    ax.text(
        58.0,
        1.1,
        "Online Clonal Immune Memory Update (RepairRecord)",
        fontsize=6.7,
        color=C_ORANGE,
        ha="center",
        va="center",
        fontweight="bold",
        bbox=dict(boxstyle="round,pad=0.18", facecolor="white", edgecolor="none"),
    )

    # 2. Multi-round re-localize channel along x=24.8 vertical gap between box 6 and box 5 (y=16.1 -> 54.0 -> 62.2)
    ax.plot([49.0, 49.0, 25.0, 25.0], [16.0, 18.2, 18.2, 54.5], color=C_BLUE, ls=":", lw=1.5)
    arrow((25.0, 54.5), (51.5, 61.5), label="Re-localize Next Edit", lpos=(37.5, 54.5), col=C_BLUE, ls=":", lw=1.5, rad=0.0)

    fig.tight_layout(pad=0.15)
    _save_fig(fig, "Fig1")


def make_fig2_kfold_and_importance(results: dict) -> None:
    """Fig. 2: 5-fold GroupKFold comparison (a) and top-12 feature importances (b)."""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7.5, 5.1), dpi=350, gridspec_kw={"width_ratios": [1.15, 1.0]})

    label_map = {
        "random": "Random",
        "frequency": "Frequency",
        "bio_pathway_triage": "Bio-Pathway",
        "ml_mlp": "MLP",
        "ml_logistic": "Logistic Reg.",
        "ml_random_forest": "Random Forest",
        "dhriti_bio_adaptive": "BioAdaptive (RF+Bio)",
        "ml_hist_gb": "HistGB",
        "ml_extra_trees": "Extra Trees",
    }
    summ = results["group_kfold"]["summary"]
    order = sorted(summ.keys(), key=lambda k: summ[k]["top1_mean"])
    y = np.arange(len(order))
    h = 0.26

    top1 = [summ[k]["top1_mean"] for k in order]
    top1_std = [summ[k]["top1_std"] for k in order]
    mrr = [summ[k]["mrr_mean"] for k in order]
    mrr_std = [summ[k]["mrr_std"] for k in order]
    top3 = [summ[k]["top3_mean"] for k in order]
    top3_std = [summ[k]["top3_std"] for k in order]

    ax1.barh(y - h, top1, height=h, xerr=top1_std, color=C_BLUE, edgecolor=C_DARK, lw=0.6, hatch="///", label="Top-1 Accuracy", error_kw={"elinewidth": 0.9, "capsize": 2})
    ax1.barh(y, mrr, height=h, xerr=mrr_std, color=C_ORANGE, edgecolor=C_DARK, lw=0.6, hatch="...", label="MRR", error_kw={"elinewidth": 0.9, "capsize": 2})
    ax1.barh(y + h, top3, height=h, xerr=top3_std, color=C_GREEN, edgecolor=C_DARK, lw=0.6, label="Top-3 Accuracy", error_kw={"elinewidth": 0.9, "capsize": 2})

    for i, val in enumerate(top1):
        ax1.text(val + top1_std[i] + 0.015, y[i] - h, f"{val:.3f}", va="center", fontsize=6.8, fontweight="bold", color=C_BLUE)

    ax1.set_yticks(y)
    ax1.set_yticklabels([label_map.get(k, k) for k in order], fontsize=7.8)
    ax1.set_xlim(0, 1.07)
    ax1.set_xlabel("Score (5-Fold GroupKFold Mean ± SD)")
    ax1.grid(axis="x", linestyle="--", alpha=0.4)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)
    ax1.legend(loc="lower right", frameon=True, facecolor="white", framealpha=1.0)
    ax1.text(-0.02, 1.03, "(a)", transform=ax1.transAxes, fontsize=9.5, fontweight="bold")

    # Panel (b): Top-12 Feature Importances
    fi = sorted(results["feature_importances"].items(), key=lambda kv: kv[1], reverse=True)[:12]
    fi.reverse()
    f_names = [k for k, _ in fi]
    f_vals = [v for _, v in fi]

    def feat_group(name: str):
        if "sbfl" in name or "suspiciousness" in name:
            return ("SBFL Spectrum", C_GREEN, "///")
        if name in {"kl_divergence", "hellinger_distance", "output_deviation", "baseline_fidelity"}:
            return ("Oracle Divergence", C_ORANGE, "...")
        if name in {"suspect_gate_type_encoded", "relative_position", "prev_same_qubit_gate_encoded", "next_same_qubit_gate_encoded", "local_gate_density", "has_parameters", "is_controlled", "is_entangling", "suspect_num_qubits", "parameter_value_norm", "suspect_layer_ratio"}:
            return ("Local Gate Context", C_BLUE, "")
        return ("Global Topology", C_PURPLE, "xxx")

    pretty_names = {
        "suspect_gate_type_encoded": "Suspect gate type",
        "kl_divergence": "KL divergence",
        "relative_position": "Relative slot position",
        "sbfl_delta_fidelity": "SBFL delta-fidelity",
        "output_deviation": "Output L1 deviation",
        "suspiciousness_score": "SBFL impact gain",
        "hellinger_distance": "Hellinger distance",
        "sbfl_abs_impact": "SBFL |delta-fidelity|",
        "prev_same_qubit_gate_encoded": "Prev gate (same qubit)",
        "entangling_ratio": "Entangling gate ratio",
        "has_parameters": "Parameterized gate flag",
        "circuit_depth": "Circuit depth",
    }

    y2 = np.arange(len(f_names))
    seen_groups = set()
    for i, (fn, fv) in enumerate(zip(f_names, f_vals)):
        grp, col, pat = feat_group(fn)
        lbl = grp if grp not in seen_groups else None
        seen_groups.add(grp)
        ax2.barh(y2[i], fv, height=0.66, color=col, edgecolor=C_DARK, lw=0.6, hatch=pat, label=lbl)
        ax2.text(fv + 0.0015, y2[i], f"{fv:.3f}", va="center", fontsize=6.9)

    ax2.set_yticks(y2)
    ax2.set_yticklabels([pretty_names.get(k, k) for k in f_names], fontsize=7.6)
    ax2.set_xlim(0, 0.086)
    ax2.set_xlabel("Random Forest Gini Importance")
    ax2.grid(axis="x", linestyle="--", alpha=0.4)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.legend(loc="upper center", bbox_to_anchor=(0.48, -0.13), ncol=2, frameon=True, facecolor="white", framealpha=1.0, fontsize=7.2)
    ax2.text(-0.02, 1.03, "(b)", transform=ax2.transAxes, fontsize=9.5, fontweight="bold")

    fig.tight_layout(w_pad=2.0)
    _save_fig(fig, "Fig2")


def make_fig3_lofo_and_ablations(results: dict) -> None:
    """Fig. 3: Leave-One-Family-Out zero-shot (a) and SBFL/bio-weight ablations (b)."""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7.5, 5.1), dpi=350, gridspec_kw={"width_ratios": [1.3, 1.0]})

    lofo = results["leave_one_family_out"]
    fams = sorted(lofo.keys(), key=lambda f: lofo[f]["dhriti_bio_adaptive"]["top1"])
    x = np.arange(len(fams))
    w = 0.21

    for idx, (skey, lbl, col, pat) in enumerate(
        [
            ("frequency", "Frequency", C_GRAY, "..."),
            ("bio_pathway_triage", "Bio-Pathway", C_AMBER, "///"),
            ("ml_random_forest", "Random Forest", C_BLUE, ""),
            ("dhriti_bio_adaptive", "BioAdaptive", C_GREEN, "xxx"),
        ]
    ):
        vals = [lofo[f][skey]["top1"] for f in fams]
        ax1.bar(x + (idx - 1.5) * w, vals, width=w, color=col, edgecolor=C_DARK, lw=0.5, hatch=pat, label=lbl)

    fam_short = {
        "bell_ghz": "Bell/GHZ",
        "entangled_chain": "Ent. Chain",
        "qaoa_like": "QAOA-like",
        "qft_like": "QFT-like",
        "random_deep": "Random Deep",
        "rotation": "Rotation",
        "superposition": "Superpos.",
        "vqe_ansatz": "VQE Ansatz",
    }
    ax1.set_xticks(x)
    ax1.set_xticklabels([fam_short.get(f, f) for f in fams], rotation=28, ha="right", fontsize=7.5)
    ax1.set_ylim(0, 0.72)
    ax1.set_ylabel("Zero-Shot LOFO Top-1 Accuracy")
    ax1.grid(axis="y", linestyle="--", alpha=0.4)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)
    ax1.legend(loc="upper left", ncol=2, frameon=True, facecolor="white", framealpha=1.0)
    ax1.text(-0.02, 1.03, "(a)", transform=ax1.transAxes, fontsize=9.5, fontweight="bold")

    # Panel (b): Bio-weight curve + SBFL location sensitivity
    bio_ab = results["bio_weight_ablation"]
    sbfl_ab = results["sbfl_location_ablation"]

    weights = [0.00, 0.10, 0.15, 0.25, 0.35]
    keys = [
        "rf_plus_feasibility_mask",
        "bio_adaptive_w0.10",
        "bio_adaptive_w0.15",
        "bio_adaptive_w0.25",
        "bio_adaptive_w0.35",
    ]
    w_top1 = [bio_ab[k]["top1_mean"] for k in keys]
    w_mrr = [bio_ab[k]["mrr_mean"] for k in keys]

    ax2.plot(weights, w_top1, marker="o", ms=5.5, color=C_BLUE, lw=1.8, label="BioAdaptive Top-1 (GT Gate)")
    ax2.plot(weights, w_mrr, marker="s", ms=5.5, color=C_GREEN, lw=1.8, label="BioAdaptive MRR (GT Gate)")

    # Reference lines for SBFL Top-1 predicted gate
    rf_sbfl_top1 = sbfl_ab["rf_at_sbfl_top1"]["top1_mean"]
    rf_sbfl_mrr = sbfl_ab["rf_at_sbfl_top1"]["mrr_mean"]
    ax2.axhline(rf_sbfl_top1, color=C_ORANGE, ls="--", lw=1.3, label=f"RF @ SBFL Top-1 ({rf_sbfl_top1:.3f})")
    ax2.axhline(rf_sbfl_mrr, color=C_PURPLE, ls=":", lw=1.5, label=f"RF MRR @ SBFL Top-1 ({rf_sbfl_mrr:.3f})")

    for wx, wt, wm in zip(weights, w_top1, w_mrr):
        ax2.text(wx, wt - 0.022, f"{wt:.3f}", ha="center", fontsize=6.7, color=C_BLUE)
        ax2.text(wx, wm + 0.012, f"{wm:.3f}", ha="center", fontsize=6.7, color=C_GREEN)

    ax2.set_xticks(weights)
    ax2.set_xlim(-0.03, 0.38)
    ax2.set_ylim(0.45, 0.84)
    ax2.set_xlabel("Biological Pathway Fusion Weight $w_b$")
    ax2.set_ylabel("5-Fold GroupKFold Score")
    ax2.grid(True, linestyle="--", alpha=0.4)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.legend(loc="lower right", frameon=True, facecolor="white", framealpha=1.0, fontsize=6.9)
    ax2.text(-0.02, 1.03, "(b)", transform=ax2.transAxes, fontsize=9.5, fontweight="bold")

    fig.tight_layout(w_pad=1.8)
    _save_fig(fig, "Fig3")


def make_fig4_e2e_and_bugs4q(results: dict, bugs4q: dict) -> None:
    """Fig. 4: Bugs4Q per-bug fidelity matrix (a) & End-to-End repair vs oracle calls (b)."""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7.6, 5.2), dpi=350, gridspec_kw={"width_ratios": [1.35, 1.0]})

    # Panel (a): Annotated fidelity heatmap across all 10 Bugs4Q circuits
    per_bug = bugs4q["per_bug"]
    bug_labels = [
        f"{r['bug_id'].replace('Bugs4Q-', '')} ({'1E' if r['edit_complexity']=='single_edit' else 'ME'})"
        for r in per_bug
    ]
    cols = [
        ("initial", "Initial"),
        ("qrep_baseline", "QRep"),
        ("ml_random_forest", "ML-RF"),
        ("dhriti_bio_adaptive", "BioAd-1R"),
        ("dhriti_iterative_4round", "BioAd-4R"),
    ]

    mat = np.zeros((len(per_bug), len(cols)))
    pass_mat = np.zeros((len(per_bug), len(cols)), dtype=bool)
    for i, r in enumerate(per_bug):
        for j, (ck, _) in enumerate(cols):
            if ck == "initial":
                mat[i, j] = r["initial_fidelity"]
                pass_mat[i, j] = False
            else:
                mat[i, j] = r["strategies"][ck]["final_fidelity"]
                pass_mat[i, j] = bool(r["strategies"][ck]["repaired"])

    im = ax1.imshow(mat, cmap="YlGnBu", vmin=0.0, vmax=1.0, aspect="auto")
    ax1.set_xticks(np.arange(len(cols)))
    ax1.set_xticklabels([c[1] for c in cols], fontsize=7.6)
    ax1.set_yticks(np.arange(len(bug_labels)))
    ax1.set_yticklabels(bug_labels, fontsize=7.6)

    for i in range(mat.shape[0]):
        for j in range(mat.shape[1]):
            v = mat[i, j]
            txt_col = "white" if v >= 0.58 else "#111827"
            if j == 0:
                txt = f"{v:.2f}"
            else:
                mark = "PASS" if pass_mat[i, j] else "FAIL"
                txt = f"{v:.2f}\n{mark}"
            ax1.text(j, i, txt, ha="center", va="center", fontsize=6.4, fontweight="bold" if pass_mat[i, j] else "normal", color=txt_col)

    # Separator line between single-edit and multi-edit? Sort rows by edit_complexity cleanly?
    # Keep natural Bugs4Q order (id8..id39) matching table, clear 1E/ME tags!
    ax1.set_xlabel("Method / Stage on Bugs4Q (n = 10)")
    cbar = fig.colorbar(im, ax=ax1, fraction=0.045, pad=0.03)
    cbar.set_label("Output Fidelity F", fontsize=7.6)
    cbar.ax.tick_params(labelsize=7.0)
    ax1.text(-0.02, 1.03, "(a)", transform=ax1.transAxes, fontsize=9.5, fontweight="bold")

    # Panel (b): Repair Rate (%) vs Total Oracle Calls (Synthetic E2E + Bugs4Q)
    e2e = results["end_to_end"]
    b_sum = bugs4q["summary"]

    strat_meta = [
        ("random", "Random", C_GRAY, "v"),
        ("frequency", "Frequency", C_AMBER, "^"),
        ("bio_pathway_triage", "Bio-Pathway", C_PURPLE, "D"),
        ("ml_random_forest", "ML-RF", C_BLUE, "s"),
        ("dhriti_bio_adaptive", "BioAdaptive 1R", C_GREEN, "o"),
        ("qrep_baseline", "QRep", C_ORANGE, "P"),
    ]

    for skey, lbl, col, mk in strat_meta:
        ex, ey = e2e[skey]["mean_total_oracle_calls"], e2e[skey]["repair_rate"] * 100.0
        bx, by = b_sum[skey]["mean_total_oracle_calls"], b_sum[skey]["repair_rate_all"] * 100.0
        ax2.scatter(ex, ey, s=68, color=col, marker=mk, edgecolor=C_DARK, lw=0.8, zorder=4)
        ax2.scatter(bx, by, s=68, facecolors="none", edgecolors=col, marker=mk, lw=1.6, zorder=4)

    # BioAdaptive 4R on Bugs4Q
    b4x, b4y = b_sum["dhriti_iterative_4round"]["mean_total_oracle_calls"], b_sum["dhriti_iterative_4round"]["repair_rate_all"] * 100.0
    ax2.scatter(b4x, b4y, s=82, facecolors="none", edgecolors=C_GREEN, marker="*", lw=1.6, zorder=5)

    # Clear custom legend for shapes + benchmark markers
    legend_handles = [
        plt.Line2D([0], [0], marker="o", color="w", markerfacecolor=C_DARK, label="Synthetic E2E (filled, n=38)", markersize=6.5),
        plt.Line2D([0], [0], marker="o", color="w", markerfacecolor="none", markeredgecolor=C_DARK, markeredgewidth=1.4, label="Bugs4Q Real (hollow, n=10)", markersize=6.5),
    ] + [
        plt.Line2D([0], [0], marker=mk, color="w", markerfacecolor=col, markeredgecolor=C_DARK, label=lbl, markersize=6.5)
        for _, lbl, col, mk in strat_meta
    ] + [
        plt.Line2D([0], [0], marker="*", color="w", markerfacecolor="none", markeredgecolor=C_GREEN, markeredgewidth=1.4, label="BioAdaptive 4R (Bugs4Q)", markersize=8.5)
    ]

    ax2.annotate("QRep\n(Bugs4Q)", xy=(b_sum["qrep_baseline"]["mean_total_oracle_calls"], 40.5), xytext=(47.8, 49.0),
                 arrowprops=dict(arrowstyle="-|>", color=C_ORANGE, lw=0.9),
                 fontsize=6.7, color=C_ORANGE, ha="center", fontweight="bold")
    ax2.annotate("BioAd-1R\n(Bugs4Q)", xy=(b_sum["dhriti_bio_adaptive"]["mean_total_oracle_calls"], 80), xytext=(53, 86),
                 fontsize=6.7, color=C_GREEN, ha="center", fontweight="bold")
    ax2.annotate("BioAd-4R\n(90%)", xy=(b4x, b4y), xytext=(89, 92),
                 fontsize=6.7, color=C_GREEN, ha="center", fontweight="bold")
    ax2.annotate("QRep (Syn)", xy=(e2e["qrep_baseline"]["mean_total_oracle_calls"], 68.4), xytext=(39.5, 73.0),
                 fontsize=6.5, color=C_ORANGE, ha="center")

    ax2.set_xlim(28, 108)
    ax2.set_ylim(32, 102)
    ax2.set_xlabel("Mean Total Oracle Calls (Loc + Repair)")
    ax2.set_ylabel("End-to-End Repair Rate (%)")
    ax2.grid(True, linestyle="--", alpha=0.4)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.legend(handles=legend_handles, loc="lower right", frameon=True, facecolor="white", framealpha=1.0, fontsize=6.3, ncol=1)
    ax2.text(-0.02, 1.03, "(b)", transform=ax2.transAxes, fontsize=9.5, fontweight="bold")

    fig.tight_layout(w_pad=1.8)
    _save_fig(fig, "Fig4")


def main() -> None:
    results = json.loads(RESULTS_PATH.read_text(encoding="utf-8"))
    bugs4q = json.loads(BUGS4Q_PATH.read_text(encoding="utf-8"))

    make_fig1_architecture()
    make_fig2_kfold_and_importance(results)
    make_fig3_lofo_and_ablations(results)
    make_fig4_e2e_and_bugs4q(results, bugs4q)

    from PIL import Image

    for p in sorted(FIG_DIR.glob("Fig*.png")):
        with Image.open(p) as im:
            print(f"{p.name}: {im.size[0]} x {im.size[1]} px (Snapp min >=1500x1200: {im.size[0]>=1500 and im.size[1]>=1200})")


if __name__ == "__main__":
    main()
