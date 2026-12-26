#!/usr/bin/env nextflow

// mRNA construct design. The sequence assembly itself is cases/bio.py:
// build_mrna, junction_kmers, screen_motifs — deterministic and unit tested.
// bin/design_construct.py is the I/O around them.

nextflow.enable.dsl = 2

params.subject   = null
params.indir     = null  // outdir of the antigens asset
params.outdir    = null
params.container = null
params.refs      = "${projectDir}/../refs/sequences.json"

process DESIGN {
    tag "${subject}"
    publishDir params.outdir, mode: 'copy'

    input:
    val subject
    path candidates
    path refs

    output:
    path "${subject}.mrna.fasta"
    path "${subject}.screen.json"

    script:
    """
    design_construct.py \\
        --candidates ${candidates} \\
        --refs ${refs} \\
        --subject ${subject} \\
        --fasta ${subject}.mrna.fasta \\
        --screen ${subject}.screen.json
    """
}

workflow {
    if (!params.subject || !params.indir || !params.outdir) {
        error "need --subject, --indir and --outdir"
    }
    DESIGN(
        params.subject,
        file("${params.indir}/${params.subject}.candidates.tsv"),
        file(params.refs),
    )
}
