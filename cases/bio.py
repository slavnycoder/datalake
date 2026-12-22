"""Pure functions. No I/O, no ORM, no globals, no clock.

Everything a step needs arrives as an argument, so the orchestrator is a
swappable detail and every function is testable without a database. This is
the whole reason the rest of the repo can stay small.

Run the self-check:  python3 cases/bio.py
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from graphlib import TopologicalSorter

# --------------------------------------------------------------------------
# content addressing
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Asset:
    """One step.

    `pins` are dotted keys into pins.toml and `code_paths` are the files this
    asset is made of — an asset declares what it actually reads, so changing
    the codon table does not invalidate alignment.

    Both are derived, never hand-typed version strings: a `code_version = "v9"`
    that someone forgets to bump is a stale result wearing a fresh fingerprint.
    """

    code_paths: tuple[str, ...]
    deps: tuple[str, ...] = ()
    pins: tuple[str, ...] = field(default_factory=tuple)


def _pin(pins: dict, dotted: str):
    cur = pins
    for part in dotted.split("."):
        try:
            cur = cur[part]
        except (KeyError, TypeError):
            raise ValueError(f"no pin {dotted!r} in pins.toml") from None
    return cur


def fingerprint(
    asset: str, *, assets: dict[str, Asset], subject_id: str, pins: dict, code: dict[str, str]
) -> str:
    """Hash of everything that changes the meaning of this result — including,
    recursively, the fingerprints of its upstreams.

    The chain is the point. A flat hash lets `construct` keep looking fresh
    after `antigens` was recomputed, and silently ship a construct derived
    from an antigen list that no longer exists.

    Two things are deliberately absent:

    - Execution parameters (cpus, memory, spot, retries). They change cost and
      speed, never meaning.
    - The driver image digest. It changes on every commit, so hashing it would
      restamp every asset for a one-character edit anywhere and defeat the
      per-asset granularity this function exists for. The environment that can
      actually change a result is the tool container, and that is a declared
      pin. The driver digest is provenance — recorded on the row, not hashed.
    """
    a = assets[asset]
    parts = [f"subject={subject_id}"]
    for p in sorted(a.code_paths):
        if p not in code:
            raise ValueError(f"no code version for {p!r}")
        parts.append(f"code:{p}={code[p]}")
    parts += [f"pin:{k}={_pin(pins, k)}" for k in sorted(a.pins)]
    parts += [
        f"dep:{d}="
        + fingerprint(d, assets=assets, subject_id=subject_id, pins=pins, code=code)
        for d in sorted(a.deps)
    ]
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]


def order(assets: dict[str, Asset]) -> list[str]:
    """Upstream-first. Raises graphlib.CycleError on a cycle — free validation."""
    return list(TopologicalSorter({k: set(v.deps) for k, v in assets.items()}).static_order())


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
    import copy

    PINS = {
        "refs": {"genome": "GRCh38.p14", "mhc_model": "mhcflurry-2.1.0", "utr_library": "utr-v4"},
        "containers": {"sarek": "sha256:9f3b"},
        "thresholds": {"max_affinity_nm": 500.0},
    }
    GRAPH = {
        "genomics": Asset(("genomics.nf",), pins=("refs.genome", "containers.sarek")),
        "antigens": Asset(
            ("antigens.nf",),
            deps=("genomics",),
            pins=("refs.mhc_model", "thresholds.max_affinity_nm"),
        ),
        "construct": Asset(("construct.nf",), deps=("antigens",), pins=("refs.utr_library",)),
    }
    CODE = {"genomics.nf": "aaa", "antigens.nf": "bbb", "construct.nf": "ccc"}
    fp = lambda a, pins=PINS, graph=GRAPH, code=CODE: fingerprint(  # noqa: E731
        a, assets=graph, subject_id="P047", pins=pins, code=code
    )

    assert order(GRAPH) == ["genomics", "antigens", "construct"]
    base = {a: fp(a) for a in GRAPH}
    assert base == {a: fp(a) for a in GRAPH}, "must be deterministic"

    # the cascade: editing antigens.nf must restamp construct too
    c = CODE | {"antigens.nf": "bbb2"}
    assert fp("genomics", code=c) == base["genomics"], "upstream must not move"
    assert fp("antigens", code=c) != base["antigens"]
    assert fp("construct", code=c) != base["construct"], "CASCADE BROKEN"

    # editing a leaf must not restamp the expensive upstream
    c = CODE | {"construct.nf": "ccc2"}
    assert fp("genomics", code=c) == base["genomics"], "over-invalidation"
    assert fp("antigens", code=c) == base["antigens"], "over-invalidation"
    assert fp("construct", code=c) != base["construct"]

    # a pin only the leaf declares must not touch the expensive upstream
    p = copy.deepcopy(PINS)
    p["refs"]["utr_library"] = "utr-v5"
    assert fp("genomics", pins=p) == base["genomics"], "over-invalidation"
    assert fp("antigens", pins=p) == base["antigens"], "over-invalidation"
    assert fp("construct", pins=p) != base["construct"]

    # declaration order is not meaning
    g2 = GRAPH | {
        "antigens": Asset(
            ("antigens.nf",),
            deps=("genomics",),
            pins=tuple(reversed(GRAPH["antigens"].pins)),
        )
    }
    assert fp("antigens", graph=g2) == base["antigens"]

    try:
        fp("genomics", pins={"refs": {}, "containers": {}, "thresholds": {}})
    except ValueError as e:
        assert "containers.sarek" in str(e)  # sorted() hits this key first
    else:
        raise AssertionError("missing pin must raise")

    try:
        fp("genomics", code={})
    except ValueError as e:
        assert "genomics.nf" in str(e)
    else:
        raise AssertionError("missing code version must raise")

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
