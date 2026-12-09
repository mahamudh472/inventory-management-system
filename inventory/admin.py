from django.contrib import admin
from django.db.models import Sum

from .models import (
    Category,
    Memo,
    MemoItem,
    Product,
    StockLevel,
    StockMovement,
    Supplier,
    Warehouse,
)


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ["name", "product_count", "created_at"]
    search_fields = ["name"]

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_product_count=Sum("products"))

    @admin.display(description="Products", ordering="_product_count")
    def product_count(self, obj):
        return obj._product_count


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ["name", "contact_person", "email", "phone", "is_active"]
    list_filter = ["is_active"]
    search_fields = ["name", "contact_person", "email"]


@admin.register(Warehouse)
class WarehouseAdmin(admin.ModelAdmin):
    list_display = ["name", "code", "is_active", "created_at"]
    list_filter = ["is_active"]
    search_fields = ["name", "code"]


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = [
        "name",
        "sku",
        "category",
        "measure_type",
        "supplier",
        "stock_display",
        "reorder_level",
        "is_active",
    ]
    list_filter = ["category", "supplier", "measure_type", "is_active"]
    search_fields = ["name", "sku", "barcode"]
    list_select_related = ["category", "supplier"]

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .annotate(_stock_total=Sum("stock_levels__quantity"))
        )

    @admin.display(description="On hand", ordering="_stock_total")
    def stock_display(self, obj):
        return obj._stock_total or 0


class MemoItemInline(admin.TabularInline):
    model = MemoItem
    extra = 0
    can_delete = False
    readonly_fields = ["product", "measure_type", "quantity", "unit_price", "line_total"]

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Memo)
class MemoAdmin(admin.ModelAdmin):
    """Memos are immutable: stock has already moved for their line items."""

    list_display = [
        "number",
        "memo_date",
        "customer_name",
        "warehouse",
        "total",
        "created_by",
    ]
    list_filter = ["warehouse", "memo_date"]
    search_fields = ["number", "customer_name", "customer_phone"]
    date_hierarchy = "memo_date"
    list_select_related = ["warehouse", "created_by"]
    readonly_fields = [
        "number",
        "customer_name",
        "customer_phone",
        "customer_address",
        "warehouse",
        "memo_date",
        "note",
        "subtotal",
        "discount_amount",
        "total",
        "created_by",
        "created_at",
        "updated_at",
    ]
    inlines = [MemoItemInline]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(StockLevel)
class StockLevelAdmin(admin.ModelAdmin):
    """Read-only: balances are maintained by the stock movement service."""

    list_display = ["product", "warehouse", "quantity", "updated_at"]
    list_filter = ["warehouse"]
    search_fields = ["product__name", "product__sku"]
    list_select_related = ["product", "warehouse"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    """The movement ledger is immutable, even in the admin."""

    list_display = [
        "occurred_at",
        "product",
        "warehouse",
        "movement_type",
        "quantity",
        "resulting_quantity",
        "created_by",
    ]
    list_filter = ["movement_type", "warehouse"]
    search_fields = ["product__name", "product__sku", "reference", "note"]
    date_hierarchy = "occurred_at"
    list_select_related = ["product", "warehouse", "created_by"]
    readonly_fields = [
        "product",
        "warehouse",
        "movement_type",
        "quantity",
        "unit_cost",
        "previous_quantity",
        "resulting_quantity",
        "reference",
        "note",
        "occurred_at",
        "created_by",
        "created_at",
    ]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
