#!/usr/bin/env python3
"""mRNA construct design. Assembly and screening are cases.bio; this is I/O."""

import argparse
import csv
import json
import sys
import textwrap
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from cases.bio import build_mrna, junction_kmers, screen_motifs  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--candidates", required=True, help="TSV from the antigens asset")
    p.add_argument("--refs", required=True, help="JSON named by refs.codon_table / utr_library")
    p.add_argument("--subject", required=True)
    p.add_argument("--fasta", required=True)
    p.add_argument("--screen", required=True)
    a = p.parse_args()

    refs = json.loads(Path(a.refs).read_text())
    with open(a.candidates, newline="") as f:
        peptides = [r["peptide"] for r in csv.DictReader(f, delimiter="\t")]

    # A construct with nothing in it is a failed run, not an empty success.
    if not peptides:
        raise SystemExit("no candidates survived ranking — nothing to build")

    mrna = build_mrna(
        peptides,
        utr5=refs["utr5"],
        utr3=refs["utr3"],
        codon_table=refs["codon_table"],
    )

    Path(a.fasta).write_text(f">{a.subject}\n" + "\n".join(textwrap.wrap(mrna, 60)) + "\n")
    Path(a.screen).write_text(
        json.dumps(
            {
                "peptides": peptides,
                "length_nt": len(mrna),
                # Both are release gates, not decoration: a hit in either one
                # means this construct does not go to synthesis.
                "forbidden_motifs": screen_motifs(mrna, refs["forbidden_motifs"]),
                "junction_kmers": junction_kmers(peptides),
            },
            indent=2,
        )
        + "\n"
    )

    print(f"{len(peptides)} peptides, {len(mrna)} nt", file=sys.stderr)


if __name__ == "__main__":
    main()
