"""Payment webhooks and the sandbox payment page's API.

``POST /api/v1/payments/webhooks/<provider>/`` is called by the provider. It needs
no session or CSRF token: the signature is the proof, and an unverified request
changes nothing. The sandbox endpoints exist only while
``PAYMENT_SANDBOX_ENABLED`` is set (never in production).
"""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt, csrf_protect
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.shop.services import ShopConflict

from . import services
from .models import OnlinePayment, PaymentStatus
from .providers import sandbox


@method_decorator(csrf_exempt, name="dispatch")
class WebhookView(APIView):
    authentication_classes: list[Any] = []
    permission_classes = [AllowAny]

    @extend_schema(request=OpenApiTypes.OBJECT, responses={200: OpenApiTypes.OBJECT})
    def post(self, request: Request, provider: str) -> Response:
        if provider not in ("sandbox",):
            raise NotFound("Unknown payment provider.")
        result = services.handle_webhook(provider, dict(request.headers), request.body)
        return Response({"received": True, "result": result})


def _sandbox_payment(reference: str) -> OnlinePayment:
    if not settings.PAYMENT_SANDBOX_ENABLED:
        raise NotFound("The sandbox is turned off.")
    payment = (
        OnlinePayment.objects.select_related("order__organization")
        .filter(provider="sandbox", provider_reference=reference)
        .first()
    )
    if payment is None:
        raise NotFound("No such sandbox payment.")
    return payment


class SandboxPaymentView(APIView):
    """What the sandbox checkout page shows. A real gateway hosts this page itself."""

    authentication_classes: list[Any] = []
    permission_classes = [AllowAny]

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request: Request, reference: str) -> Response:
        payment = _sandbox_payment(reference)
        return Response(
            {
                "reference": payment.provider_reference,
                "merchant": payment.order.organization.name,
                "order_number": payment.order.number,
                "amount": str(payment.amount),
                "currency": payment.currency,
                "status": payment.status,
                "return_url": payment.return_url,
            }
        )


class SandboxOutcomeSerializer(serializers.Serializer[Any]):
    outcome = serializers.ChoiceField(choices=["succeed", "fail"])


@method_decorator(csrf_protect, name="dispatch")
class SandboxCompleteView(APIView):
    """The tester approves or declines; the sandbox then calls our webhook, signed."""

    authentication_classes: list[Any] = []
    permission_classes = [AllowAny]

    @extend_schema(
        request=SandboxOutcomeSerializer,
        responses={
            200: inline_serializer(
                "SandboxResult",
                {"return_url": serializers.CharField(), "result": serializers.CharField()},
            )
        },
    )
    def post(self, request: Request, reference: str) -> Response:
        payment = _sandbox_payment(reference)
        data = SandboxOutcomeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        if payment.status != PaymentStatus.PENDING:
            raise ShopConflict("This payment is already finished.", "payment_finished")
        succeed = data.validated_data["outcome"] == "succeed"
        body = sandbox.build_event(
            "payment.succeeded" if succeed else "payment.failed",
            {
                "payment_reference": payment.provider_reference,
                "amount": str(payment.amount),
                "currency": payment.currency,
                **({} if succeed else {"reason": "Card declined (sandbox)"}),
            },
        )
        result = services.handle_webhook(
            "sandbox", {sandbox.SIGNATURE_HEADER: sandbox.sign(body)}, body
        )
        return Response(
            {"return_url": payment.return_url, "result": result}, status=status.HTTP_200_OK
        )
