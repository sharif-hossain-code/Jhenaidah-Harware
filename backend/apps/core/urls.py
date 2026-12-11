from django.urls import path

from .views import LivenessView, OpsCheckView, ReadinessView

urlpatterns = [
    path("health/", LivenessView.as_view(), name="health-live"),
    path("health/ready/", ReadinessView.as_view(), name="health-ready"),
    path("health/ops/", OpsCheckView.as_view(), name="health-ops"),
]
