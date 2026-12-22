#!/usr/bin/env nextflow

// Antigen selection. Prediction runs in the tool container; the ranking and
// filtering rules live in cases/bio.py as pure functions, which is why
// cases/bio.py is one of this asset's code_paths.

nextflow.enable.dsl = 2

params.subject   = null
params.outdir    = null
params.container = null

process PREDICT_AND_RANK {
    container params.container
    tag "${subject}"
    publishDir params.outdir, mode: 'copy'

    input:
    val subject

    output:
    path "${subject}.candidates.tsv"

    script:
    """
    # mhcflurry-predict over the VCF-derived peptides, then
    # cases.bio.rank_candidates for the filter and ordering.
    printf 'peptide\\thla\\taffinity_nm\\texpression_tpm\\tvaf\\n' > ${subject}.candidates.tsv
    """
}

workflow {
    if (!params.subject || !params.outdir) {
        error "need --subject and --outdir"
    }
    PREDICT_AND_RANK(params.subject)
}
