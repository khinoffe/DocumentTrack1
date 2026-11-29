"""Central lifecycle service. EVERY status change goes through `_transition`; views never
set `status` directly (SRS slide 9). Authorization is enforced here, server-side."""
import hashlib
import hmac
import secrets
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import ADMIN_ROLES, Role

from .models import (Attachment, AuditLog, Category, Confidentiality, Document, Routing, Status,
                     TrackingCounter)

S = Status


class WorkflowError(Exception):
    pass


TRANSITIONS = {
    S.SUBMITTED: {S.VERIFIED},
    S.VERIFIED: {S.REGISTERED},
    S.REGISTERED: {S.ROUTED},
    S.ROUTED: {S.RECEIVED},
    S.RECEIVED: {S.PROCESSING, S.ROUTED},
    S.PROCESSING: {S.UNDER_REVIEW, S.ROUTED, S.COMPLETED},
    S.UNDER_REVIEW: {S.APPROVED, S.REJECTED, S.REVISION_REQUESTED},
    S.REVISION_REQUESTED: {S.PROCESSING},
    S.APPROVED: {S.COMPLETED},
    S.REJECTED: {S.COMPLETED},
    S.COMPLETED: {S.ARCHIVED},
    S.ARCHIVED: set(),
}

PUBLIC_LABELS = {
    S.SUBMITTED: "Submitted - awaiting identity verification",
    S.VERIFIED: "Identity verified - awaiting registration",
    S.REGISTERED: "Officially registered",
    S.ROUTED: "In transit between offices",
    S.RECEIVED: "Received by office",
    S.PROCESSING: "Being processed",
    S.UNDER_REVIEW: "Under review",
    S.REVISION_REQUESTED: "Revision requested",
    S.APPROVED: "Approved",
    S.REJECTED: "Not approved",
    S.COMPLETED: "Completed",
    S.ARCHIVED: "Archived",
}

# action -> statuses it may start from
ACTION_FROM = {
    "register": {S.VERIFIED},
    "route": {S.REGISTERED, S.RECEIVED, S.PROCESSING},
    "receive": {S.ROUTED},
    "process": {S.RECEIVED},
    "submit_review": {S.PROCESSING},
    "decide": {S.UNDER_REVIEW},
    "complete": {S.PROCESSING, S.APPROVED, S.REJECTED},
    "archive": {S.COMPLETED},
}

R = Role
ACTION_ROLES = {
    "register": {R.RECEIVING_OFFICER} | ADMIN_ROLES,
    "route": {R.RECEIVING_OFFICER, R.REGISTRAR, R.OFFICE_PERSONNEL} | ADMIN_ROLES,
    "receive": {R.RECEIVING_OFFICER, R.REGISTRAR, R.OFFICE_PERSONNEL, R.APPROVING_OFFICER} | ADMIN_ROLES,
    "process": {R.OFFICE_PERSONNEL, R.REGISTRAR},
    "submit_review": {R.OFFICE_PERSONNEL, R.REGISTRAR},
    "decide": {R.APPROVING_OFFICER},
    "complete": {R.OFFICE_PERSONNEL, R.REGISTRAR, R.APPROVING_OFFICER} | ADMIN_ROLES,
    "archive": {R.RECEIVING_OFFICER} | ADMIN_ROLES,
    "custody": {R.RECEIVING_OFFICER} | ADMIN_ROLES,
    "intake": {R.RECEIVING_OFFICER} | ADMIN_ROLES,
}
# Roles that act on a document independent of which office currently holds it.
OFFICE_EXEMPT = ADMIN_ROLES | {R.RECEIVING_OFFICER}


# ---------------------------------------------------------------- visibility / permission
def visible_documents(user):
    """Row-level scope: role + office + assignment + confidentiality class."""
    qs = Document.objects.all()
    hide_highly = Q(confidentiality=Confidentiality.HIGHLY_CONFIDENTIAL) & ~Q(assigned_to=user)
    if user.role in ADMIN_ROLES:
        return qs
    if user.role == R.RECEIVING_OFFICER:
        return qs.exclude(hide_highly)
    scope = Q(assigned_to=user)
    if user.office_id:
        scope |= Q(current_office_id=user.office_id) | Q(routings__to_office_id=user.office_id)
    if user.role == R.REGISTRAR:
        scope |= Q(category__in=[Category.ACADEMIC, Category.STUDENT_RECORD])
    return qs.filter(scope).exclude(hide_highly).distinct()


def can_act(user, doc, action):
    if not (user and user.is_authenticated and user.is_active):
        return False
    if user.role not in ACTION_ROLES.get(action, set()):
        return False
    if action in ("intake",):
        return True
    if not visible_documents(user).filter(pk=doc.pk).exists():
        return False
    if action in ("register", "archive", "custody"):
        return True
    if action == "receive":
        pending = doc.pending_routing
        return bool(pending and (user.role in ADMIN_ROLES or user.office_id == pending.to_office_id))
    if action == "route" and doc.status == S.REGISTERED:
        return True
    # remaining actions act on the office currently holding the document
    if user.role in ADMIN_ROLES and action == "complete":
        return True
    return bool(user.office_id and user.office_id == doc.current_office_id)


def available_actions(user, doc):
    acts = [a for a, frm in ACTION_FROM.items() if doc.status in frm and can_act(user, doc, a)]
    if can_act(user, doc, "custody"):
        acts.append("custody")
    return acts


def _require(user, doc, action):
    if doc.status not in ACTION_FROM.get(action, set()):
        raise WorkflowError(f"Cannot {action.replace('_', ' ')} a document that is {doc.get_status_display().lower()}.")
    if not can_act(user, doc, action):
        raise PermissionDenied("You are not authorized to perform this action on this document.")


# ---------------------------------------------------------------- core
def log(action, *, actor=None, actor_label="", document=None, ip=None, **fields):
    return AuditLog.objects.create(actor=actor, actor_label=actor_label, action=action, document=document, ip=ip, **fields)


def _notify(doc, subject, body):
    transaction.on_commit(lambda: send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [doc.submitter_email], fail_silently=True))


def _transition(doc, to, *, actor=None, actor_label="", note="", public_note="", ip=None, public=True):
    if to not in TRANSITIONS[doc.status]:
        raise WorkflowError(f"Invalid transition {doc.status} -> {to}.")
    frm, doc.status = doc.status, to
    doc.save(update_fields=["status", "updated_at"])
    log(f"status:{to}", actor=actor, actor_label=actor_label, document=doc, ip=ip, from_status=frm, to_status=to,
        detail={"note": note} if note else {},
        public_label=PUBLIC_LABELS[to] if public else "", public_note=public_note)


def _locked(doc):
    return Document.objects.select_for_update().get(pk=doc.pk)


# ---------------------------------------------------------------- uploads
def validate_upload(f):
    ext = Path(f.name).suffix.lower()
    if ext not in settings.ALLOWED_UPLOAD_EXTENSIONS:
        raise WorkflowError(f"File type '{ext or 'unknown'}' is not allowed.")
    if f.size > settings.MAX_UPLOAD_BYTES:
        raise WorkflowError(f"File exceeds the {settings.MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit.")
    if f.size == 0:
        raise WorkflowError("File is empty.")
    # Hook: malware scanning where feasible (e.g. ClamAV) belongs here.


def add_attachment(doc, f, *, user=None):
    validate_upload(f)
    h = hashlib.sha256()
    for chunk in f.chunks():
        h.update(chunk)
    f.seek(0)
    last = doc.attachments.order_by("-version").first()
    return Attachment.objects.create(
        document=doc, file=f, original_name=Path(f.name).name[:255], size=f.size, sha256=h.hexdigest(),
        version=(last.version + 1) if last else 1, uploaded_by=user)


# ---------------------------------------------------------------- public flow
def _hash_code(code):
    return hmac.new(settings.SECRET_KEY.encode(), code.encode(), "sha256").hexdigest()


def issue_verification_code(doc):
    code = f"{secrets.randbelow(10**6):06d}"
    doc.verification_hash = _hash_code(code)
    doc.verification_expires = timezone.now() + timedelta(minutes=settings.VERIFICATION_CODE_TTL_MINUTES)
    doc.verification_attempts = 0
    doc.save(update_fields=["verification_hash", "verification_expires", "verification_attempts"])
    _notify(doc, "DocumentTrack verification code",
            f"Your verification code is {code}. It expires in {settings.VERIFICATION_CODE_TTL_MINUTES} minutes.\n"
            f"Document: {doc.title}")


@transaction.atomic
def public_submit(*, data, file, ip=None):
    doc = Document.objects.create(**data)
    add_attachment(doc, file)
    log("public:submitted", actor_label=doc.submitter_email, document=doc, ip=ip, to_status=S.SUBMITTED,
        public_label=PUBLIC_LABELS[S.SUBMITTED])
    issue_verification_code(doc)
    return doc


def verify_submission(doc, code, ip=None):
    # The attempt counter must commit even when the code is wrong, so the check and the
    # success path are separate transactions.
    with transaction.atomic():
        doc = _locked(doc)
        if doc.status != S.SUBMITTED:
            raise WorkflowError("This submission is already verified.")
        if doc.verification_attempts >= settings.VERIFICATION_MAX_ATTEMPTS or (
                doc.verification_expires and doc.verification_expires < timezone.now()):
            raise WorkflowError("Verification code expired or too many attempts. Request a new code.")
        doc.verification_attempts += 1
        doc.save(update_fields=["verification_attempts"])
        ok = hmac.compare_digest(doc.verification_hash, _hash_code(str(code).strip()))
    if not ok:
        raise WorkflowError("Incorrect verification code.")
    with transaction.atomic():
        doc = _locked(doc)
        doc.verified_at = timezone.now()
        doc.verification_hash = ""
        doc.save(update_fields=["verified_at", "verification_hash"])
        _transition(doc, S.VERIFIED, actor_label=doc.submitter_email, ip=ip)
        _notify(doc, "Submission verified", f"Your submission '{doc.title}' is verified and awaiting official registration. "
                "You will receive a tracking number once it is registered.")
    return doc


def public_revision(doc, file, message="", ip=None):
    with transaction.atomic():
        doc = _locked(doc)
        if doc.status != S.REVISION_REQUESTED:
            raise WorkflowError("No revision has been requested for this document.")
        att = add_attachment(doc, file)
        _transition(doc, S.PROCESSING, actor_label=doc.submitter_email, ip=ip, note=message[:500])
        log("public:revision_uploaded", actor_label=doc.submitter_email, document=doc, ip=ip, detail={"version": att.version})
    return doc


def public_view(doc):
    """The ONLY shape exposed to public trackers: permitted details, nothing internal."""
    show_office = doc.confidentiality in (Confidentiality.PUBLIC, Confidentiality.INTERNAL)
    timeline = [{"at": a.created_at, "label": a.public_label, "note": a.public_note}
                for a in doc.audit.exclude(public_label="")]
    return {
        "tracking_number": doc.tracking_number, "title": doc.title, "status": doc.status,
        "status_label": PUBLIC_LABELS[doc.status], "submitted_at": doc.created_at, "updated_at": doc.updated_at,
        "current_office": doc.current_office.name if (show_office and doc.current_office_id) else None,
        "revision_requested": doc.status == S.REVISION_REQUESTED, "timeline": timeline,
    }


# ---------------------------------------------------------------- staff actions
def next_tracking_number():
    year = timezone.localdate().year
    counter, _ = TrackingCounter.objects.select_for_update().get_or_create(year=year)
    counter.last += 1
    counter.save(update_fields=["last"])
    return f"DT-{year}-{counter.last:06d}"


@transaction.atomic
def register(doc, user, *, category=None, confidentiality=None, due_date=None, physical_required=None, ip=None):
    doc = _locked(doc)
    _require(user, doc, "register")
    if doc.tracking_number:
        raise WorkflowError("Tracking number already issued.")
    if category:
        doc.category = category
    if confidentiality:
        doc.confidentiality = confidentiality
    if due_date:
        doc.due_date = due_date
    if physical_required is not None:
        doc.physical_required = physical_required
    doc.tracking_number = next_tracking_number()
    doc.registered_at, doc.registered_by = timezone.now(), user
    doc.save()
    _transition(doc, S.REGISTERED, actor=user, ip=ip, note=f"Tracking number {doc.tracking_number}")
    _notify(doc, f"Registered: {doc.tracking_number}",
            f"Your document '{doc.title}' is officially registered.\nTracking number: {doc.tracking_number}\n"
            "Use this number with your email address on the tracking page.")
    return doc


@transaction.atomic
def route(doc, user, to_office, note="", ip=None):
    doc = _locked(doc)
    _require(user, doc, "route")
    if not to_office.is_active:
        raise WorkflowError("Destination office is not active.")
    if doc.current_office_id == to_office.id:
        raise WorkflowError("Document is already with that office.")
    Routing.objects.create(document=doc, from_office=doc.current_office, to_office=to_office, note=note, sent_by=user)
    _transition(doc, S.ROUTED, actor=user, ip=ip, note=f"To {to_office.name}. {note}".strip())
    return doc


@transaction.atomic
def receive(doc, user, ip=None):
    """Explicit destination receipt confirmation is mandatory (SRS slide 15)."""
    doc = _locked(doc)
    _require(user, doc, "receive")
    pending = doc.pending_routing
    pending.status, pending.received_by, pending.received_at = Routing.RECEIVED, user, timezone.now()
    pending.save()
    doc.current_office, doc.assigned_to = pending.to_office, None
    doc.save(update_fields=["current_office", "assigned_to", "updated_at"])
    _transition(doc, S.RECEIVED, actor=user, ip=ip)
    return doc


@transaction.atomic
def start_processing(doc, user, ip=None):
    doc = _locked(doc)
    _require(user, doc, "process")
    doc.assigned_to = user
    doc.save(update_fields=["assigned_to", "updated_at"])
    _transition(doc, S.PROCESSING, actor=user, ip=ip)
    return doc


@transaction.atomic
def submit_for_review(doc, user, ip=None):
    doc = _locked(doc)
    _require(user, doc, "submit_review")
    _transition(doc, S.UNDER_REVIEW, actor=user, ip=ip)
    return doc


@transaction.atomic
def decide(doc, user, decision, note="", ip=None):
    doc = _locked(doc)
    _require(user, doc, "decide")
    mapping = {"approve": S.APPROVED, "reject": S.REJECTED, "revise": S.REVISION_REQUESTED}
    if decision not in mapping:
        raise WorkflowError("Decision must be approve, reject or revise.")
    if decision != "approve" and not note.strip():
        raise WorkflowError("A reason is required to reject or request a revision.")
    to = mapping[decision]
    _transition(doc, to, actor=user, ip=ip, note=note, public_note=note if to == S.REVISION_REQUESTED else "")
    log("decision", actor=user, document=doc, ip=ip, detail={"decision": decision, "note": note})
    if to in (S.REVISION_REQUESTED, S.APPROVED, S.REJECTED):
        _notify(doc, f"Update on {doc.tracking_number}: {PUBLIC_LABELS[to]}",
                f"Your document '{doc.title}' status: {PUBLIC_LABELS[to]}.\n" + (f"Message from the office: {note}\n" if to == S.REVISION_REQUESTED else ""))
    return doc


@transaction.atomic
def complete(doc, user, ip=None):
    doc = _locked(doc)
    _require(user, doc, "complete")
    doc.completed_at = timezone.now()
    doc.save(update_fields=["completed_at", "updated_at"])
    _transition(doc, S.COMPLETED, actor=user, ip=ip)
    _notify(doc, f"Completed: {doc.tracking_number}", f"Processing of '{doc.title}' is complete.")
    return doc


@transaction.atomic
def archive(doc, user, ip=None):
    """Archive is NOT deletion; it schedules a retention review (period pending approval)."""
    doc = _locked(doc)
    _require(user, doc, "archive")
    doc.archived_at = timezone.now()
    doc.retention_review_date = timezone.localdate() + timedelta(days=365 * settings.RETENTION_REVIEW_YEARS)
    doc.save(update_fields=["archived_at", "retention_review_date", "updated_at"])
    _transition(doc, S.ARCHIVED, actor=user, ip=ip)
    return doc


@transaction.atomic
def set_custody(doc, user, location, ip=None):
    doc = _locked(doc)
    if not can_act(user, doc, "custody"):
        raise PermissionDenied("Not authorized.")
    old, doc.physical_location = doc.physical_location, location[:200]
    doc.save(update_fields=["physical_location", "updated_at"])
    log("custody:updated", actor=user, document=doc, ip=ip, detail={"from": old, "to": doc.physical_location})
    return doc


@transaction.atomic
def physical_intake(user, *, data, file=None, ip=None):
    """Controlled fallback: staff register a paper document the submitter handed in. Identity
    is verified in person, so the document starts at VERIFIED and still needs registration."""
    if not can_act(user, None, "intake"):
        raise PermissionDenied("Not authorized.")
    doc = Document.objects.create(channel="physical", physical_required=True, status=S.VERIFIED,
                                  verified_at=timezone.now(), **data)
    if file:
        add_attachment(doc, file, user=user)
    log("intake:physical", actor=user, document=doc, ip=ip, to_status=S.VERIFIED, public_label=PUBLIC_LABELS[S.VERIFIED])
    return doc
