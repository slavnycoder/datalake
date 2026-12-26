#!/usr/bin/env python3
"""Antigen ranking step. Parsing and I/O live here; the rules live in cases.bio.

Nextflow puts pipelines/bin on PATH, so the process body calls this by name.
"""

import argparse
import csv
import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from cases.bio import Candidate, rank_candidates  # noqa: E402

COLUMNS = ["peptide", "hla", "affinity_nm", "expression_tpm", "vaf"]


def predict_affinity_nm(peptide: str, hla: str) -> float:
    """Deterministic stand-in for `mhcflurry-predict`, which needs the
    model weights named by refs.mhc_model and a ~200 MB download. Same input
    always scores the same, which is all the provenance demo needs. Production
    swaps this for the real predictor inside the tool container — and because
    refs.mhc_model is a declared pin, changing the model restamps this asset.
    """
    h = hashlib.sha256(f"{peptide}|{hla}".encode()).digest()
    return float(1 + int.from_bytes(h[:4], "big") % 1000)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--variants", required=True, help="TSV from the genomics asset")
    p.add_argument("--out", required=True)
    p.add_argument("--max-affinity-nm", type=float, required=True)
    p.add_argument("--min-expression-tpm", type=float, required=True)
    p.add_argument("--min-vaf", type=float, required=True)
    p.add_argument("--top-n", type=int, required=True)
    a = p.parse_args()

    with open(a.variants, newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))

    candidates = [
        Candidate(
            peptide=r["peptide"],
            hla=r["hla"],
            affinity_nm=predict_affinity_nm(r["peptide"], r["hla"]),
            expression_tpm=float(r["expression_tpm"]),
            vaf=float(r["vaf"]),
        )
        for r in rows
    ]

    kept = rank_candidates(
        candidates,
        max_affinity_nm=a.max_affinity_nm,
        min_expression_tpm=a.min_expression_tpm,
        min_vaf=a.min_vaf,
        top_n=a.top_n,
    )

    with open(a.out, "w", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(COLUMNS)
        for c in kept:
            w.writerow([c.peptide, c.hla, c.affinity_nm, c.expression_tpm, c.vaf])

    print(f"kept {len(kept)} of {len(candidates)} candidates", file=sys.stderr)


if __name__ == "__main__":
    main()
