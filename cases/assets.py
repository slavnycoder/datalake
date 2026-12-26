"""The asset graph. Declaration only — no logic, no I/O.

This is the whole "DAG engine": a dict plus graphlib. Each asset lists the
pins it actually reads, so a change to the UTR library does not invalidate
alignment, and lists its upstreams, so a change to ranking does invalidate
the construct built from it.

Keep it one-to-one per patient. The day an asset needs "all patients" —
cohort normalisation, a panel of normals — pin that artifact as a version in
pins.toml instead (`cohort_normalization = "cohortnorm-v7"`) rather than
wiring it in as a dependency. Live cohort edges mean every new patient
invalidates every other one: semantically correct, operationally useless.
"""

from cases.bio import Asset

ASSETS: dict[str, Asset] = {
    "genomics": Asset(
        # The fixture is code: it decides the output exactly as the script does.
        code_paths=("pipelines/genomics.nf", "pipelines/example_variants.tsv"),
        pins=(
            "refs.genome",
            "refs.genome_version_id",
            "refs.annotation",
            "refs.population_af",
            "refs.pon",
            "refs.pon_version_id",
            "containers.sarek",
            "containers.rnaseq",
            "containers.optitype",
        ),
    ),
    "antigens": Asset(
        code_paths=(
            "pipelines/antigens.nf",
            "pipelines/bin/rank_antigens.py",
            "cases/bio.py",
        ),
        deps=("genomics",),
        pins=(
            "refs.hla_db",
            "refs.mhc_model",
            "refs.cohort_normalization",
            "thresholds.max_affinity_nm",
            "thresholds.min_expression_tpm",
            "thresholds.min_vaf",
            "thresholds.top_n",
        ),
    ),
    "construct": Asset(
        code_paths=(
            "pipelines/construct.nf",
            "pipelines/bin/design_construct.py",
            "refs/sequences.json",
            "cases/bio.py",
        ),
        deps=("antigens",),
        pins=("refs.codon_table", "refs.utr_library"),
    ),
}

# nextflow entrypoint per asset
PIPELINES = {
    "genomics": "genomics.nf",
    "antigens": "antigens.nf",
    "construct": "construct.nf",
}
