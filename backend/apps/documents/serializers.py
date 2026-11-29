from rest_framework import serializers

from . import services
from .models import Attachment, AuditLog, Category, Confidentiality, Document, Routing, SubmitterType


class AttachmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Attachment
        fields = ["id", "original_name", "size", "sha256", "version", "uploaded_at"]


class RoutingSerializer(serializers.ModelSerializer):
    from_office = serializers.StringRelatedField()
    to_office = serializers.StringRelatedField()

    class Meta:
        model = Routing
        fields = ["id", "from_office", "to_office", "status", "note", "sent_at", "received_at"]


class AuditSerializer(serializers.ModelSerializer):
    actor = serializers.SerializerMethodField()

    def get_actor(self, o):
        return (o.actor.get_full_name() or o.actor.username) if o.actor else o.actor_label

    class Meta:
        model = AuditLog
        fields = ["id", "action", "actor", "from_status", "to_status", "detail", "created_at"]


class DocumentListSerializer(serializers.ModelSerializer):
    current_office_name = serializers.CharField(source="current_office.name", default=None, read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    is_overdue = serializers.BooleanField(read_only=True)

    class Meta:
        model = Document
        fields = ["id", "tracking_number", "title", "category", "confidentiality", "status", "status_label",
                  "channel", "submitter_name", "current_office", "current_office_name", "due_date",
                  "is_overdue", "created_at", "updated_at"]


class DocumentDetailSerializer(DocumentListSerializer):
    attachments = AttachmentSerializer(many=True, read_only=True)
    routings = RoutingSerializer(many=True, read_only=True)
    history = serializers.SerializerMethodField()
    actions = serializers.SerializerMethodField()
    pending_office = serializers.SerializerMethodField()

    def get_history(self, o):
        return AuditSerializer(o.audit.all(), many=True).data

    def get_actions(self, o):
        return services.available_actions(self.context["request"].user, o)

    def get_pending_office(self, o):
        p = o.pending_routing
        return p.to_office.name if p else None

    class Meta(DocumentListSerializer.Meta):
        fields = DocumentListSerializer.Meta.fields + [
            "description", "submitter_email", "submitter_type", "submitter_org", "physical_location",
            "physical_required", "registered_at", "completed_at", "archived_at", "retention_review_date",
            "attachments", "routings", "history", "actions", "pending_office"]


class SubmissionSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=255)
    description = serializers.CharField(allow_blank=True, required=False, default="")
    category = serializers.ChoiceField(choices=Category.choices, default=Category.OTHER)
    submitter_name = serializers.CharField(max_length=200)
    submitter_email = serializers.EmailField()
    submitter_type = serializers.ChoiceField(choices=SubmitterType.choices, default=SubmitterType.EXTERNAL)
    submitter_org = serializers.CharField(max_length=200, allow_blank=True, required=False, default="")
    file = serializers.FileField()


class IntakeSerializer(SubmissionSerializer):
    file = serializers.FileField(required=False)


class VerifySerializer(serializers.Serializer):
    code = serializers.CharField(max_length=6)


class TrackSerializer(serializers.Serializer):
    tracking_number = serializers.CharField(max_length=24)
    email = serializers.EmailField()


class RegisterSerializer(serializers.Serializer):
    category = serializers.ChoiceField(choices=Category.choices, required=False)
    confidentiality = serializers.ChoiceField(choices=Confidentiality.choices, required=False)
    due_date = serializers.DateField(required=False)
    physical_required = serializers.BooleanField(required=False)


class RouteSerializer(serializers.Serializer):
    office = serializers.IntegerField()
    note = serializers.CharField(allow_blank=True, required=False, default="")


class DecideSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=["approve", "reject", "revise"])
    note = serializers.CharField(allow_blank=True, required=False, default="")


class CustodySerializer(serializers.Serializer):
    location = serializers.CharField(max_length=200, allow_blank=True)
