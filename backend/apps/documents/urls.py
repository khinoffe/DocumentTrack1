from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("documents", views.DocumentViewSet, basename="document")

urlpatterns = [
    path("public/submissions/", views.PublicSubmitView.as_view()),
    path("public/submissions/<uuid:pk>/verify/", views.PublicVerifyView.as_view()),
    path("public/submissions/<uuid:pk>/resend/", views.PublicResendView.as_view()),
    path("public/track/", views.PublicTrackView.as_view()),
    path("public/revisions/", views.PublicRevisionView.as_view()),
    path("reports/summary/", views.ReportSummaryView.as_view()),
] + router.urls
