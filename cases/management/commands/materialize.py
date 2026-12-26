"""The only place with side effects: subprocess, clock, database.

Every decision is computed by cases.bio, which knows nothing about Django.
Swapping this for Dagster or Temporal later touches this file only.
"""

import os
import subprocess
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction
from django.utils import timezone

from cases.assets import ASSETS, PIPELINES
from cases.bio import fingerprint, order
from cases.models import Case, Materialization
from cases.pins import code_versions, load_pins

ROOT = Path(__file__).resolve().parents[3]
PIPELINE_DIR = ROOT / "pipelines"

# Where materialised outputs land. s3:// in production; a local directory by
# default so the example runs without an account.
LAKE = os.environ.get("DATALAKE_ROOT", str(ROOT / "lake"))


class Command(BaseCommand):
    help = "Materialise an asset for a case. Idempotent: a matching fingerprint is a no-op."

    def add_arguments(self, parser):
        parser.add_argument("subject_id")
        parser.add_argument("asset", choices=[*sorted(ASSETS), "all"])
        parser.add_argument("--force", action="store_true", help="recompute even if fresh")

    def handle(self, *, subject_id, asset, force, **_):
        try:
            case = Case.objects.get(subject_id=subject_id)
        except Case.DoesNotExist:
            raise CommandError(f"no case {subject_id!r}") from None

        pins = load_pins()
        code = code_versions(p for a in ASSETS.values() for p in a.code_paths)
        targets = order(ASSETS) if asset == "all" else [asset]
        for target in targets:
            self.one(case, target, pins, code, force)

    def expected(self, case, asset, pins, code) -> str:
        # case.image.digest is recorded on the row, not hashed: it changes on
        # every commit, so hashing it would restamp every asset for an edit
        # anywhere. Code granularity comes from each asset's own code_paths.
        return fingerprint(asset, assets=ASSETS, subject_id=case.subject_id, pins=pins, code=code)

    def outdir(self, case, asset, fp) -> str:
        return f"{LAKE}/{case.subject_id}/{asset}/{fp}"

    def one(self, case, asset, pins, code, force):
        fp = self.expected(case, asset, pins, code)

        # Upstreams must be materialised at exactly the fingerprint this one
        # was hashed against — otherwise we would build on a superseded result.
        upstream = {}
        for dep in ASSETS[asset].deps:
            want = self.expected(case, dep, pins, code)
            if not case.materializations.filter(
                asset=dep, fingerprint=want, status=Materialization.Status.OK
            ).exists():
                raise CommandError(f"{case}/{dep}@{want} is not materialised — run it first")
            upstream[dep] = self.outdir(case, dep, want)

        if (
            not force
            and case.materializations.filter(
                asset=asset, fingerprint=fp, status=Materialization.Status.OK
            ).exists()
        ):
            self.stdout.write(f"{case}/{asset}@{fp} already fresh")
            return

        try:
            with transaction.atomic():
                mat = Materialization.objects.create(case=case, asset=asset, fingerprint=fp)
        except IntegrityError:
            raise CommandError(f"{case}/{asset} is already running") from None

        outdir = self.outdir(case, asset, fp)
        # Runs in whatever container is deployed. Production must
        # dispatch INTO case.image.digest (AWS Batch job definition keyed by
        # digest, or `docker run <digest>`), otherwise the image pin is only
        # recorded, not enforced. Deploy-level change, not a code one.
        cmd = [
            "nextflow",
            "run",
            str(PIPELINE_DIR / PIPELINES[asset]),
            "-resume",
            "--subject",
            case.subject_id,
            "--outdir",
            outdir,
            "--container",
            pins["containers"]["sarek"],
            "-process.cpus",
            str(pins["execution"]["cpus"]),
        ]
        if upstream:
            # Single-upstream chain. A fan-in would need named inputs, and the
            # unpack below is what tells you so instead of silently dropping one.
            (dep,) = upstream
            cmd += ["--indir", upstream[dep]]

        # Thresholds reach the pipeline from the same declaration that puts
        # them in the fingerprint, so a run cannot use a value the hash does
        # not cover.
        for key in ASSETS[asset].pins:
            group, _, name = key.partition(".")
            if group == "thresholds":
                cmd += [f"--{name}", str(pins["thresholds"][name])]
        self.stdout.write(" ".join(cmd))
        result = subprocess.run(cmd, capture_output=True, text=True)

        mat.finished_at = timezone.now()
        if result.returncode == 0:
            mat.status = Materialization.Status.OK
            mat.outdir = outdir
            mat.metadata = {
                "pins_sha": case.pins_sha,
                "image": case.image.digest,
                "code": {p: code[p] for p in ASSETS[asset].code_paths},
            }
        else:
            mat.status = Materialization.Status.FAILED
            mat.error = result.stderr[-4000:]
        mat.save()

        if mat.status == Materialization.Status.FAILED:
            raise CommandError(f"{mat} failed, see Materialization {mat.pk}")
        self.stdout.write(self.style.SUCCESS(f"{mat} → {outdir}"))
