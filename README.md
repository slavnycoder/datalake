# datalake

Per-patient pipeline for a personalised mRNA cancer vaccine: sequencing in,
antigen list and mRNA construct out, with enough provenance to answer an FDA
question two years later.

*`datalake` is a working title — there is no lake here; the subject is the
provenance model.*

## The one idea

A materialisation is identified by the **hash of everything that changes its
meaning** — and, recursively, by the fingerprints of its upstreams:

```
genomics  = H(subject, hash of its own files, declared pins)
antigens  = H(subject, hash of its own files, declared pins, fp(genomics))
construct = H(subject, hash of its own files, declared pins, fp(antigens))
```

The chain is the point. With a flat hash, bumping the ranking model restamps
`antigens` while `construct` still looks fresh — and ships a construct derived
from an antigen list that no longer exists. Nothing fails, nothing is logged,
and the provenance record says `ok`.

Each asset declares the pins it reads and the files it is made of, and both
are derived rather than hand-typed — a `code_version = "v9"` string is only as
good as the discipline to bump it, and forgetting leaves a stale result
wearing a fresh fingerprint. So tightening an affinity threshold restamps
`antigens` and `construct` but leaves the expensive alignment alone:

```
max_affinity_nm 500 -> 250
  genomics   same     12e9abc9d8427dcd
  antigens   CHANGED  7c5cd44f245262f9
  construct  CHANGED  ab5b31c5c0169de7
```

Content addressing then does four jobs people normally buy an orchestrator for:

| Question | Answer |
|---|---|
| Already computed? | row lookup by fingerprint |
| Stale? | computed fingerprint ≠ stored one |
| Upstream ready? | dep's expected fingerprint has no `ok` row → refuse |
| Duplicate launch? | partial unique index on `status='running'` |

So there is no DAG engine here. There is `graphlib`, a dict of assets, a
recursive hash, one table and a management command.

## Stack

```
Postgres        source of truth: cases, materialisations, validated images
Django          models, admin (the human gates), management commands
Nextflow        the branchy per-sample compute DAG — all of it, none of it leaks up
cases/bio.py    pure functions: ranking, construct design, fingerprinting
```

Nothing else. No Dagster, no Airflow, no Celery, no Kubernetes, no Iceberg.

## Layout

```
cases/bio.py                     pure functions. no I/O, no ORM, no clock
cases/assets.py                  the asset graph: deps + declared pins
cases/models.py                  Case, Materialization, ValidatedImage
cases/pins.py                    read refs/pins.toml
cases/admin.py                   case view + the scientist approval gate
cases/management/commands/       the only side effects
refs/pins.toml                   references, container digests, thresholds
refs/sequences.json              codon table, UTRs, forbidden motifs
pipelines/*.nf                   Nextflow
pipelines/bin/                   the step scripts the processes call
```

`bio.py` imports nothing but the standard library. Run its self-check with
`python3 cases/bio.py` — no database, no fixtures, no pytest.

## Four pins

| Pin | What it fixes |
|---|---|
| `Case.image` → `ValidatedImage.digest` | code + environment |
| `refs/pins.toml` `[containers]` | the tools, by digest never by tag |
| `refs/pins.toml` `[refs]` + `version_id` | what it runs against |
| `Case.pins_sha` | the version of the world at intake |

`Case.image` is recorded on every materialisation but deliberately **not
hashed**: the driver image changes on every commit, so folding it in would
restamp every asset for a one-character edit anywhere and defeat the
granularity above. The environment that can actually change a result is the
tool container, and that is a declared pin.

All of them hang off the **case**, not off the deployment. A patient who
started stage 1 three weeks ago finishes on the code they started with, and a
deploy on Tuesday cannot change what Wednesday's dose was derived from.

`Case.image` is `on_delete=PROTECT` against a table CI writes only after the
golden-sample run passes. Dosing on unvalidated code is blocked by a foreign
key, not by a document in Confluence.

## Deliberately absent

**Cohort dependencies.** Anything computed across all patients — a panel of
normals, batch normalisation — is pinned as a versioned reference
(`cohort_normalization = "cohortnorm-v7"`), the same way the reference genome
is. It is never a live dependency. Make it one and every new patient
invalidates the whole cohort, which is semantically correct and operationally
useless. Bioinformatics already settled this: nobody wires gnomAD in as an
upstream node.

**Execution parameters in the fingerprint.** `[execution]` in `pins.toml` is
cpus, memory, spot. It changes cost and speed, never meaning, so it stays out
of the hash. Mix the two and changing instance type recomputes 300 patients.

**A workflow engine.** The case takes six weeks and has a scientist review and
a four-week CRO wait in the middle. That is a state machine with human gates:
a status column and an admin action. Add Temporal when the *lifecycle* is the
pain; add Dagster when the lake grows derived tables worth a catalogue. Not
before — two orchestrators means two retry semantics and two places to look
for a stuck patient.

**A transactional outbox.** Output lands at
`s3://lake/<subject>/<asset>/<fingerprint>`, so redelivering a launch rewrites
the same bytes — at-least-once is already harmless, which is all an outbox
buys. The first effect that is neither idempotent nor content-addressed earns
one: send the CRO order twice and that is two batches of vaccine. One table,
keyed by the fingerprint.

## Run it

```bash
docker compose up -d            # postgres:19 + django, migrations run on boot
docker compose exec web ./manage.py createsuperuser
open http://localhost:8000      # admin

uv run ./manage.py materialize P047 all        # upstream-first
uv run ./manage.py materialize P047 genomics   # no-op: fingerprint unchanged
```

The `web` image has no Nextflow on purpose — a Django container should not be
running compute. Production dispatches into the pinned tool image; locally,
run `materialize` where `nextflow` is on your PATH.

Without Docker: `uv sync` once, then `uv run ./manage.py migrate` and
`uv run ./manage.py runserver`, pointing `PGHOST`/`PGUSER`/`PGPASSWORD` at
your own Postgres.

The same gate CI runs: `uv run python cases/bio.py && uv run ./manage.py check
&& uv run ruff check . && uv run ruff format --check .` — `uv.lock` is
committed and CI syncs `--frozen`, so a dependency cannot drift in unnoticed.

> Postgres 18+ moved the recommended mount to `/var/lib/postgresql` (data goes
> into a version-named subdirectory so `pg_upgrade --link` works). Mounting the
> old `/var/lib/postgresql/data` makes the container exit on first boot.

## The example runs

`antigens` and `construct` compute for real through `cases/bio.py`. Two things
are stand-ins, both marked in the source: `genomics` copies a fixture instead
of running `nf-core/sarek` against GRCh38, and MHC affinity is a deterministic
hash instead of `mhcflurry-predict`. Filtering, ranking, codon optimisation,
assembly, motif and junction screening are the real code.

```bash
nextflow run pipelines/genomics.nf  --subject P047 --outdir lake/P047/genomics/demo
nextflow run pipelines/antigens.nf  --subject P047 \
    --indir lake/P047/genomics/demo --outdir lake/P047/antigens/demo \
    --max_affinity_nm 500.0 --min_expression_tpm 1.0 --min_vaf 0.05 --top_n 20
nextflow run pipelines/construct.nf --subject P047 \
    --indir lake/P047/antigens/demo --outdir lake/P047/construct/demo
```

Four of eight example variants survive — two fail affinity, one expression,
one VAF — and the construct comes out at 414 nt with a clean motif screen.
`./manage.py materialize` runs the same thing, except it reads the thresholds
from `pins.toml` and puts the fingerprint in the output path.

No Nextflow on the host? Prefix each command with:

```bash
docker run --rm -u $(id -u):$(id -g) -v "$PWD:$PWD" -w "$PWD" \
    -e NXF_HOME=/tmp/.nxf nextflow/nextflow:25.04.6
```

## Why any of this

Treatment goes to patients through the FDA's expanded access pathway, one
single-patient IND at a time. The CMC section has to say what the molecule is
and how it was derived — per patient, for a molecule that is different every
time. The fingerprint, the pinned digests and the append-only
`ValidatedImage` table *are* that evidence. 21 CFR Part 11 wants records that
are attributable, time-stamped and not overwritable; that is why
`ValidatedImage` has no change permission and `Materialization` is only ever
inserted.

Reproducibility here is not engineering hygiene. It is the deliverable.

### One caveat worth knowing

Same inputs does not always mean same bytes: GATK and some aligners are
non-deterministic across thread counts and shard boundaries. Where bit-level
reproducibility is required, pin thread count and intervals as *semantic*
parameters and verify output hashes against GIAB HG002 in CI. Otherwise
"reproduced" quietly comes to mean "statistically similar", and that is a
conversation you do not want to have with a regulator.
