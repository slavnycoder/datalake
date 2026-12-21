from django.conf import settings
from django.db import models
from django.db.models import Q


class ValidatedImage(models.Model):
    """A container digest that passed the golden-sample run in CI.

    Case.image is a PROTECT foreign key to this table, so dosing a patient on
    unvalidated code is impossible by construction rather than by SOP.
    """

    digest = models.CharField("sha256:…", max_length=71, unique=True)
    git_sha = models.CharField(max_length=40)
    golden_report = models.JSONField(help_text="GIAB HG002 regression output")
    validated_at = models.DateTimeField()
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)

    def __str__(self):
        return f"{self.git_sha[:8]} · {self.digest[:19]}…"


class Case(models.Model):
    """One patient, pinned to one version of the world at intake.

    subject_id is pseudonymous. The re-identification map lives in another
    database with its own access control — never here, because this id leaks
    into run tags, logs, object paths and metrics.
    """

    class Status(models.TextChoices):
        INTAKE = "intake", "Intake"
        SEQUENCED = "sequenced", "Sequenced"
        ANTIGENS_READY = "antigens_ready", "Antigens ready — awaiting review"
        APPROVED = "approved", "Scientist approved"
        CONSTRUCT_READY = "construct_ready", "Construct ready"
        ORDERED = "ordered", "Ordered from CRO"
        DOSED = "dosed", "Dosed"

    subject_id = models.CharField(max_length=32, unique=True)
    image = models.ForeignKey(ValidatedImage, on_delete=models.PROTECT)
    pins_sha = models.CharField("sha256 of refs/pins.toml at intake", max_length=64)
    status = models.CharField(max_length=32, choices=Status.choices, default=Status.INTAKE)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.subject_id


class Materialization(models.Model):
    """One (case, asset, fingerprint) computation and its outcome.

    The fingerprint is content-addressed, so "is this stale?" is a string
    comparison and "has this already run?" is a lookup. No DAG engine needed
    while the asset graph stays one-to-one per patient.
    """

    class Status(models.TextChoices):
        RUNNING = "running", "Running"
        OK = "ok", "OK"
        FAILED = "failed", "Failed"

    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="materializations")
    asset = models.CharField(max_length=64)
    fingerprint = models.CharField(max_length=16, db_index=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.RUNNING)
    outdir = models.TextField(blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    error = models.TextField(blank=True)
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["case", "asset", "fingerprint"], name="uniq_materialization"
            ),
            # Two triggers firing at once must not launch the same work twice.
            models.UniqueConstraint(
                fields=["case", "asset"],
                condition=Q(status="running"),
                name="one_running_per_asset",
            ),
        ]

    def __str__(self):
        return f"{self.case.subject_id}/{self.asset}@{self.fingerprint}"
