import hmac

from django.conf import settings
from django.http import HttpRequest, JsonResponse
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from .health import check_database, check_redis
from .monitoring import overall, run_checks
from .request_context import get_request_id

SERVICE_NAME = "jhenaidah-api"


class LivenessView(APIView):
    """The process is up and able to serve HTTP. Does not touch dependencies."""

    permission_classes = [AllowAny]
    authentication_classes: list[type] = []

    @extend_schema(
        summary="Liveness probe",
        responses=inline_serializer(
            "Liveness",
            {"status": serializers.CharField(), "service": serializers.CharField()},
        ),
    )
    def get(self, request: Request) -> Response:
        return Response({"status": "ok", "service": SERVICE_NAME})


class ReadinessView(APIView):
    """Database and Redis are reachable. Returns 503 when any dependency fails."""

    permission_classes = [AllowAny]
    authentication_classes: list[type] = []

    @extend_schema(
        summary="Readiness probe",
        responses={
            200: inline_serializer(
                "Readiness",
                {
                    "status": serializers.CharField(),
                    "service": serializers.CharField(),
                    "checks": serializers.DictField(),
                    "time_zone": serializers.CharField(),
                    "currency": serializers.CharField(),
                },
            ),
            503: None,
        },
    )
    def get(self, request: Request) -> Response:
        checks = {"database": check_database(), "redis": check_redis()}
        ok = all(c.ok for c in checks.values())
        body = {
            "status": "ok" if ok else "degraded",
            "service": SERVICE_NAME,
            "checks": {name: c.as_dict() for name, c in checks.items()},
            "time_zone": settings.BUSINESS_TIME_ZONE,
            "currency": settings.DEFAULT_CURRENCY,
        }
        return Response(
            body, status=status.HTTP_200_OK if ok else status.HTTP_503_SERVICE_UNAVAILABLE
        )


def csrf_failure(request: HttpRequest, reason: str = "") -> JsonResponse:
    """CSRF rejections in the API's JSON error format instead of Django's HTML page."""
    return JsonResponse(
        {
            "error": {
                "code": "csrf_failed",
                "message": "Security check failed. Reload the page and try again.",
                "details": None,
                "request_id": get_request_id(),
            }
        },
        status=403,
    )


class OpsCheckView(APIView):
    """Operational checks for an external uptime monitor. Needs the ``OPS_CHECK_TOKEN``
    bearer token; without a configured token the endpoint does not exist (404). Returns 503
    when any check is critical, so a monitor can alert on the status code alone."""

    permission_classes = [AllowAny]
    authentication_classes: list[type] = []

    @extend_schema(
        summary="Operational checks (monitoring token)",
        responses={
            200: inline_serializer(
                "OpsChecks",
                {
                    "status": serializers.CharField(),
                    "checks": serializers.ListField(child=serializers.DictField()),
                },
            ),
            404: None,
            503: None,
        },
    )
    def get(self, request: Request) -> Response:
        expected = settings.OPS_CHECK_TOKEN
        given = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
        if not expected or not hmac.compare_digest(given.encode(), expected.encode()):
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        checks = run_checks()
        state = overall(checks)
        return Response(
            {"status": state, "checks": [c.as_dict() for c in checks]},
            status=status.HTTP_503_SERVICE_UNAVAILABLE
            if state == "critical"
            else status.HTTP_200_OK,
        )
