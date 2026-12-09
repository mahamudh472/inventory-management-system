"""Business logic for stock changes.

All inventory writes must go through :func:`record_stock_movement` so the
on-hand balance and the audit ledger stay consistent inside one transaction.
"""

from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from .models import Memo, MemoItem, Product, StockLevel, StockMovement, Warehouse


def _coerce_quantity(quantity) -> int:
    if isinstance(quantity, bool):
        raise ValidationError("Quantity must be a whole number.")
    try:
        value = int(quantity)
    except (TypeError, ValueError):
        raise ValidationError("Quantity must be a whole number.") from None
    if value != Decimal(str(quantity)):
        raise ValidationError("Quantity must be a whole number.")
    return value


@transaction.atomic
def record_stock_movement(
    *,
    product: Product,
    warehouse: Warehouse,
    movement_type: str,
    quantity,
    unit_cost=None,
    reference: str = "",
    note: str = "",
    occurred_at=None,
    user=None,
) -> StockMovement:
    """Apply a stock movement atomically and return the ledger entry.

    Raises ``django.core.exceptions.ValidationError`` for domain rule
    violations (negative/zero quantities, unknown types, insufficient stock).
    """
    if movement_type not in StockMovement.MovementType.values:
        raise ValidationError("Unknown movement type.")

    qty = _coerce_quantity(quantity)

    if qty < 0:
        raise ValidationError("Quantity cannot be negative.")
    if movement_type != StockMovement.MovementType.ADJUSTMENT and qty == 0:
        raise ValidationError("Quantity must be greater than zero for stock in/out.")

    if unit_cost is None or unit_cost == "":
        movement_cost = product.cost_price
    else:
        try:
            movement_cost = Decimal(str(unit_cost)).quantize(Decimal("0.01"))
        except (InvalidOperation, TypeError, ValueError):
            raise ValidationError("Unit cost must be a valid amount.") from None
        if movement_cost < 0:
            raise ValidationError("Unit cost cannot be negative.")

    level, _ = StockLevel.objects.select_for_update().get_or_create(
        product=product, warehouse=warehouse, defaults={"quantity": 0}
    )
    previous = level.quantity

    if movement_type == StockMovement.MovementType.IN:
        resulting = previous + qty
    elif movement_type == StockMovement.MovementType.OUT:
        if qty > previous:
            raise ValidationError(
                f"Insufficient stock in {warehouse.code}: "
                f"{previous} {product.unit} available, {qty} requested."
            )
        resulting = previous - qty
    else:  # ADJUSTMENT: `quantity` is the counted on-hand total.
        resulting = qty

    level.quantity = resulting
    level.save(update_fields=["quantity", "updated_at"])

    return StockMovement.objects.create(
        product=product,
        warehouse=warehouse,
        movement_type=movement_type,
        quantity=qty,
        unit_cost=movement_cost,
        previous_quantity=previous,
        resulting_quantity=resulting,
        reference=reference.strip(),
        note=note.strip(),
        occurred_at=occurred_at or timezone.now(),
        created_by=user if getattr(user, "is_authenticated", False) else None,
    )


def stock_level_for(product: Product, warehouse: Warehouse) -> int:
    level = StockLevel.objects.filter(product=product, warehouse=warehouse).first()
    return level.quantity if level else 0


def _coerce_money(value, label: str) -> Decimal:
    if value is None or value == "":
        value = 0
    try:
        amount = Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError(f"{label} must be a valid amount.") from None
    if amount < 0:
        raise ValidationError(f"{label} cannot be negative.")
    return amount


def _next_memo_number(memo_date) -> str:
    prefix = f"MEMO-{memo_date.year}-"
    last = (
        Memo.objects.filter(number__startswith=prefix)
        .order_by("-number")
        .values_list("number", flat=True)
        .first()
    )
    if last:
        try:
            sequence = int(last.rsplit("-", 1)[1]) + 1
        except (IndexError, ValueError):
            sequence = Memo.objects.filter(number__startswith=prefix).count() + 1
    else:
        sequence = 1
    return f"{prefix}{sequence:04d}"


@transaction.atomic
def record_memo(
    *,
    customer_name: str,
    warehouse: Warehouse,
    items,
    memo_date=None,
    customer_phone: str = "",
    customer_address: str = "",
    note: str = "",
    discount_amount=0,
    user=None,
) -> Memo:
    """Create a sales memo and deduct stock for every line item atomically.

    ``items`` is an iterable of mappings with ``product``, ``quantity`` and
    ``unit_price`` keys, plus an optional ``measure_type`` (it defaults to the
    product's measure type). If any line has insufficient stock the whole memo,
    including earlier stock movements, is rolled back.
    """
    customer_name = (customer_name or "").strip()
    if not customer_name:
        raise ValidationError("Customer name is required.")

    entries = list(items or [])
    if not entries:
        raise ValidationError("Add at least one product to the memo.")

    memo_date = memo_date or timezone.localdate()
    if memo_date > timezone.localdate():
        raise ValidationError("The memo date cannot be in the future.")

    discount = _coerce_money(discount_amount, "Discount")
    number = _next_memo_number(memo_date)

    memo = Memo.objects.create(
        number=number,
        customer_name=customer_name,
        customer_phone=(customer_phone or "").strip(),
        customer_address=(customer_address or "").strip(),
        warehouse=warehouse,
        memo_date=memo_date,
        note=(note or "").strip(),
        created_by=user if getattr(user, "is_authenticated", False) else None,
    )

    subtotal = Decimal("0.00")
    occurred_at = timezone.now()

    for entry in entries:
        product = entry["product"]
        quantity = _coerce_quantity(entry["quantity"])
        unit_price = _coerce_money(entry["unit_price"], "Unit price")
        measure_type = entry.get("measure_type") or product.measure_type
        if measure_type not in Product.MeasureType.values:
            raise ValidationError(
                f"Invalid measure type for {product.name}: {measure_type}."
            )

        if quantity <= 0:
            raise ValidationError(
                f"Quantity for {product.name} must be at least 1."
            )

        line_total = (unit_price * quantity).quantize(Decimal("0.01"))
        try:
            record_stock_movement(
                product=product,
                warehouse=warehouse,
                movement_type=StockMovement.MovementType.OUT,
                quantity=quantity,
                unit_cost=product.cost_price,
                reference=number,
                note=f"Memo {number} for {customer_name}",
                occurred_at=occurred_at,
                user=user,
            )
        except ValidationError as exc:
            raise ValidationError(
                f"{product.name} ({product.sku}): {exc.messages[0]}"
            ) from exc

        MemoItem.objects.create(
            memo=memo,
            product=product,
            measure_type=measure_type,
            quantity=quantity,
            unit_price=unit_price,
            line_total=line_total,
        )
        subtotal += line_total

    if discount > subtotal:
        raise ValidationError("Discount cannot exceed the memo subtotal.")

    memo.subtotal = subtotal
    memo.discount_amount = discount
    memo.total = subtotal - discount
    memo.save(update_fields=["subtotal", "discount_amount", "total", "updated_at"])
    return memo
