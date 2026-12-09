"""Domain models for the StockPilot inventory system."""

from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Sum
from django.utils import timezone


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Category(TimeStampedModel):
    name = models.CharField(max_length=120, unique=True)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "categories"

    def __str__(self) -> str:
        return self.name


class Supplier(TimeStampedModel):
    name = models.CharField(max_length=160, unique=True)
    contact_person = models.CharField(max_length=120, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    address = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class Warehouse(TimeStampedModel):
    name = models.CharField(max_length=120, unique=True)
    code = models.CharField(max_length=20, unique=True)
    address = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.code})"


class Product(TimeStampedModel):
    class MeasureType(models.TextChoices):
        PIECES = "pieces", "Pieces"
        WEIGHT = "weight", "Weight"

    sku = models.CharField(max_length=50, unique=True, db_index=True)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    category = models.ForeignKey(
        Category, on_delete=models.PROTECT, related_name="products"
    )
    supplier = models.ForeignKey(
        Supplier,
        on_delete=models.SET_NULL,
        related_name="products",
        null=True,
        blank=True,
    )
    barcode = models.CharField(max_length=64, blank=True, db_index=True)
    unit = models.CharField(max_length=20, default="pcs")
    measure_type = models.CharField(
        max_length=10,
        choices=MeasureType.choices,
        default=MeasureType.PIECES,
        help_text="How this product is counted when it is sold.",
    )
    cost_price = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )
    unit_price = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )
    reorder_level = models.PositiveIntegerField(
        default=10, validators=[MinValueValidator(0)]
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        indexes = [
            models.Index(fields=["is_active", "name"], name="product_active_name_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.sku})"

    @property
    def total_stock(self) -> int:
        """Units on hand across every warehouse.

        Uses a ``stock_on_hand`` annotation when the queryset supplied one to
        avoid N+1 queries; otherwise falls back to an aggregate.
        """
        annotated = getattr(self, "stock_on_hand", None)
        if annotated is not None:
            return int(annotated)
        if "stock_levels" in getattr(self, "_prefetched_objects_cache", {}):
            return sum(level.quantity for level in self.stock_levels.all())
        total = self.stock_levels.aggregate(total=Sum("quantity"))["total"]
        return int(total or 0)

    @property
    def is_low_stock(self) -> bool:
        return self.is_active and self.total_stock <= self.reorder_level

    @property
    def stock_value(self) -> Decimal:
        return (Decimal(self.total_stock) * self.cost_price).quantize(Decimal("0.01"))

    @property
    def retail_value(self) -> Decimal:
        return (Decimal(self.total_stock) * self.unit_price).quantize(Decimal("0.01"))


class StockLevel(TimeStampedModel):
    """Current on-hand quantity for a product in a given warehouse."""

    product = models.ForeignKey(
        Product, on_delete=models.PROTECT, related_name="stock_levels"
    )
    warehouse = models.ForeignKey(
        Warehouse, on_delete=models.PROTECT, related_name="stock_levels"
    )
    quantity = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["warehouse__name", "product__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "warehouse"], name="unique_product_warehouse"
            ),
            models.CheckConstraint(
                condition=models.Q(quantity__gte=0), name="stock_level_qty_gte_0"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.product.sku} @ {self.warehouse.code}: {self.quantity}"


class Memo(TimeStampedModel):
    """A customer sales memo (invoice).

    Saving a memo deducts stock for every line item through the stock movement
    service, so a memo is also a permanent inventory transaction. Memos are
    immutable after creation, mirroring the movement ledger.
    """

    number = models.CharField(max_length=32, unique=True, editable=False)
    customer_name = models.CharField(max_length=180)
    customer_phone = models.CharField(max_length=40, blank=True)
    customer_address = models.TextField(blank=True)
    warehouse = models.ForeignKey(
        Warehouse, on_delete=models.PROTECT, related_name="memos"
    )
    memo_date = models.DateField(default=timezone.localdate)
    note = models.TextField(blank=True)
    subtotal = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal("0.00")
    )
    discount_amount = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal("0.00")
    )
    total = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal("0.00")
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="memos",
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["-memo_date", "-id"]
        indexes = [
            models.Index(fields=["memo_date"], name="memo_date_idx"),
            models.Index(fields=["customer_name"], name="memo_customer_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(subtotal__gte=0), name="memo_subtotal_gte_0"
            ),
            models.CheckConstraint(
                condition=models.Q(discount_amount__gte=0),
                name="memo_discount_gte_0",
            ),
            models.CheckConstraint(
                condition=models.Q(total__gte=0), name="memo_total_gte_0"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.number} · {self.customer_name}"

    @property
    def total_units(self) -> int:
        annotated = getattr(self, "units_total", None)
        if annotated is not None:
            return int(annotated)
        return sum(item.quantity for item in self.items.all())


class MemoItem(models.Model):
    """A single product line on a memo, with the price at sale time."""

    memo = models.ForeignKey(Memo, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(
        Product, on_delete=models.PROTECT, related_name="memo_items"
    )
    measure_type = models.CharField(
        max_length=10,
        choices=Product.MeasureType.choices,
        default=Product.MeasureType.PIECES,
    )
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    line_total = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantity__gte=1), name="memo_item_qty_gte_1"
            ),
            models.CheckConstraint(
                condition=models.Q(unit_price__gte=0),
                name="memo_item_price_gte_0",
            ),
            models.CheckConstraint(
                condition=models.Q(line_total__gte=0),
                name="memo_item_total_gte_0",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.quantity} × {self.product.sku}"


class StockMovement(models.Model):
    """An immutable audit record of an inventory change.

    ``quantity`` is the number of units received/shipped for ``IN``/``OUT``.
    For ``ADJ`` (adjustment) it is the *counted* on-hand quantity after a stock
    take, so it may be zero. ``previous_quantity`` and ``resulting_quantity``
    capture the running position for a complete audit trail.
    """

    class MovementType(models.TextChoices):
        IN = "IN", "Stock In"
        OUT = "OUT", "Stock Out"
        ADJUSTMENT = "ADJ", "Adjustment"

    product = models.ForeignKey(
        Product, on_delete=models.PROTECT, related_name="movements"
    )
    warehouse = models.ForeignKey(
        Warehouse, on_delete=models.PROTECT, related_name="movements"
    )
    movement_type = models.CharField(
        max_length=3, choices=MovementType.choices, db_index=True
    )
    quantity = models.PositiveIntegerField()
    unit_cost = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    previous_quantity = models.PositiveIntegerField(default=0)
    resulting_quantity = models.PositiveIntegerField(default=0)
    reference = models.CharField(max_length=120, blank=True)
    note = models.TextField(blank=True)
    occurred_at = models.DateTimeField(default=timezone.now, db_index=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="stock_movements",
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-occurred_at", "-id"]
        indexes = [
            models.Index(
                fields=["movement_type", "occurred_at"],
                name="mv_type_occurred_idx",
            ),
            models.Index(
                fields=["product", "-occurred_at"], name="mv_product_time_idx"
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantity__gte=0), name="movement_qty_gte_0"
            )
        ]

    def __str__(self) -> str:
        return f"{self.get_movement_type_display()} {self.quantity} x {self.product.sku}"

    @property
    def signed_delta(self) -> int:
        if self.movement_type == self.MovementType.IN:
            return self.quantity
        if self.movement_type == self.MovementType.OUT:
            return -self.quantity
        return self.resulting_quantity - self.previous_quantity

    @property
    def total_value(self) -> Decimal:
        cost = self.unit_cost if self.unit_cost is not None else Decimal("0.00")
        return (Decimal(self.quantity) * cost).quantize(Decimal("0.01"))
