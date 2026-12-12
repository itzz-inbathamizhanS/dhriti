"""Build a submission-ready Word (.docx) cover letter for Quantum Machine Intelligence."""

from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import parse_xml
from docx.shared import Inches, Pt

W_NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
OUT_PATH = Path(__file__).resolve().parent.parent / "paper" / "Cover_Letter_Inbathamizhan_S.docx"


def _set_font(run, size: float = 10.5, bold: bool = False, italic: bool = False) -> None:
    run.font.name = "Times New Roman"
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic
    rPr = run._r.get_or_add_rPr()
    rFonts = parse_xml(
        f'<w:rFonts {W_NS} w:ascii="Times New Roman" '
        'w:hAnsi="Times New Roman" w:cs="Times New Roman" w:eastAsia="Times New Roman"/>'
    )
    rPr.insert(0, rFonts)


def _add_para(
    doc: Document,
    text: str,
    bold_prefix: str | None = None,
    bold_all: bool = False,
    align: WD_ALIGN_PARAGRAPH = WD_ALIGN_PARAGRAPH.JUSTIFY,
    after: float = 6.0,
    before: float = 0.0,
    spacing: float = 1.15,
) -> None:
    p = doc.add_paragraph()
    p.alignment = align
    p.paragraph_format.space_before = Pt(before)
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.line_spacing = spacing
    if bold_prefix:
        _set_font(p.add_run(bold_prefix), bold=True)
    if text:
        _set_font(p.add_run(text), bold=bold_all)


def _add_bullet(doc: Document, text: str) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.left_indent = Inches(0.28)
    p.paragraph_format.first_line_indent = Inches(-0.18)
    p.paragraph_format.tab_stops.add_tab_stop(Inches(0.28), WD_TAB_ALIGNMENT.LEFT)
    p.paragraph_format.space_before = Pt(1)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.line_spacing = 1.15
    _set_font(p.add_run("•\t"))
    _set_font(p.add_run(text))


def main() -> None:
    doc = Document()
    doc.core_properties.author = "Inbathamizhan S"
    doc.core_properties.title = (
        "Cover Letter - DHṚTI: Hybrid Machine-Learning and Bio-Inspired Adaptive "
        "Strategy Selection for Automated Quantum Circuit Repair"
    )
    doc.core_properties.subject = "Submission to Quantum Machine Intelligence (Springer Nature)"

    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Times New Roman"
    normal_style.font.size = Pt(10.5)
    normal_style.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    normal_style.paragraph_format.line_spacing = 1.15

    for sec in doc.sections:
        sec.page_width = Inches(8.5)
        sec.page_height = Inches(11.0)
        sec.top_margin = Inches(0.85)
        sec.bottom_margin = Inches(0.85)
        sec.left_margin = Inches(0.95)
        sec.right_margin = Inches(0.95)

    _add_para(doc, "December 11, 2026", align=WD_ALIGN_PARAGRAPH.LEFT, after=10)
    _add_para(
        doc,
        "To:\nProf. Giovanni Acampora\nEditor-in-Chief\nQuantum Machine Intelligence (Springer Nature)",
        align=WD_ALIGN_PARAGRAPH.LEFT,
        after=10,
    )
    _add_para(
        doc,
        "DHṚTI: Hybrid Machine-Learning and Bio-Inspired Adaptive Strategy Selection "
        "for Automated Quantum Circuit Repair",
        bold_prefix="Subject: Research Article Submission — ",
        align=WD_ALIGN_PARAGRAPH.JUSTIFY,
        after=10,
    )
    _add_para(doc, "Dear Prof. Acampora,", align=WD_ALIGN_PARAGRAPH.LEFT, after=6)

    _add_para(
        doc,
        "Please find enclosed our Research Article manuscript entitled "
        "“DHṚTI: Hybrid Machine-Learning and Bio-Inspired Adaptive Strategy Selection "
        "for Automated Quantum Circuit Repair” for consideration in Quantum Machine Intelligence "
        "under the AI for Quantum Computing topic.",
        after=6,
    )

    _add_para(doc, "Context and Importance", bold_all=True, align=WD_ALIGN_PARAGRAPH.LEFT, before=4, after=3)
    _add_para(
        doc,
        "As quantum software scales in circuit depth and qubit count, debugging defective quantum programs "
        "remains substantially harder than classical software repair. Quantum states cannot be arbitrarily "
        "copied due to no-cloning, runtime observation collapses coherence, and subtle syntactic or readout "
        "faults—such as inverted control-target bindings, mis-tuned rotation angles, missing gates, or permuted "
        "classical measurement registers—can corrupt global output distributions. Existing automated quantum "
        "repair techniques concentrate largely on fault localization or uniform enumerative gate mutations without "
        "learning which repair operator best matches a defect signature or adapting reliably when unseen defect "
        "classes arise in practice.",
        after=6,
    )

    _add_para(doc, "Outline of the Research", bold_all=True, align=WD_ALIGN_PARAGRAPH.LEFT, before=4, after=3)
    _add_para(
        doc,
        "This study introduces DHṚTI, a closed-loop computational intelligence framework for automated quantum "
        "circuit repair combining slot-preserving Directed Acyclic Graph (DAG) synthesis, projective shot-based "
        "oracle comparison (StatevectorSampler, 4,096 shots), and leave-one-gate-removal Spectrum-Based Fault "
        "Localization (SBFL) with bio-adaptive operator selection. From 32 strictly circuit-observable structural, "
        "neighborhood, and spectral features free of ground-truth fault leakage, DHṚTI ranks eight complementary "
        "repair operators—including continuous parameter refinement via COBYLA and classical measurement rewiring—"
        "by fusing supervised tree-ensemble posteriors with biological DNA repair pathway priors (BER, NER, HR, "
        "and MMR), feasibility masking, and clonal immune memory.",
        after=6,
    )
    _add_para(
        doc,
        "Across 479 non-equivalent mutants spanning eight quantum algorithm families (3–10 qubits) under strict "
        "circuit-grouped five-fold cross-validation, Extra Trees achieves 64.9% Top-1 accuracy (90.6% Top-3, "
        "MRR 0.781) and bio-adaptive fusion achieves 63.0%, compared with 8.6% random, 17.7% frequency, and 26.1% "
        "static biological triage. On a held-out 38-circuit benchmark, DHṚTI matches QRep’s 68.4% (26/38) solve "
        "rate with higher mean final fidelity (0.909–0.911 vs. 0.892) while resolving parameter and "
        "control-target defects missed by QRep. Crucially, across ten genuine circuit and measurement defects audited "
        "from Bugs4Q, standalone Random Forest solves 60% (6/10) and QRep solves 40% (4/10), whereas hybrid "
        "bio-adaptive selection elevates the solve rate to 80% (8/10) in single-round mode and 90% (9/10, mean "
        "fidelity 0.983) within four iterative rounds by rescuing out-of-distribution measurement repairs.",
        after=6,
    )

    _add_para(
        doc,
        "Appropriateness for Quantum Machine Intelligence",
        bold_all=True,
        align=WD_ALIGN_PARAGRAPH.LEFT,
        before=4,
        after=3,
    )
    _add_para(
        doc,
        "This manuscript directly advances Quantum Machine Intelligence’s mission at the intersection of Quantum "
        "Computation and Artificial Intelligence (QCAI), specifically within the AI for Quantum Computing domain. "
        "It provides rigorous, leak-free evidence of both how supervised machine learning outperforms uniform "
        "enumerative quantum repair and why biological pathway regularization safeguards robustness under real-world "
        "distribution shifts.",
        after=6,
    )

    _add_para(doc, "Editorial Disclosures and Declarations", bold_all=True, align=WD_ALIGN_PARAGRAPH.LEFT, before=4, after=3)
    _add_bullet(
        doc,
        "This manuscript is original, has not been published previously, and is not under simultaneous consideration by any other journal.",
    )
    _add_bullet(
        doc,
        "No external funding was received, and the author has no relevant financial or non-financial competing interests to declare.",
    )
    _add_bullet(
        doc,
        "Large language model assistance used during codebase refactoring, test scaffolding, and manuscript drafting/copy-editing under human oversight is transparently documented in Section 3.6 of the manuscript in compliance with Springer Nature policies.",
    )
    _add_bullet(
        doc,
        "All source code, synthetic corpora, Bugs4Q ports, verification tests, and raw evaluation logs are openly archived at https://github.com/itzz-inbathamizhanS/dhriti.",
    )

    _add_para(
        doc,
        "Thank you for your time and consideration. I look forward to the Editorial Board’s and reviewers’ assessment.",
        before=4,
        after=10,
    )
    _add_para(doc, "Sincerely,", align=WD_ALIGN_PARAGRAPH.LEFT, after=10)
    _add_para(
        doc,
        "Inbathamizhan S (Corresponding Author)\n"
        "Department of Computer Science and Engineering\n"
        "Kalasalingam Academy of Research and Education\n"
        "Virudhunagar, Tamil Nadu, India\n"
        "Corresponding Address: Madurai, Tamil Nadu, India\n"
        "Email: itzz.inba05@gmail.com\n"
        "ORCID: https://orcid.org/0009-0008-3813-4772",
        align=WD_ALIGN_PARAGRAPH.LEFT,
        after=0,
    )

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(OUT_PATH))

    reloaded = Document(str(OUT_PATH))
    assert reloaded.core_properties.author == "Inbathamizhan S"
    print(f"Saved: {OUT_PATH}")
    print(f"Size bytes: {OUT_PATH.stat().st_size}")
    print(f"Author property: {reloaded.core_properties.author!r}")
    print(f"Paragraphs: {len(reloaded.paragraphs)}")


if __name__ == "__main__":
    main()
