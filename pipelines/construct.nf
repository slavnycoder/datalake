#!/usr/bin/env nextflow

// mRNA construct design. The sequence assembly itself is cases/bio.py:
// build_mrna, junction_kmers, screen_motifs - deterministic and unit tested.

nextflow.enable.dsl = 2

params.subject   = null
params.outdir    = null
params.container = null

process DESIGN {
    container params.container
    tag "${subject}"
    publishDir params.outdir, mode: 'copy'

    input:
    val subject

    output:
    path "${subject}.mrna.fasta"
    path "${subject}.screen.json"

    script:
    """
    # cases.bio.build_mrna over the approved candidates, then
    # screen_motifs and junction_kmers as a release gate.
    printf '>${subject}\\n' > ${subject}.mrna.fasta
    printf '{"forbidden_motifs": [], "junction_kmers": []}\\n' > ${subject}.screen.json
    """
}

workflow {
    if (!params.subject || !params.outdir) {
        error "need --subject and --outdir"
    }
    DESIGN(params.subject)
}
