from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.utils import timezone
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts.models import ADMIN_ROLES, Role
from apps.directory.models import Office

from . import services
from .models import Document, Status
from .serializers import (CustodySerializer, DecideSerializer, DocumentDetailSerializer, DocumentListSerializer,
                          IntakeSerializer, RegisterSerializer, RouteSerializer, SubmissionSerializer, TrackSerializer,
                          VerifySerializer)
from .services import WorkflowError


def client_ip(request):
    fwd = request.META.get("HTTP_X_FORWARDED_FOR")
    return fwd.split(",")[0].strip() if fwd else request.META.get("REMOTE_ADDR")


class PublicBase(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "public"


def _err(msg, status=400):
    return Response({"detail": msg}, status=status)


# ------------------------------------------------------------------ public
class PublicSubmitView(PublicBase):
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        s = SubmissionSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        data = dict(s.validated_data)
        file = data.pop("file")
        try:
            doc = services.public_submit(data=data, file=file, ip=client_ip(request))
        except WorkflowError as e:
            return _err(str(e))
        return Response({"id": str(doc.id), "message": "Submitted. Check your email for a 6-digit verification code."}, status=201)


class PublicVerifyView(PublicBase):
    def post(self, request, pk):
        s = VerifySerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            doc = Document.objects.get(pk=pk)
            services.verify_submission(doc, s.validated_data["code"], ip=client_ip(request))
        except (Document.DoesNotExist, ValueError):
            return _err("Submission not found.", 404)
        except WorkflowError as e:
            return _err(str(e))
        return Response({"message": "Verified. You will receive a tracking number by email once the document is registered."})


class PublicResendView(PublicBase):
    def post(self, request, pk):
        try:
            doc = Document.objects.get(pk=pk, status=Status.SUBMITTED)
        except (Document.DoesNotExist, ValueError):
            return _err("Submission not found.", 404)
        services.issue_verification_code(doc)
        return Response({"message": "A new code was sent."})


def _find_for_tracking(data):
    try:
        doc = Document.objects.select_related("current_office").get(
            tracking_number=data["tracking_number"].strip().upper(), submitter_email__iexact=data["email"].strip())
    except Document.DoesNotExist:
        return None
    return doc


class PublicTrackView(PublicBase):
    throttle_scope = "track"

    def post(self, request):
        s = TrackSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        doc = _find_for_tracking(s.validated_data)
        if not doc:  # same message for wrong number and wrong email: no enumeration
            return _err("No document matches that tracking number and email.", 404)
        return Response(services.public_view(doc))


class PublicRevisionView(PublicBase):
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        s = TrackSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        doc = _find_for_tracking(s.validated_data)
        f = request.FILES.get("file")
        if not doc or not f:
            return _err("Tracking number, matching email and a file are required.", 404 if not doc else 400)
        try:
            services.public_revision(doc, f, request.data.get("message", ""), ip=client_ip(request))
        except WorkflowError as e:
            return _err(str(e))
        return Response({"message": "Revision received."})


# ------------------------------------------------------------------ staff
class DocumentViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAuthenticated]

    def get_serializer_class(self):
        return DocumentDetailSerializer if self.action == "retrieve" else DocumentListSerializer

    def get_queryset(self):
        qs = services.visible_documents(self.request.user).select_related("current_office")
        p = self.request.query_params
        if p.get("status"):
            qs = qs.filter(status=p["status"])
        if p.get("overdue") == "1":
            qs = qs.filter(due_date__lt=timezone.localdate()).exclude(status__in=[Status.COMPLETED, Status.ARCHIVED])
        if p.get("mine") == "1":
            u = self.request.user
            qs = qs.filter(Q(assigned_to=u) | Q(current_office_id=u.office_id)) if u.office_id else qs.filter(assigned_to=u)
        if p.get("q"):
            q = p["q"].strip()
            qs = qs.filter(Q(title__icontains=q) | Q(tracking_number__icontains=q) | Q(submitter_name__icontains=q))
        return qs.order_by("-updated_at")

    def retrieve(self, request, *args, **kwargs):
        resp = super().retrieve(request, *args, **kwargs)
        services.log("document:viewed", actor=request.user, document=self.get_object(), ip=client_ip(request))
        return resp

    def _do(self, request, fn):
        doc = self.get_object()
        try:
            fn(doc)
        except PermissionDenied as e:
            return _err(str(e), 403)
        except WorkflowError as e:
            return _err(str(e))
        doc.refresh_from_db()
        return Response(DocumentDetailSerializer(doc, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def register(self, request, pk=None):
        s = RegisterSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        return self._do(request, lambda d: services.register(d, request.user, ip=client_ip(request), **s.validated_data))

    @action(detail=True, methods=["post"])
    def route(self, request, pk=None):
        s = RouteSerializer(data=request.data)
        s.is_valid(raise_exception=True)

        def run(d):
            try:
                office = Office.objects.get(pk=s.validated_data["office"])
            except Office.DoesNotExist:
                raise WorkflowError("Unknown office.")
            services.route(d, request.user, office, s.validated_data["note"], ip=client_ip(request))
        return self._do(request, run)

    @action(detail=True, methods=["post"])
    def receive(self, request, pk=None):
        return self._do(request, lambda d: services.receive(d, request.user, ip=client_ip(request)))

    @action(detail=True, methods=["post"])
    def process(self, request, pk=None):
        return self._do(request, lambda d: services.start_processing(d, request.user, ip=client_ip(request)))

    @action(detail=True, methods=["post"], url_path="submit-review")
    def submit_review(self, request, pk=None):
        return self._do(request, lambda d: services.submit_for_review(d, request.user, ip=client_ip(request)))

    @action(detail=True, methods=["post"])
    def decide(self, request, pk=None):
        s = DecideSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        return self._do(request, lambda d: services.decide(d, request.user, s.validated_data["decision"], s.validated_data["note"], ip=client_ip(request)))

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        return self._do(request, lambda d: services.complete(d, request.user, ip=client_ip(request)))

    @action(detail=True, methods=["post"])
    def archive(self, request, pk=None):
        return self._do(request, lambda d: services.archive(d, request.user, ip=client_ip(request)))

    @action(detail=True, methods=["post"])
    def custody(self, request, pk=None):
        s = CustodySerializer(data=request.data)
        s.is_valid(raise_exception=True)
        return self._do(request, lambda d: services.set_custody(d, request.user, s.validated_data["location"], ip=client_ip(request)))

    @action(detail=False, methods=["post"], parser_classes=[MultiPartParser, FormParser])
    def intake(self, request):
        s = IntakeSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        data = dict(s.validated_data)
        f = data.pop("file", None)
        try:
            doc = services.physical_intake(request.user, data=data, file=f, ip=client_ip(request))
        except PermissionDenied as e:
            return _err(str(e), 403)
        except WorkflowError as e:
            return _err(str(e))
        return Response(DocumentDetailSerializer(doc, context={"request": request}).data, status=201)

    @action(detail=True, methods=["get"], url_path=r"attachments/(?P<att_id>\d+)/download")
    def download(self, request, pk=None, att_id=None):
        doc = self.get_object()  # visibility enforced by queryset
        att = doc.attachments.filter(pk=att_id).first()
        if not att:
            raise Http404
        services.log("file:downloaded", actor=request.user, document=doc, ip=client_ip(request), detail={"attachment": att.id})
        resp = FileResponse(att.file.open("rb"), as_attachment=True, filename=att.original_name)
        resp["X-Content-Type-Options"] = "nosniff"
        return resp


class ReportSummaryView(APIView):
    """Permission-filtered operational summary (volume, pending, overdue, office workload)."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = services.visible_documents(request.user)
        open_ = qs.exclude(status__in=[Status.COMPLETED, Status.ARCHIVED])
        by_status = {r["status"]: r["n"] for r in qs.values("status").annotate(n=Count("id", distinct=True))}
        workload = list(open_.exclude(current_office=None).values("current_office__name").annotate(n=Count("id", distinct=True)).order_by("-n")[:10])
        return Response({
            "total": qs.count(), "open": open_.count(), "by_status": by_status,
            "overdue": open_.filter(due_date__lt=timezone.localdate()).count(),
            "office_workload": [{"office": w["current_office__name"], "open": w["n"]} for w in workload],
        })
