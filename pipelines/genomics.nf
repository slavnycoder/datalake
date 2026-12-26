#!/usr/bin/env nextflow

// Thin wrapper. Production swaps the body for `include { SAREK } from
// 'nf-core/sarek'` pinned by revision — the point of this file is that the
// branchy per-sample DAG lives here and never leaks up into Django.
//
// The body copies a fixture instead of running
// bwa-mem2 | markdup | BQSR | mutect2 | VEP, which needs GRCh38 and ~100 GB
// of reference data. This is the one step in the chain that is not real. Its
// columns are what the real pipeline hands downstream, so everything after
// this point computes for real. The fixture is a declared code_path, because
// it decides the output exactly as the code does.

nextflow.enable.dsl = 2

params.subject   = null
params.outdir    = null
params.container = null  // unused locally; production binds it as a `container` directive

process ALIGN_AND_CALL {
    tag "${subject}"
    publishDir params.outdir, mode: 'copy'

    input:
    val subject
    path fixture

    output:
    path "${subject}.variants.tsv"

    script:
    """
    cp ${fixture} ${subject}.variants.tsv
    """
}

workflow {
    if (!params.subject || !params.outdir) {
        error "need --subject and --outdir"
    }
    ALIGN_AND_CALL(params.subject, file("${projectDir}/example_variants.tsv"))
}
