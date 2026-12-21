"""The only place with side effects: subprocess, clock, database.

Everything it decides is computed by cases.bio, which knows nothing about
Django. Swapping this for Dagster or Temporal later touches this file only.
"""

import subprocess
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction
from django.utils import timezone

from cases.bio import fingerprint
from cases.models import Case, Materialization
from cases.pins import load_pins

PIPELINES = Path(__file__).resolve().parents[3] / "pipelines"

# asset -> nextflow entrypoint. One line per asset is the whole "DAG" while
# every asset is one-to-one per patient.
ASSETS = {
    "genomics": "genomics.nf",
    "antigens": "antigens.nf",
    "construct": "construct.nf",
}


class Command(BaseCommand):
    help = "Materialise one asset for one case. Idempotent: a matching fingerprint is a no-op."

    def add_arguments(self, parser):
        parser.add_argument("subject_id")
        parser.add_argument("asset", choices=sorted(ASSETS))
        parser.add_argument("--force", action="store_true", help="recompute even if fresh")

    def handle(self, *, subject_id, asset, force, **_):
        try:
            case = Case.objects.get(subject_id=subject_id)
        except Case.DoesNotExist:
            raise CommandError(f"no case {subject_id!r}")

        pins = load_pins()
        fp = fingerprint(
            inputs={"subject_id": case.subject_id, "thresholds": pins["thresholds"]},
            refs=pins["refs"],
            containers=pins["containers"],
            code_version=f"{case.image.git_sha}:{asset}",
        )

        fresh = case.materializations.filter(
            asset=asset, fingerprint=fp, status=Materialization.Status.OK
        ).first()
        if fresh and not force:
            self.stdout.write(f"{subject_id}/{asset}@{fp} already fresh → {fresh.outdir}")
            return

        try:
            with transaction.atomic():
                mat = Materialization.objects.create(case=case, asset=asset, fingerprint=fp)
        except IntegrityError:
            raise CommandError(f"{subject_id}/{asset} is already running")

        outdir = f"s3://lake/{case.subject_id}/{asset}/{fp}"
        cmd = [
            "nextflow", "run", str(PIPELINES / ASSETS[asset]),
            "-resume",
            "--subject", case.subject_id,
            "--outdir", outdir,
            "--container", pins["containers"]["sarek"],
            "-process.cpus", str(pins["execution"]["cpus"]),
        ]
        self.stdout.write(" ".join(cmd))

        result = subprocess.run(cmd, capture_output=True, text=True)
        mat.finished_at = timezone.now()
        if result.returncode == 0:
            mat.status = Materialization.Status.OK
            mat.outdir = outdir
            mat.metadata = {"pins_sha": case.pins_sha, "image": case.image.digest}
        else:
            mat.status = Materialization.Status.FAILED
            mat.error = result.stderr[-4000:]
        mat.save()

        if mat.status == Materialization.Status.FAILED:
            raise CommandError(f"{subject_id}/{asset} failed, see Materialization {mat.pk}")
        self.stdout.write(self.style.SUCCESS(f"{mat} → {outdir}"))
