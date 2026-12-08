"""Filter sets for the REST API."""

from django.db.models import F, IntegerField, OuterRef, Subquery, Sum
from django.db.models.functions import Coalesce
from django_filters import rest_framework as filters

from .models import Product, StockLevel, StockMovement


class ProductFilter(filters.FilterSet):
    category = filters.NumberFilter(field_name="category_id")
    supplier = filters.NumberFilter(field_name="supplier_id")
    is_active = filters.BooleanFilter(field_name="is_active")
    low_stock = filters.BooleanFilter(method="filter_low_stock")
    out_of_stock = filters.BooleanFilter(method="filter_out_of_stock")
    max_price = filters.NumberFilter(field_name="unit_price", lookup_expr="lte")
    min_price = filters.NumberFilter(field_name="unit_price", lookup_expr="gte")

    class Meta:
        model = Product
        fields = ["category", "supplier", "is_active"]

    def _with_stock(self, queryset):
        stock = (
            StockLevel.objects.filter(product=OuterRef("pk"))
            .values("product")
            .annotate(total=Sum("quantity"))
            .values("total")
        )
        return queryset.annotate(
            filter_stock=Coalesce(
                Subquery(stock, output_field=IntegerField()),
                0,
                output_field=IntegerField(),
            )
        )

    def filter_low_stock(self, queryset, name, value):
        if value is None:
            return queryset
        queryset = self._with_stock(queryset)
        if value:
            return queryset.filter(filter_stock__lte=F("reorder_level"), is_active=True)
        return queryset.filter(filter_stock__gt=F("reorder_level"))

    def filter_out_of_stock(self, queryset, name, value):
        if value is None:
            return queryset
        queryset = self._with_stock(queryset)
        if value:
            return queryset.filter(filter_stock=0)
        return queryset.filter(filter_stock__gt=0)


class StockMovementFilter(filters.FilterSet):
    product = filters.NumberFilter(field_name="product_id")
    warehouse = filters.NumberFilter(field_name="warehouse_id")
    movement_type = filters.CharFilter(field_name="movement_type")
    date_from = filters.DateFilter(field_name="occurred_at", lookup_expr="date__gte")
    date_to = filters.DateFilter(field_name="occurred_at", lookup_expr="date__lte")
    created_by = filters.NumberFilter(field_name="created_by_id")

    class Meta:
        model = StockMovement
        fields = ["product", "warehouse", "movement_type", "date_from", "date_to"]


class StockLevelFilter(filters.FilterSet):
    product = filters.NumberFilter(field_name="product_id")
    warehouse = filters.NumberFilter(field_name="warehouse_id")
    in_stock = filters.BooleanFilter(method="filter_in_stock")

    class Meta:
        model = StockLevel
        fields = ["product", "warehouse"]

    def filter_in_stock(self, queryset, name, value):
        if value is None:
            return queryset
        if value:
            return queryset.filter(quantity__gt=0)
        return queryset.filter(quantity=0)
