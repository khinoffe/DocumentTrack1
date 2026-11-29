from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path

urlpatterns = [
    path("api/health/", lambda r: JsonResponse({"status": "ok"})),
    path("admin/", admin.site.urls),
    path("api/", include("apps.accounts.urls")),
    path("api/", include("apps.directory.urls")),
    path("api/", include("apps.documents.urls")),
]
