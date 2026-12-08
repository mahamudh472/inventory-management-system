"""Read-only reporting and dashboard aggregations."""

from datetime import timedelta
from decimal import Decimal

from django.db.models import (
    Count,
    DecimalField,
    ExpressionWrapper,
    F,
    IntegerField,
    Q,
    Sum,
    Value,
)
from django.db.models.functions import Coalesce, TruncDate
from django.utils import timezone

from .models import Category, Product, StockLevel, StockMovement, Supplier, Warehouse

MONEY_FIELD = DecimalField(max_digits=18, decimal_places=2)
ZERO_MONEY = Decimal("0.00")


def products_with_stock():
    """Active/inactive products annotated with total units on hand."""
    return Product.objects.select_related("category", "supplier").annotate(
        stock_on_hand=Coalesce(
            Sum("stock_levels__quantity"), Value(0), output_field=IntegerField()
        )
    )


def low_stock_products():
    """Active products at or below their reorder level, most urgent first."""
    return (
        products_with_stock()
        .filter(is_active=True, stock_on_hand__lte=F("reorder_level"))
        .order_by("stock_on_hand", "name")
    )


def out_of_stock_products():
    return low_stock_products().filter(stock_on_hand=0)


def inventory_summary() -> dict:
    active_products = Product.objects.filter(is_active=True)
    totals = StockLevel.objects.aggregate(
        units=Coalesce(Sum("quantity"), Value(0), output_field=IntegerField()),
        value=Coalesce(
            Sum(
                ExpressionWrapper(
                    F("quantity") * F("product__cost_price"),
                    output_field=MONEY_FIELD,
                )
            ),
            Value(ZERO_MONEY),
            output_field=MONEY_FIELD,
        ),
    )
    retail = StockLevel.objects.aggregate(
        value=Coalesce(
            Sum(
                ExpressionWrapper(
                    F("quantity") * F("product__unit_price"),
                    output_field=MONEY_FIELD,
                )
            ),
            Value(ZERO_MONEY),
            output_field=MONEY_FIELD,
        ),
    )
    low_qs = low_stock_products()
    return {
        "total_products": Product.objects.count(),
        "active_products": active_products.count(),
        "total_units": int(totals["units"] or 0),
        "stock_value": totals["value"] or ZERO_MONEY,
        "retail_value": retail["value"] or ZERO_MONEY,
        "low_stock_count": low_qs.count(),
        "out_of_stock_count": low_qs.filter(stock_on_hand=0).count(),
        "warehouse_count": Warehouse.objects.filter(is_active=True).count(),
        "supplier_count": Supplier.objects.filter(is_active=True).count(),
        "category_count": Category.objects.count(),
    }


def stock_value_by_category():
    return Category.objects.annotate(
        product_count=Count(
            "products", filter=Q(products__is_active=True), distinct=True
        ),
        stock_units=Coalesce(
            Sum("products__stock_levels__quantity"),
            Value(0),
            output_field=IntegerField(),
        ),
        stock_value=Coalesce(
            Sum(
                ExpressionWrapper(
                    F("products__stock_levels__quantity")
                    * F("products__cost_price"),
                    output_field=MONEY_FIELD,
                )
            ),
            Value(ZERO_MONEY),
            output_field=MONEY_FIELD,
        ),
    ).order_by("-stock_value", "name")


def stock_value_by_warehouse():
    return Warehouse.objects.annotate(
        product_count=Count(
            "stock_levels__product", filter=Q(stock_levels__quantity__gt=0), distinct=True
        ),
        stock_units=Coalesce(
            Sum("stock_levels__quantity"), Value(0), output_field=IntegerField()
        ),
        stock_value=Coalesce(
            Sum(
                ExpressionWrapper(
                    F("stock_levels__quantity")
                    * F("stock_levels__product__cost_price"),
                    output_field=MONEY_FIELD,
                )
            ),
            Value(ZERO_MONEY),
            output_field=MONEY_FIELD,
        ),
    ).order_by("-stock_value", "name")


def top_products_by_value(limit: int = 5):
    return (
        products_with_stock()
        .filter(is_active=True)
        .annotate(
            value_for_sort=ExpressionWrapper(
                F("stock_on_hand") * F("cost_price"), output_field=MONEY_FIELD
            )
        )
        .order_by("-value_for_sort", "name")[:limit]
    )


def recent_movements(limit: int = 10):
    return (
        StockMovement.objects.select_related(
            "product", "warehouse", "created_by"
        ).order_by("-occurred_at", "-id")[:limit]
    )


def movement_activity(days: int = 7) -> dict:
    """Daily stock-in and stock-out totals for the trailing ``days`` days."""
    days = max(1, min(days, 30))
    today = timezone.localdate()
    start = today - timedelta(days=days - 1)

    rows = (
        StockMovement.objects.filter(
            occurred_at__date__gte=start,
            occurred_at__date__lte=today,
            movement_type__in=[
                StockMovement.MovementType.IN,
                StockMovement.MovementType.OUT,
            ],
        )
        .annotate(day=TruncDate("occurred_at"))
        .values("day", "movement_type")
        .annotate(total=Sum("quantity"))
    )

    buckets = {
        start + timedelta(days=offset): {"in": 0, "out": 0}
        for offset in range(days)
    }
    for row in rows:
        bucket = buckets.get(row["day"])
        if bucket is None:
            continue
        key = "in" if row["movement_type"] == StockMovement.MovementType.IN else "out"
        bucket[key] += row["total"] or 0

    dates = list(buckets.keys())
    return {
        "labels": [day.strftime("%b %d") for day in dates],
        "stock_in": [buckets[day]["in"] for day in dates],
        "stock_out": [buckets[day]["out"] for day in dates],
    }


def movement_summary(days: int = 30) -> dict:
    since = timezone.now() - timedelta(days=days)
    rows = (
        StockMovement.objects.filter(occurred_at__gte=since)
        .values("movement_type")
        .annotate(
            entries=Count("id"),
            units=Sum("quantity"),
            value=Coalesce(
                Sum(
                    ExpressionWrapper(
                        F("quantity") * F("unit_cost"), output_field=MONEY_FIELD
                    )
                ),
                Value(ZERO_MONEY),
                output_field=MONEY_FIELD,
            ),
        )
    )
    summary = {
        "IN": {"entries": 0, "units": 0, "value": ZERO_MONEY},
        "OUT": {"entries": 0, "units": 0, "value": ZERO_MONEY},
        "ADJ": {"entries": 0, "units": 0, "value": ZERO_MONEY},
    }
    for row in rows:
        summary[row["movement_type"]] = {
            "entries": row["entries"],
            "units": row["units"] or 0,
            "value": row["value"] or ZERO_MONEY,
        }
    return summary


def dashboard_snapshot() -> dict:
    summary = inventory_summary()
    low_qs = low_stock_products()
    categories = list(stock_value_by_category())
    category_chart = {
        "labels": [c.name for c in categories if c.stock_value > 0],
        "values": [float(c.stock_value) for c in categories if c.stock_value > 0],
    }
    return {
        "summary": summary,
        "low_stock": list(low_qs[:8]),
        "low_stock_total": summary["low_stock_count"],
        "recent_movements": list(recent_movements(8)),
        "movement_chart": movement_activity(7),
        "category_chart": category_chart,
        "top_products": list(top_products_by_value(5)),
    }
