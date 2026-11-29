import uuid
from pathlib import Path

from django.conf import settings
from django.db import models
from django.utils import timezone


class Status(models.TextChoices):
    SUBMITTED = "submitted", "Submitted"
    VERIFIED = "verified", "Verified"
    REGISTERED = "registered", "Registered"
    ROUTED = "routed", "Routed"
    RECEIVED = "received", "Received"
    PROCESSING = "processing", "Processing"
    UNDER_REVIEW = "under_review", "Under review"
    REVISION_REQUESTED = "revision_requested", "Revision requested"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"
    COMPLETED = "completed", "Completed"
    ARCHIVED = "archived", "Archived"


class Category(models.TextChoices):
    ACADEMIC = "academic", "Academic"
    STUDENT_RECORD = "student_record", "Student record"
    FINANCIAL = "financial", "Financial"
    HR = "hr", "Human resources"
    PROCUREMENT = "procurement", "Procurement"
    LEGAL = "legal", "Legal"
    RESEARCH = "research", "Research and extension"
    COMMUNICATION = "communication", "Communication / letter"
    OTHER = "other", "Other"


class Confidentiality(models.TextChoices):
    PUBLIC = "public", "Public"
    INTERNAL = "internal", "Internal"
    CONFIDENTIAL = "confidential", "Confidential"
    HIGHLY_CONFIDENTIAL = "highly_confidential", "Highly confidential"


class SubmitterType(models.TextChoices):
    STUDENT = "student", "Student"
    FACULTY = "faculty", "Faculty"
    ORGANIZATION = "organization", "Organization"
    EXTERNAL = "external", "External party"


class Channel(models.TextChoices):
    DIGITAL = "digital", "Digital"
    PHYSICAL = "physical", "Physical intake"


class TrackingCounter(models.Model):
    year = models.PositiveIntegerField(primary_key=True)
    last = models.PositiveIntegerField(default=0)


class Document(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # Generated once, only after verification and official registration.
    tracking_number = models.CharField(max_length=24, unique=True, null=True, blank=True, editable=False)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    category = models.CharField(max_length=32, choices=Category.choices, default=Category.OTHER)
    confidentiality = models.CharField(max_length=32, choices=Confidentiality.choices, default=Confidentiality.INTERNAL)
    status = models.CharField(max_length=32, choices=Status.choices, default=Status.SUBMITTED, db_index=True)
    channel = models.CharField(max_length=16, choices=Channel.choices, default=Channel.DIGITAL)

    submitter_name = models.CharField(max_length=200)
    submitter_email = models.EmailField()
    submitter_type = models.CharField(max_length=16, choices=SubmitterType.choices, default=SubmitterType.EXTERNAL)
    submitter_org = models.CharField(max_length=200, blank=True)

    verification_hash = models.CharField(max_length=128, blank=True)
    verification_expires = models.DateTimeField(null=True, blank=True)
    verification_attempts = models.PositiveSmallIntegerField(default=0)
    verified_at = models.DateTimeField(null=True, blank=True)

    current_office = models.ForeignKey("directory.Office", null=True, blank=True, on_delete=models.PROTECT, related_name="documents")
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="assigned_documents")
    due_date = models.DateField(null=True, blank=True)

    # Physical paper custody is tracked separately from digital workflow status (SRS slide 5).
    physical_location = models.CharField(max_length=200, blank=True)
    physical_required = models.BooleanField(default=False)

    registered_at = models.DateTimeField(null=True, blank=True)
    registered_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    completed_at = models.DateTimeField(null=True, blank=True)
    archived_at = models.DateTimeField(null=True, blank=True)
    retention_review_date = models.DateField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.tracking_number or self.id}: {self.title}"

    @property
    def is_overdue(self):
        return bool(self.due_date and self.due_date < timezone.localdate()
                    and self.status not in (Status.COMPLETED, Status.ARCHIVED))

    @property
    def pending_routing(self):
        return self.routings.filter(status=Routing.PENDING).order_by("-sent_at").first()


def attachment_path(instance, filename):
    # Opaque storage key: never trust or expose user-supplied filenames in paths.
    ext = Path(filename).suffix.lower()
    now = timezone.now()
    return f"documents/{now:%Y/%m}/{uuid.uuid4().hex}{ext}"


class Attachment(models.Model):
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="attachments")
    file = models.FileField(upload_to=attachment_path)
    original_name = models.CharField(max_length=255)
    size = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    version = models.PositiveIntegerField(default=1)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-version", "-uploaded_at"]
        constraints = [models.UniqueConstraint(fields=["document", "version"], name="uniq_doc_version")]


class Routing(models.Model):
    PENDING, RECEIVED = "pending", "received"
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="routings")
    from_office = models.ForeignKey("directory.Office", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    to_office = models.ForeignKey("directory.Office", on_delete=models.PROTECT, related_name="incoming_routings")
    status = models.CharField(max_length=16, default=PENDING)
    note = models.TextField(blank=True)
    sent_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    sent_at = models.DateTimeField(auto_now_add=True)
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    received_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["sent_at"]


class AuditLog(models.Model):
    """Append-only history of authentication, access, routing, approvals, exports, config."""
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    actor_label = models.CharField(max_length=150, blank=True)  # e.g. submitter email for public actions
    action = models.CharField(max_length=64, db_index=True)
    document = models.ForeignKey(Document, null=True, blank=True, on_delete=models.SET_NULL, related_name="audit")
    from_status = models.CharField(max_length=32, blank=True)
    to_status = models.CharField(max_length=32, blank=True)
    detail = models.JSONField(default=dict, blank=True)
    public_label = models.CharField(max_length=100, blank=True)  # non-empty => shown on public tracking
    public_note = models.TextField(blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["created_at", "id"]

    def save(self, *args, **kwargs):
        if self.pk:
            raise PermissionError("Audit entries are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("Audit entries are append-only.")
