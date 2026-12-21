# datalake

Per-patient pipeline for a personalised mRNA cancer vaccine: sequencing in,
antigen list and mRNA construct out, with enough provenance to answer an FDA
question two years later.

## The one idea

A materialisation is identified by the **hash of everything that changes its
meaning** — patient inputs, pinned references, container digests, code
version:

```python
fingerprint(inputs=…, refs=…, containers=…, code_version=…)  # -> "a1b2c3d4e5f60718"
```

Content addressing does three jobs that people normally buy an orchestrator for:

| Question | Answer |
|---|---|
| Already computed? | row lookup by fingerprint |
| Stale? | computed fingerprint ≠ stored one |
| Duplicate launch? | partial unique index on `status='running'` |

So there is no DAG engine here. There is a hash function, one table, and a
management command.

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
cases/models.py                  Case, Materialization, ValidatedImage
cases/pins.py                    read refs/pins.toml
cases/admin.py                   case view + the scientist approval gate
cases/management/commands/       the only side effects
refs/pins.toml                   references, container digests, thresholds
pipelines/*.nf                   Nextflow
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

## Run it

```bash
docker compose up -d            # postgres:19 + django, migrations run on boot
docker compose exec web ./manage.py createsuperuser
open http://localhost:8000      # admin

docker compose exec web ./manage.py materialize P047 genomics
docker compose exec web ./manage.py materialize P047 genomics   # no-op: fingerprint unchanged
```

Without Docker: `uv sync && ./manage.py migrate && ./manage.py runserver`,
pointing `PGHOST`/`PGUSER`/`PGPASSWORD` at your own Postgres.

> Postgres 18+ moved the recommended mount to `/var/lib/postgresql` (data goes
> into a version-named subdirectory so `pg_upgrade --link` works). Mounting the
> old `/var/lib/postgresql/data` makes the container exit on first boot.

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
