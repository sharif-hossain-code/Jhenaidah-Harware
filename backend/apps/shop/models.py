"""Online store: settings, customer accounts, carts and online orders (Phase 5).

An online order keeps three separate statuses (section 7.7): the order itself,
its payment and its fulfilment. Placing an order reserves stock through the
inventory services; handing it over issues the stock. See ADR-0009.
"""

from __future__ import annotations

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower

from apps.catalog.models import ProductVariant, UnitOfMeasure
from apps.core.decimals import AmountField, FactorField, PriceField, QuantityField
from apps.core.models import UUIDModel
from apps.customers.models import Customer
from apps.organizations.models import Branch, Organization, Warehouse

LANGUAGES = [("en", "English"), ("ar", "Arabic")]


class StoreSettings(UUIDModel):
    """One per organization. Without it the storefront is closed."""

    organization = models.OneToOneField(
        Organization, on_delete=models.PROTECT, related_name="store_settings"
    )
    is_open = models.BooleanField(default=True)
    # Online prices are resolved as if sold in this branch.
    pricing_branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="+")
    # Home delivery ships from here; empty means no delivery.
    delivery_warehouse = models.ForeignKey(
        Warehouse, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    pickup_warehouses = models.ManyToManyField(Warehouse, blank=True, related_name="+")
    delivery_fee = AmountField(default=0)
    free_delivery_over = AmountField(null=True, blank=True)
    allow_guest_checkout = models.BooleanField(default=True)
    payment_timeout_minutes = models.PositiveSmallIntegerField(default=30)
    contact_phone = models.CharField(max_length=30, blank=True)
    contact_email = models.EmailField(blank=True)

    class Meta:
        verbose_name_plural = "store settings"
        constraints = [
            models.CheckConstraint(condition=Q(delivery_fee__gte=0), name="store_fee_gte_0"),
            models.CheckConstraint(
                condition=Q(payment_timeout_minutes__gte=5), name="store_timeout_gte_5"
            ),
        ]


class ShopAccount(UUIDModel):
    """A customer's sign-in for the storefront. Separate from staff users on purpose:
    a shop account can never call staff endpoints."""

    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    customer = models.OneToOneField(Customer, on_delete=models.PROTECT, related_name="shop_account")
    email = models.EmailField()
    password = models.CharField(max_length=128)
    name = models.CharField(max_length=200)
    phone = models.CharField(max_length=30, blank=True)
    preferred_language = models.CharField(max_length=2, choices=LANGUAGES, default="en")
    is_active = models.BooleanField(default=True)
    last_login_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["email"]
        constraints = [
            models.UniqueConstraint("organization", Lower("email"), name="uniq_shop_account_email"),
        ]

    def __str__(self) -> str:
        return self.email

    def set_password(self, raw: str) -> None:
        self.password = make_password(raw)

    def check_password(self, raw: str) -> bool:
        return check_password(raw, self.password)


class Cart(UUIDModel):
    """Items only: ``[{"variant": id, "unit": id, "quantity": "2"}]``. Prices are
    always worked out again on the server."""

    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    account = models.OneToOneField(
        ShopAccount, on_delete=models.CASCADE, null=True, blank=True, related_name="cart"
    )
    lines = models.JSONField(default=list, blank=True)


class OrderStatus(models.TextChoices):
    PENDING_PAYMENT = "pending_payment", "Waiting for payment"
    CONFIRMED = "confirmed", "Confirmed"
    COMPLETED = "completed", "Completed"
    CANCELLED = "cancelled", "Cancelled"
    EXPIRED = "expired", "Expired"


class OrderPaymentStatus(models.TextChoices):
    UNPAID = "unpaid", "Not paid"
    PAID = "paid", "Paid"
    REFUND_PENDING = "refund_pending", "Refund in progress"
    REFUNDED = "refunded", "Refunded"


class FulfilmentStatus(models.TextChoices):
    UNFULFILLED = "unfulfilled", "Not yet prepared"
    PARTIALLY_FULFILLED = "partially_fulfilled", "Partly delivered"
    READY_FOR_PICKUP = "ready_for_pickup", "Ready for pickup"
    FULFILLED = "fulfilled", "Handed over"
    NOT_REQUIRED = "not_required", "Not required"


class FulfilmentMethod(models.TextChoices):
    DELIVERY = "delivery", "Home delivery"
    PICKUP = "pickup", "Store pickup"


class OnlineOrder(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    number = models.CharField(max_length=40)
    account = models.ForeignKey(
        ShopAccount, on_delete=models.PROTECT, null=True, blank=True, related_name="orders"
    )
    customer = models.ForeignKey(
        Customer, on_delete=models.PROTECT, null=True, blank=True, related_name="online_orders"
    )
    # The branch and warehouse that fulfil the order (staff see it in that branch).
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="+")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="+")
    pricing_branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=16, choices=OrderStatus.choices)
    payment_status = models.CharField(max_length=16, choices=OrderPaymentStatus.choices)
    fulfilment_status = models.CharField(max_length=20, choices=FulfilmentStatus.choices)
    fulfilment_method = models.CharField(max_length=10, choices=FulfilmentMethod.choices)
    contact_name = models.CharField(max_length=200)
    contact_email = models.EmailField()
    contact_phone = models.CharField(max_length=30)
    delivery_address = models.JSONField(default=dict, blank=True)
    delivery_zone = models.ForeignKey(
        "delivery.DeliveryZone", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    weight_kg = models.DecimalField(
        max_digits=12, decimal_places=3, default=0, help_text="Known weight of the goods"
    )
    note = models.CharField(max_length=300, blank=True)
    language = models.CharField(max_length=2, choices=LANGUAGES, default="en")
    price_type = models.CharField(max_length=10)
    currency = models.CharField(max_length=3)
    subtotal = AmountField()
    delivery_fee = AmountField(default=0)
    total = AmountField()
    paid_total = AmountField(default=0)
    refunded_total = AmountField(default=0)
    idempotency_key = models.CharField(max_length=64)
    request_hash = models.CharField(max_length=64)
    # Lets a guest open their order from the confirmation link or email.
    access_token = models.CharField(max_length=64)
    expires_at = models.DateTimeField(help_text="Unpaid orders are cancelled after this")
    confirmed_at = models.DateTimeField(null=True, blank=True)
    ready_at = models.DateTimeField(null=True, blank=True)
    fulfilled_at = models.DateTimeField(null=True, blank=True)
    fulfilled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    cancel_reason = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint("organization", "number", name="uniq_online_order_number"),
            models.UniqueConstraint(
                "organization", "idempotency_key", name="uniq_online_order_idempotency"
            ),
            models.CheckConstraint(
                condition=Q(subtotal__gte=0, delivery_fee__gte=0, total__gte=0),
                name="online_order_amounts_gte_0",
            ),
            models.CheckConstraint(
                condition=Q(total=F("subtotal") + F("delivery_fee")), name="online_order_total"
            ),
            models.CheckConstraint(
                condition=Q(paid_total__gte=0, paid_total__lte=F("total")),
                name="online_order_paid_lte_total",
            ),
            models.CheckConstraint(
                condition=Q(refunded_total__gte=0, refunded_total__lte=F("paid_total")),
                name="online_order_refund_lte_paid",
            ),
            models.CheckConstraint(
                condition=~Q(fulfilment_method="pickup") | Q(delivery_fee=0),
                name="online_order_pickup_no_fee",
            ),
            models.CheckConstraint(
                condition=~Q(payment_status="paid") | Q(paid_total=F("total")),
                name="online_order_paid_in_full",
            ),
        ]
        indexes = [models.Index(fields=["status", "expires_at"])]

    def __str__(self) -> str:
        return self.number

    @property
    def is_open_for_payment(self) -> bool:
        return self.status == OrderStatus.PENDING_PAYMENT


class OnlineOrderLine(UUIDModel):
    order = models.ForeignKey(OnlineOrder, on_delete=models.CASCADE, related_name="lines")
    line_no = models.PositiveIntegerField()
    variant = models.ForeignKey(ProductVariant, on_delete=models.PROTECT, related_name="+")
    unit = models.ForeignKey(UnitOfMeasure, on_delete=models.PROTECT, related_name="+")
    quantity = QuantityField()
    factor = FactorField()
    base_quantity = QuantityField()
    unit_price = PriceField()
    line_total = AmountField()
    price_snapshot = models.JSONField(default=dict)
    # [{"reservation": id, "location": id, "lot": id|None, "quantity": "2.0000"}]. A
    # partly delivered reservation is replaced by a new one, which is appended here.
    allocations = models.JSONField(default=list, blank=True)
    # Base units picked and delivered so far (Phase 6). Never more than ordered.
    picked_quantity = QuantityField(default=0)
    delivered_quantity = QuantityField(default=0)

    class Meta:
        ordering = ["line_no"]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="online_line_qty_gt_0"),
            models.CheckConstraint(condition=Q(unit_price__gte=0), name="online_line_price_gte_0"),
            models.CheckConstraint(
                condition=Q(
                    delivered_quantity__gte=0,
                    delivered_quantity__lte=F("picked_quantity"),
                    picked_quantity__lte=F("base_quantity"),
                ),
                name="online_line_delivered_lte_picked_lte_qty",
            ),
        ]


class NotificationKind(models.TextChoices):
    PLACED = "placed", "Order placed"
    CONFIRMED = "confirmed", "Payment received"
    READY = "ready", "Ready for pickup"
    CANCELLED = "cancelled", "Order cancelled"
    REFUNDED = "refunded", "Refund issued"
    DELIVERY_SCHEDULED = "dlv_sched", "Delivery scheduled"
    OUT_FOR_DELIVERY = "dlv_out", "Out for delivery"
    DELIVERED = "dlv_done", "Delivered"
    DELIVERY_FAILED = "dlv_failed", "Delivery failed"


class NotificationStatus(models.TextChoices):
    QUEUED = "queued", "Queued"
    SENT = "sent", "Sent"
    FAILED = "failed", "Failed"


class OrderNotification(UUIDModel):
    """Each customer message is recorded once per order and kind, so retries and
    duplicate events never send it twice."""

    order = models.ForeignKey(OnlineOrder, on_delete=models.CASCADE, related_name="notifications")
    kind = models.CharField(max_length=12, choices=NotificationKind.choices)
    channel = models.CharField(max_length=10, default="email")
    # Tells repeated messages of one kind apart, e.g. "DLV-000003/2" for the second
    # attempt of a delivery. Empty for once-per-order messages.
    key = models.CharField(max_length=60, blank=True, default="")
    details = models.JSONField(default=dict, blank=True, help_text="Values for the message")
    recipient = models.CharField(max_length=254)
    status = models.CharField(
        max_length=8, choices=NotificationStatus.choices, default=NotificationStatus.QUEUED
    )
    sent_at = models.DateTimeField(null=True, blank=True)
    error = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(
                "order", "kind", "channel", "key", name="uniq_order_notification_key"
            ),
        ]
