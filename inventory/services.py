"""Business logic for stock changes.

All inventory writes must go through :func:`record_stock_movement` so the
on-hand balance and the audit ledger stay consistent inside one transaction.
"""

from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from .models import Product, StockLevel, StockMovement, Warehouse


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
