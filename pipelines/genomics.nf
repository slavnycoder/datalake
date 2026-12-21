#!/usr/bin/env nextflow

// Thin wrapper. Production swaps the body for `include { SAREK } from
// 'nf-core/sarek'` pinned by revision — the point of this file is that the
// branchy per-sample DAG lives here and never leaks up into Django.

nextflow.enable.dsl = 2

params.subject   = null
params.outdir    = null
params.container = null

process ALIGN_AND_CALL {
    container params.container
    tag "${subject}"
    publishDir params.outdir, mode: 'copy'

    input:
    val subject

    output:
    path "${subject}.somatic.vcf.gz", emit: vcf
    path "versions.yml",              emit: versions

    script:
    """
    # nf-core/sarek goes here: bwa-mem2 | markdup | BQSR | mutect2 | annotate
    echo "##fileformat=VCFv4.2" | gzip > ${subject}.somatic.vcf.gz
    cat <<-YML > versions.yml
    "${task.process}":
        container: "${params.container}"
    YML
    """
}

workflow {
    if (!params.subject || !params.outdir) {
        error "need --subject and --outdir"
    }
    ALIGN_AND_CALL(params.subject)
}
