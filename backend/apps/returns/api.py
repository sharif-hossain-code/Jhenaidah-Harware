"""Return authorisations for online orders (Phase 9). See ``services`` for the rules."""

from __future__ import annotations

from typing import Any

from django.db.models import Prefetch, Q, QuerySet
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import ActionPermission, current_org_id
from apps.access.services import has_permission_anywhere, scoped_branches, scoped_warehouses
from apps.audit.services import diff, record_event
from apps.core.serializers import uuid_param
from apps.shop.models import OnlineOrder, OnlineOrderLine

from . import services
from .models import ReturnPolicy, ReturnReason, ReturnRequest, ReturnRequestLine, ReturnStatus


def _name(user: Any) -> str | None:
    return (user.get_full_name() or user.username) if user else None


class ReturnPolicySerializer(serializers.ModelSerializer[ReturnPolicy]):
    class Meta:
        model = ReturnPolicy
        fields = ["window_days", "allow_change_of_mind"]


class ReturnPolicyView(APIView):
    """How long after delivery customers may return goods."""

    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {"get": "sales.view", "patch": "ecommerce.manage"}
    organization_wide_actions = {"patch"}
    serializer_class = ReturnPolicySerializer

    def get(self, request: Request) -> Response:
        return Response(ReturnPolicySerializer(services.policy_for(current_org_id(request))).data)

    def patch(self, request: Request) -> Response:
        policy = services.policy_for(current_org_id(request))
        before = ReturnPolicySerializer(policy).data
        serializer = ReturnPolicySerializer(policy, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        record_event("return_policy.updated", actor=request.user, request=request,
                     entity_type="returns.returnpolicy", entity_id=str(policy.pk),
                     metadata={"changes": diff(before, serializer.data)})  # fmt: skip
        return Response(serializer.data)


class ReturnRequestLineSerializer(serializers.ModelSerializer[ReturnRequestLine]):
    line_no = serializers.IntegerField(source="order_line.line_no", read_only=True)
    sku = serializers.CharField(source="order_line.variant.sku", read_only=True)
    description = serializers.CharField(source="order_line.variant.display_name", read_only=True)
    unit_code = serializers.CharField(source="order_line.unit.code", read_only=True)
    disposition_label = serializers.CharField(source="get_disposition_display", read_only=True)
    disposition_by = serializers.SerializerMethodField()

    class Meta:
        model = ReturnRequestLine
        fields = ["id", "order_line", "line_no", "sku", "description", "unit_code", "quantity",
                  "amount", "disposition", "disposition_label", "disposition_by",
                  "disposition_at"]  # fmt: skip
        read_only_fields = fields

    def get_disposition_by(self, obj: ReturnRequestLine) -> str | None:
        return _name(obj.disposition_by)


class ReturnRequestSerializer(serializers.ModelSerializer[ReturnRequest]):
    order_number = serializers.CharField(source="order.number", read_only=True)
    customer_name = serializers.CharField(source="order.contact_name", read_only=True)
    branch_code = serializers.CharField(source="branch.code", read_only=True)
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    reason_label = serializers.CharField(source="get_reason_display", read_only=True)
    requested_by_name = serializers.SerializerMethodField()
    decided_by_name = serializers.SerializerMethodField()
    received_by_name = serializers.SerializerMethodField()
    refund_status = serializers.CharField(source="refund.status", read_only=True, default=None)
    refund_status_label = serializers.CharField(
        source="refund.get_status_display", read_only=True, default=None
    )
    lines = ReturnRequestLineSerializer(many=True, read_only=True)

    class Meta:
        model = ReturnRequest
        fields = ["id", "number", "order", "order_number", "customer_name", "branch",
                  "branch_code", "warehouse", "warehouse_code", "status", "status_label",
                  "reason", "reason_label", "note", "total", "policy_snapshot",
                  "requested_by_name", "created_at", "decided_by_name", "decided_at",
                  "decision_note", "received_by_name", "received_at", "refunded_at",
                  "refund_status", "refund_status_label", "lines"]  # fmt: skip
        read_only_fields = fields

    def get_requested_by_name(self, obj: ReturnRequest) -> str | None:
        return _name(obj.requested_by)

    def get_decided_by_name(self, obj: ReturnRequest) -> str | None:
        return _name(obj.decided_by)

    def get_received_by_name(self, obj: ReturnRequest) -> str | None:
        return _name(obj.received_by)


class ReturnRequestLineInputSerializer(serializers.Serializer[Any]):
    order_line = serializers.UUIDField()
    quantity = serializers.DecimalField(max_digits=18, decimal_places=4)


class ReturnCreateInputSerializer(serializers.Serializer[Any]):
    order = serializers.UUIDField()
    reason = serializers.ChoiceField(choices=ReturnReason.choices)
    note = serializers.CharField(required=False, allow_blank=True, max_length=300)
    lines = ReturnRequestLineInputSerializer(many=True, allow_empty=False)


class ReturnDecisionInputSerializer(serializers.Serializer[Any]):
    note = serializers.CharField(required=False, allow_blank=True, max_length=300)


class ReturnInspectInputSerializer(serializers.Serializer[Any]):
    line = serializers.UUIDField()
    disposition = serializers.ChoiceField(choices=["restocked", "damaged"])


class ReturnableLineSerializer(serializers.Serializer[Any]):
    order_line = serializers.UUIDField()
    sku = serializers.CharField()
    description = serializers.CharField()
    unit_code = serializers.CharField()
    unit_price = serializers.DecimalField(max_digits=18, decimal_places=4)
    delivered = serializers.DecimalField(max_digits=18, decimal_places=4)
    returnable = serializers.DecimalField(max_digits=18, decimal_places=4)


class ReturnableSerializer(serializers.Serializer[Any]):
    order = serializers.UUIDField()
    order_number = serializers.CharField()
    handed_over_on = serializers.DateField(allow_null=True)
    window_days = serializers.IntegerField()
    lines = ReturnableLineSerializer(many=True)


class ReadOrActionPermission(ActionPermission):
    """Reading needs sales.view, or the stock permissions that receive and inspect
    returns (stock staff may not see sales); the queryset narrows it to their scope."""

    READ_CODES = ("sales.view", "inventory.receive", "inventory.approve")

    def has_permission(self, request: Request, view: APIView) -> bool:
        if getattr(view, "action", None) in ("list", "retrieve"):
            user = request.user
            if not user or not user.is_authenticated or not getattr(user, "organization_id", None):
                return False
            return any(has_permission_anywhere(user, code) for code in self.READ_CODES)
        return super().has_permission(request, view)


@extend_schema_view(list=extend_schema(parameters=[
    OpenApiParameter("status", str), OpenApiParameter("order", str),
    OpenApiParameter("search", str),
]))  # fmt: skip
class ReturnRequestViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet[ReturnRequest]
):
    """Each step re-checks the permission in the return's branch or warehouse."""

    permission_classes = [IsAuthenticated, ReadOrActionPermission]
    action_permissions = {
        "create": "sales.create",
        "returnable": "sales.create", "authorise": "sales.refund", "reject": "sales.refund",
        "cancel": "sales.create", "receive": "inventory.receive",
        "inspect": "inventory.approve", "refund": "sales.refund",
    }  # fmt: skip
    serializer_class = ReturnRequestSerializer
    queryset = ReturnRequest.objects.none()

    def get_queryset(self) -> QuerySet[ReturnRequest]:
        user = self.request.user
        visible = (
            Q(branch_id__in=scoped_branches(user, "sales.view").values("id"))
            | Q(warehouse_id__in=scoped_warehouses(user, "inventory.receive").values("id"))
            | Q(warehouse_id__in=scoped_warehouses(user, "inventory.approve").values("id"))
        )
        qs = (
            ReturnRequest.objects.filter(organization_id=current_org_id(self.request))
            .filter(visible)
            .select_related(
                "order",
                "branch",
                "warehouse",
                "requested_by",
                "decided_by",
                "received_by",
                "refund",
            )  # fmt: skip
            .prefetch_related(
                Prefetch(
                    "lines",
                    ReturnRequestLine.objects.select_related(
                        "order_line__variant", "order_line__unit", "disposition_by"
                    ),
                )
            )
        )
        if self.action == "list":
            params = self.request.query_params
            status_ = params.get("status")
            if status_ == "open":
                qs = qs.filter(status__in=[ReturnStatus.REQUESTED, ReturnStatus.AUTHORISED,
                                           ReturnStatus.RECEIVED])  # fmt: skip
            elif status_:
                qs = qs.filter(status=status_)
            order = uuid_param(self.request, "order")
            if order:
                qs = qs.filter(order_id=order)
            search = (params.get("search") or "").strip()
            if search:
                qs = qs.filter(Q(number__icontains=search) | Q(order__number__icontains=search)
                               | Q(order__contact_name__icontains=search))  # fmt: skip
        return qs

    def _order(self, order_id: Any) -> OnlineOrder:
        order = (
            OnlineOrder.objects.filter(
                organization_id=current_org_id(self.request),
                branch_id__in=scoped_branches(self.request.user, "sales.view").values("id"),
                pk=order_id,
            )
            .select_related("branch", "warehouse")
            .first()
        )
        if order is None:
            raise services.ReturnError("Order not found.", "not_found")
        return order

    def _respond(self, rma: ReturnRequest, code: int = 200) -> Response:
        return Response(
            ReturnRequestSerializer(self.get_queryset().get(pk=rma.pk)).data, status=code
        )

    @extend_schema(
        parameters=[OpenApiParameter("order", str, required=True)],
        responses={200: ReturnableSerializer},
    )
    @action(detail=False, methods=["get"])
    def returnable(self, request: Request) -> Response:
        """What can still be returned from an order, and the policy window."""
        order = self._order(uuid_param(request, "order"))
        policy = services.policy_for(order.organization_id)
        lines = OnlineOrderLine.objects.filter(order=order).select_related("variant", "unit")
        return Response(ReturnableSerializer({
            "order": order.pk, "order_number": order.number,
            "handed_over_on": services.handed_over_on(order), "window_days": policy.window_days,
            "lines": [
                {"order_line": ln.pk, "sku": ln.variant.sku, "description": ln.variant.display_name,
                 "unit_code": ln.unit.code, "unit_price": ln.unit_price,
                 "delivered": ln.delivered_quantity / ln.factor,
                 "returnable": services.returnable_quantity(ln)}
                for ln in lines
            ],
        }).data)  # fmt: skip

    @extend_schema(request=ReturnCreateInputSerializer, responses={201: ReturnRequestSerializer})
    def create(self, request: Request) -> Response:
        data = ReturnCreateInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        order = self._order(v["order"])
        by_id = {ln.pk: ln for ln in order.lines.select_related("variant")}
        lines = []
        for item in v["lines"]:
            line = by_id.get(item["order_line"])
            if line is None:
                raise services.ReturnError("That line is not on this order.", "invalid_line")
            lines.append(services.LineRequest(line, item["quantity"]))
        rma = services.create_request(order, user=request.user, reason=v["reason"], lines=lines,
                                      note=v.get("note", ""), request=request)  # fmt: skip
        return self._respond(rma, 201)

    @extend_schema(request=ReturnDecisionInputSerializer, responses={200: ReturnRequestSerializer})
    @action(detail=True, methods=["post"])
    def authorise(self, request: Request, pk: Any = None) -> Response:
        data = ReturnDecisionInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return self._respond(services.decide(self.get_object(), user=request.user, approve=True,
                                             note=data.validated_data.get("note", ""),
                                             request=request))  # fmt: skip

    @extend_schema(request=ReturnDecisionInputSerializer, responses={200: ReturnRequestSerializer})
    @action(detail=True, methods=["post"])
    def reject(self, request: Request, pk: Any = None) -> Response:
        data = ReturnDecisionInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return self._respond(services.decide(self.get_object(), user=request.user, approve=False,
                                             note=data.validated_data.get("note", ""),
                                             request=request))  # fmt: skip

    @extend_schema(request=ReturnDecisionInputSerializer, responses={200: ReturnRequestSerializer})
    @action(detail=True, methods=["post"])
    def cancel(self, request: Request, pk: Any = None) -> Response:
        data = ReturnDecisionInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return self._respond(services.cancel(self.get_object(), user=request.user,
                                             note=data.validated_data.get("note", ""),
                                             request=request))  # fmt: skip

    @extend_schema(request=None, responses={200: ReturnRequestSerializer})
    @action(detail=True, methods=["post"])
    def receive(self, request: Request, pk: Any = None) -> Response:
        return self._respond(services.receive(self.get_object(), user=request.user,
                                              request=request))  # fmt: skip

    @extend_schema(request=ReturnInspectInputSerializer, responses={200: ReturnRequestSerializer})
    @action(detail=True, methods=["post"])
    def inspect(self, request: Request, pk: Any = None) -> Response:
        data = ReturnInspectInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return self._respond(services.inspect(
            self.get_object(), line_id=data.validated_data["line"], user=request.user,
            disposition=data.validated_data["disposition"], request=request,
        ))  # fmt: skip

    @extend_schema(request=None, responses={200: ReturnRequestSerializer})
    @action(detail=True, methods=["post"])
    def refund(self, request: Request, pk: Any = None) -> Response:
        return self._respond(services.refund(self.get_object(), user=request.user,
                                             request=request))  # fmt: skip
