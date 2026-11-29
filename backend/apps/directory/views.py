from rest_framework import serializers, viewsets

from .models import Office


class OfficeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Office
        fields = ["id", "name", "code", "level", "parent"]


class OfficeViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = OfficeSerializer
    queryset = Office.objects.filter(is_active=True)
    pagination_class = None
