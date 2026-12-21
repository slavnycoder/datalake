"""Pure functions. No I/O, no ORM, no globals, no clock.

Everything a step needs arrives as an argument, so the orchestrator is a
swappable detail and every function is testable without a database. This is
the whole reason the rest of the repo can stay small.

Run the self-check:  python3 cases/bio.py
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

# --------------------------------------------------------------------------
# content addressing
# --------------------------------------------------------------------------


def fingerprint(*, inputs: dict, refs: dict, containers: dict, code_version: str) -> str:
    """Identity of a computation = hash of everything that changes its meaning.

    Execution parameters (cpus, memory, spot vs on-demand, retries) are
    deliberately NOT arguments. Mixing them in would invalidate a whole cohort
    the day someone changes instance type.
    """
    payload = json.dumps(
        {"inputs": inputs, "refs": refs, "containers": containers, "code": code_version},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


# --------------------------------------------------------------------------
# antigen candidate selection
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Candidate:
    peptide: str
    hla: str
    affinity_nm: float  # predicted MHC binding, lower is stronger
    expression_tpm: float
    vaf: float  # variant allele frequency in the tumour


def rank_candidates(
    candidates: list[Candidate],
    *,
    max_affinity_nm: float = 500.0,
    min_expression_tpm: float = 1.0,
    min_vaf: float = 0.05,
    top_n: int = 20,
) -> list[Candidate]:
    """Filter, then rank. Ties break on peptide so two runs cannot disagree —
    a non-deterministic sort here would silently break reproducibility."""
    kept = [
        c
        for c in candidates
        if c.affinity_nm <= max_affinity_nm
        and c.expression_tpm >= min_expression_tpm
        and c.vaf >= min_vaf
    ]
    kept.sort(key=lambda c: (c.affinity_nm, -c.expression_tpm, c.peptide))
    return kept[:top_n]


# --------------------------------------------------------------------------
# mRNA construct design
# --------------------------------------------------------------------------

LINKER = "GPGPG"  # standard spacer; discourages processing across junctions


def build_polypeptide(peptides: list[str], linker: str = LINKER) -> str:
    return linker.join(peptides)


def junction_kmers(peptides: list[str], linker: str = LINKER, k: int = 9) -> list[str]:
    """k-mers that span a junction: epitopes the construct invents and the
    tumour never had. You screen these out — you do not vaccinate against them."""
    seq = build_polypeptide(peptides, linker)
    kmers, pos = set(), 0
    for p in peptides[:-1]:
        pos += len(p)
        lo, hi = max(0, pos - k + 1), min(len(seq) - k, pos + len(linker) - 1)
        kmers.update(seq[i : i + k] for i in range(lo, hi + 1))
        pos += len(linker)
    return sorted(kmers)


def codon_optimize(peptide: str, codon_table: dict[str, str]) -> str:
    """One codon per residue, no sampling — same peptide always gives the same
    mRNA. A stochastic optimiser would make the output unreproducible."""
    try:
        return "".join(codon_table[aa] for aa in peptide)
    except KeyError as e:
        raise ValueError(f"no codon for residue {e.args[0]!r}") from None


def build_mrna(
    peptides: list[str],
    *,
    utr5: str,
    utr3: str,
    codon_table: dict[str, str],
    linker: str = LINKER,
    poly_a: int = 120,
) -> str:
    cds = codon_optimize(build_polypeptide(peptides, linker), codon_table)
    return f"{utr5}AUG{cds}UGA{utr3}{'A' * poly_a}"


def screen_motifs(mrna: str, forbidden: dict[str, str]) -> list[str]:
    """forbidden: name -> motif. Restriction sites, cryptic splice donors,
    poly-U stretches that destabilise the transcript."""
    return sorted(name for name, motif in forbidden.items() if motif in mrna)


# --------------------------------------------------------------------------

if __name__ == "__main__":
    fp = dict(
        inputs={"subject_id": "P047"},
        refs={"genome": "GRCh38.p14"},
        containers={"sarek": "sha256:9f3b"},
        code_version="abc123",
    )
    assert fingerprint(**fp) == fingerprint(**fp), "must be deterministic"
    assert fingerprint(**{**fp, "code_version": "def456"}) != fingerprint(**fp)
    assert fingerprint(**{**fp, "refs": {"genome": "GRCh37"}}) != fingerprint(**fp)

    cands = [
        Candidate("SIINFEKL", "A*02:01", 12.0, 40.0, 0.4),
        Candidate("KRWIILGLNK", "B*07:02", 90.0, 5.0, 0.2),
        Candidate("WEAKBINDER", "A*01:01", 9000.0, 80.0, 0.5),  # affinity
        Candidate("NOTEXPRESS", "A*02:01", 20.0, 0.1, 0.5),  # expression
        Candidate("SUBCLONALX", "A*02:01", 20.0, 50.0, 0.01),  # vaf
    ]
    kept = rank_candidates(cands)
    assert [c.peptide for c in kept] == ["SIINFEKL", "KRWIILGLNK"], kept
    assert rank_candidates(cands) == rank_candidates(list(reversed(cands)))

    assert build_polypeptide(["AAA", "CCC"]) == "AAAGPGPGCCC"
    assert junction_kmers(["AAA", "CCC"], k=3) == ["AAG", "AGP", "GCC", "GPG", "PGC", "PGP"]
    assert junction_kmers(["AAA"]) == [], "single peptide has no junction"

    table = {"A": "GCU", "C": "UGU", "G": "GGU", "P": "CCU"}
    mrna = build_mrna(["AA", "CC"], utr5="UUU", utr3="GGG", codon_table=table, poly_a=3)
    assert mrna == "UUUAUG" + "GCUGCU" + "GGUCCUGGUCCUGGU" + "UGUUGU" + "UGA" + "GGG" + "AAA", mrna
    try:
        codon_optimize("AX", table)
    except ValueError as e:
        assert "'X'" in str(e)
    else:
        raise AssertionError("unknown residue must raise")

    assert screen_motifs("AAAGAAUUCAAA", {"EcoRI": "GAAUUC", "BamHI": "GGAUCC"}) == ["EcoRI"]

    print("ok")
