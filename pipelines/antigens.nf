#!/usr/bin/env nextflow

// Antigen selection. The filter and ordering rules live in cases/bio.py as
// pure functions, which is why cases/bio.py is one of this asset's code_paths
// — bin/rank_antigens.py only parses and writes.
//
// The thresholds have no defaults on purpose. They are semantic: they decide
// which antigens reach a patient, so they come from pins.toml through the
// orchestrator and are never also hard-coded here. A second source of truth
// is how a result ends up with a fingerprint that no longer describes it.

nextflow.enable.dsl = 2

params.subject   = null
params.indir     = null  // outdir of the genomics asset
params.outdir    = null
params.container = null

params.max_affinity_nm    = null
params.min_expression_tpm = null
params.min_vaf            = null
params.top_n              = null

process PREDICT_AND_RANK {
    tag "${subject}"
    publishDir params.outdir, mode: 'copy'

    input:
    val subject
    path variants

    output:
    path "${subject}.candidates.tsv"

    script:
    """
    rank_antigens.py \\
        --variants ${variants} \\
        --out ${subject}.candidates.tsv \\
        --max-affinity-nm ${params.max_affinity_nm} \\
        --min-expression-tpm ${params.min_expression_tpm} \\
        --min-vaf ${params.min_vaf} \\
        --top-n ${params.top_n}
    """
}

workflow {
    if (!params.subject || !params.indir || !params.outdir) {
        error "need --subject, --indir and --outdir"
    }
    if ([params.max_affinity_nm, params.min_expression_tpm, params.min_vaf, params.top_n].any { it == null }) {
        error "need every threshold: --max_affinity_nm --min_expression_tpm --min_vaf --top_n"
    }
    PREDICT_AND_RANK(params.subject, file("${params.indir}/${params.subject}.variants.tsv"))
}
