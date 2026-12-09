"""Server-rendered web interface for StockPilot."""

import csv
from datetime import date
from functools import wraps

from django.contrib import messages
from django.contrib.auth.views import LoginView, redirect_to_login
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.paginator import Paginator
from django.db.models import Count, F, ProtectedError, Q, Sum
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import analytics
from .forms import (
    CategoryForm,
    LoginForm,
    MemoForm,
    MemoItemFormSet,
    ProductForm,
    StockMovementForm,
    SupplierForm,
    WarehouseForm,
)
from .models import (
    Category,
    Memo,
    Product,
    StockMovement,
    Supplier,
    Warehouse,
)
from .services import record_memo, record_stock_movement


def staff_required(view_func):
    """Require login *and* staff status without redirect loops."""

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not request.user.is_staff:
            return HttpResponseForbidden(
                "Your account does not have staff access to the inventory workspace."
            )
        return view_func(request, *args, **kwargs)

    return _wrapped


def _paginate(request, queryset, per_page):
    return Paginator(queryset, per_page).get_page(request.GET.get("page"))


def _parse_date(value):
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


class AppLoginView(LoginView):
    template_name = "inventory/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        messages.success(self.request, f"Welcome back, {form.get_user().username}.")
        return super().form_valid(form)


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------
@staff_required
def dashboard(request):
    snapshot = analytics.dashboard_snapshot()
    return render(
        request,
        "inventory/dashboard.html",
        {
            **snapshot,
            "active_nav": "dashboard",
            "page_title": "Dashboard",
            "page_subtitle": "Inventory health at a glance",
        },
    )


# ---------------------------------------------------------------------------
# Products
# ---------------------------------------------------------------------------
@staff_required
def product_list(request):
    products = analytics.products_with_stock()

    q = request.GET.get("q", "").strip()
    category = request.GET.get("category", "").strip()
    supplier = request.GET.get("supplier", "").strip()
    status = request.GET.get("status", "").strip()

    if q:
        products = products.filter(
            Q(name__icontains=q)
            | Q(sku__icontains=q)
            | Q(barcode__icontains=q)
            | Q(description__icontains=q)
        )
    if category.isdigit():
        products = products.filter(category_id=int(category))
    if supplier.isdigit():
        products = products.filter(supplier_id=int(supplier))

    if status == "low":
        products = products.filter(is_active=True, stock_on_hand__lte=F("reorder_level"))
    elif status == "out":
        products = products.filter(is_active=True, stock_on_hand=0)
    elif status == "inactive":
        products = products.filter(is_active=False)
    elif status == "active":
        products = products.filter(is_active=True)

    sort = request.GET.get("sort", "name")
    allowed_sorts = {
        "name": "name",
        "-name": "-name",
        "stock": "stock_on_hand",
        "-stock": "-stock_on_hand",
        "value": "-stock_on_hand",
        "newest": "-created_at",
        "sku": "sku",
    }
    products = products.order_by(allowed_sorts.get(sort, "name"), "id")

    page_obj = _paginate(request, products, 12)

    return render(
        request,
        "inventory/product_list.html",
        {
            "page_obj": page_obj,
            "products": page_obj.object_list,
            "categories": Category.objects.all(),
            "suppliers": Supplier.objects.all(),
            "filters": {
                "q": q,
                "category": category,
                "supplier": supplier,
                "status": status,
                "sort": sort,
            },
            "active_nav": "products",
            "page_title": "Products",
            "page_subtitle": f"{page_obj.paginator.count} product"
            f"{'' if page_obj.paginator.count == 1 else 's'} in the catalogue",
        },
    )


@staff_required
def product_detail(request, pk):
    product = get_object_or_404(
        analytics.products_with_stock().prefetch_related("stock_levels__warehouse"),
        pk=pk,
    )
    levels = product.stock_levels.all()
    movements = product.movements.select_related("warehouse", "created_by")[:25]
    return render(
        request,
        "inventory/product_detail.html",
        {
            "product": product,
            "levels": levels,
            "movements": movements,
            "active_nav": "products",
            "page_title": product.name,
            "page_subtitle": f"SKU {product.sku}",
        },
    )


@staff_required
def product_create(request):
    form = ProductForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        product = form.save()
        messages.success(request, f"Product “{product.name}” was created.")
        return redirect("inventory:product_detail", pk=product.pk)
    return render(
        request,
        "inventory/product_form.html",
        {
            "form": form,
            "is_edit": False,
            "active_nav": "products",
            "page_title": "Add product",
            "page_subtitle": "Create a new catalogue item",
        },
    )


@staff_required
def product_update(request, pk):
    product = get_object_or_404(Product, pk=pk)
    form = ProductForm(request.POST or None, instance=product)
    if request.method == "POST" and form.is_valid():
        product = form.save()
        messages.success(request, f"Product “{product.name}” was updated.")
        return redirect("inventory:product_detail", pk=product.pk)
    return render(
        request,
        "inventory/product_form.html",
        {
            "form": form,
            "product": product,
            "is_edit": True,
            "active_nav": "products",
            "page_title": f"Edit {product.name}",
            "page_subtitle": f"SKU {product.sku}",
        },
    )


@require_POST
@staff_required
def product_delete(request, pk):
    product = get_object_or_404(Product, pk=pk)
    try:
        product.delete()
    except ProtectedError:
        messages.error(
            request,
            "This product cannot be deleted because stock or movement history "
            "references it. Deactivate it instead.",
        )
        return redirect("inventory:product_detail", pk=product.pk)
    messages.success(request, f"Product “{product.name}” was deleted.")
    return redirect("inventory:product_list")


# ---------------------------------------------------------------------------
# Stock movements
# ---------------------------------------------------------------------------
@staff_required
def movement_list(request):
    movements = StockMovement.objects.select_related(
        "product", "warehouse", "created_by"
    )

    q = request.GET.get("q", "").strip()
    product = request.GET.get("product", "").strip()
    warehouse = request.GET.get("warehouse", "").strip()
    movement_type = request.GET.get("type", "").strip()
    date_from = _parse_date(request.GET.get("date_from"))
    date_to = _parse_date(request.GET.get("date_to"))

    if q:
        movements = movements.filter(
            Q(product__name__icontains=q)
            | Q(product__sku__icontains=q)
            | Q(reference__icontains=q)
            | Q(note__icontains=q)
        )
    if product.isdigit():
        movements = movements.filter(product_id=int(product))
    if warehouse.isdigit():
        movements = movements.filter(warehouse_id=int(warehouse))
    if movement_type in StockMovement.MovementType.values:
        movements = movements.filter(movement_type=movement_type)
    if date_from:
        movements = movements.filter(occurred_at__date__gte=date_from)
    if date_to:
        movements = movements.filter(occurred_at__date__lte=date_to)

    page_obj = _paginate(request, movements, 25)

    return render(
        request,
        "inventory/movement_list.html",
        {
            "page_obj": page_obj,
            "movements": page_obj.object_list,
            "products": Product.objects.only("id", "name", "sku").order_by("name"),
            "warehouses": Warehouse.objects.all(),
            "movement_types": StockMovement.MovementType.choices,
            "filters": {
                "q": q,
                "product": product,
                "warehouse": warehouse,
                "type": movement_type,
                "date_from": request.GET.get("date_from", ""),
                "date_to": request.GET.get("date_to", ""),
            },
            "has_filters": any(
                [q, product, warehouse, movement_type, date_from, date_to]
            ),
            "active_nav": "movements",
            "page_title": "Stock movements",
            "page_subtitle": "Immutable audit trail of every inventory change",
        },
    )


@staff_required
def movement_create(request):
    initial = {}
    product_id = request.GET.get("product", "")
    if product_id.isdigit() and Product.objects.filter(pk=product_id).exists():
        initial["product"] = int(product_id)
    warehouse_id = request.GET.get("warehouse", "")
    if warehouse_id.isdigit() and Warehouse.objects.filter(pk=warehouse_id).exists():
        initial["warehouse"] = int(warehouse_id)
    requested_type = request.GET.get("type", "")
    if requested_type in StockMovement.MovementType.values:
        initial["movement_type"] = requested_type
    else:
        initial["movement_type"] = StockMovement.MovementType.IN

    next_target = request.GET.get("next", "")
    form = StockMovementForm(request.POST or None, initial=initial)
    if request.method == "POST":
        next_target = request.POST.get("next", "")
        if form.is_valid():
            data = form.cleaned_data
            try:
                movement = record_stock_movement(
                    product=data["product"],
                    warehouse=data["warehouse"],
                    movement_type=data["movement_type"],
                    quantity=data["quantity"],
                    unit_cost=data.get("unit_cost"),
                    reference=data.get("reference", ""),
                    note=data.get("note", ""),
                    occurred_at=data.get("occurred_at"),
                    user=request.user,
                )
            except DjangoValidationError as exc:
                for message in exc.messages:
                    form.add_error(None, message)
            else:
                messages.success(
                    request,
                    f"Recorded {movement.get_movement_type_display().lower()} of "
                    f"{movement.quantity} {movement.product.unit} for "
                    f"{movement.product.name} at {movement.warehouse.code}.",
                )
                if next_target == "product":
                    return redirect(
                        "inventory:product_detail", pk=movement.product_id
                    )
                return redirect("inventory:movement_list")

    return render(
        request,
        "inventory/movement_form.html",
        {
            "form": form,
            "next": next_target if next_target == "product" else "",
            "active_nav": "movements",
            "page_title": "Record movement",
            "page_subtitle": "Receive, ship or adjust stock",
        },
    )


# ---------------------------------------------------------------------------
# Sales memos
# ---------------------------------------------------------------------------
@staff_required
def memo_list(request):
    memos = (
        Memo.objects.select_related("warehouse", "created_by")
        .annotate(units_total=Sum("items__quantity"), line_count=Count("items"))
        .order_by("-memo_date", "-id")
    )

    q = request.GET.get("q", "").strip()
    if q:
        memos = memos.filter(
            Q(number__icontains=q)
            | Q(customer_name__icontains=q)
            | Q(customer_phone__icontains=q)
            | Q(note__icontains=q)
        )

    page_obj = _paginate(request, memos, 20)

    return render(
        request,
        "inventory/memo_list.html",
        {
            "page_obj": page_obj,
            "memos": page_obj.object_list,
            "filters": {"q": q},
            "has_filters": bool(q),
            "active_nav": "memos",
            "page_title": "Memos",
            "page_subtitle": "Customer sales memos and stock issues",
        },
    )


@staff_required
def memo_create(request):
    initial = {"memo_date": timezone.localdate()}
    warehouse_id = request.GET.get("warehouse", "")
    if warehouse_id.isdigit() and Warehouse.objects.filter(
        pk=warehouse_id, is_active=True
    ).exists():
        initial["warehouse"] = int(warehouse_id)

    form = MemoForm(request.POST or None, initial=initial)
    formset = MemoItemFormSet(
        request.POST or None, instance=Memo(), prefix="items"
    )

    if request.method == "POST" and form.is_valid() and formset.is_valid():
        items = []
        for item_form in formset.forms:
            data = item_form.cleaned_data
            if not data or data.get("DELETE"):
                continue
            product = data.get("product")
            if not product:
                continue
            items.append(
                {
                    "product": product,
                    "measure_type": data.get("measure_type"),
                    "quantity": data["quantity"],
                    "unit_price": data["unit_price"],
                }
            )

        try:
            memo = record_memo(
                customer_name=form.cleaned_data["customer_name"],
                customer_phone=form.cleaned_data["customer_phone"],
                customer_address=form.cleaned_data["customer_address"],
                warehouse=form.cleaned_data["warehouse"],
                memo_date=form.cleaned_data["memo_date"],
                note=form.cleaned_data["note"],
                items=items,
                user=request.user,
            )
        except DjangoValidationError as exc:
            for message in exc.messages:
                form.add_error(None, message)
        else:
            messages.success(
                request,
                f"Memo {memo.number} for {memo.customer_name} was created. "
                f"Stock was deducted from {memo.warehouse.code}.",
            )
            return redirect("inventory:memo_detail", pk=memo.pk)

    products = list(Product.objects.filter(is_active=True).order_by("name"))
    return render(
        request,
        "inventory/memo_form.html",
        {
            "form": form,
            "formset": formset,
            "price_map": {str(product.pk): str(product.unit_price) for product in products},
            "unit_map": {str(product.pk): product.unit for product in products},
            "measure_map": {
                str(product.pk): product.measure_type for product in products
            },
            "product_map": {
                str(product.pk): {
                    "name": product.name,
                    "sku": product.sku,
                    "price": str(product.unit_price),
                    "unit": product.unit,
                    "measure_type": product.measure_type,
                    "measure_label": product.get_measure_type_display(),
                }
                for product in products
            },
            "product_count": len(products),
            "active_nav": "memos",
            "page_title": "New memo",
            "page_subtitle": "Issue stock to a customer and print the memo",
        },
    )


@staff_required
def memo_detail(request, pk):
    memo = get_object_or_404(
        Memo.objects.select_related("warehouse", "created_by").prefetch_related(
            "items__product"
        ),
        pk=pk,
    )
    return render(
        request,
        "inventory/memo_detail.html",
        {
            "memo": memo,
            "active_nav": "memos",
            "page_title": memo.number,
            "page_subtitle": f"Memo for {memo.customer_name}",
        },
    )


# ---------------------------------------------------------------------------
# Low stock and reports
# ---------------------------------------------------------------------------
@staff_required
def low_stock(request):
    products = analytics.low_stock_products()
    page_obj = _paginate(request, products, 20)
    return render(
        request,
        "inventory/low_stock.html",
        {
            "page_obj": page_obj,
            "products": page_obj.object_list,
            "summary": analytics.inventory_summary(),
            "active_nav": "low_stock",
            "page_title": "Low stock",
            "page_subtitle": "Items at or below their reorder level",
        },
    )


@staff_required
def reports(request):
    summary = analytics.inventory_summary()
    categories = analytics.stock_value_by_category()
    warehouses = analytics.stock_value_by_warehouse()
    top_products = analytics.top_products_by_value(8)
    movements_30 = analytics.movement_summary(30)
    return render(
        request,
        "inventory/reports.html",
        {
            "summary": summary,
            "categories": categories,
            "warehouses": warehouses,
            "top_products": top_products,
            "movements_30": movements_30,
            "active_nav": "reports",
            "page_title": "Reports",
            "page_subtitle": "Valuation and movement insights",
        },
    )


@staff_required
def export_movements_csv(request):
    movements = StockMovement.objects.select_related(
        "product", "warehouse", "created_by"
    ).order_by("-occurred_at", "-id")
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = (
        f'attachment; filename="stock-movements-{timezone.localdate():%Y%m%d}.csv"'
    )
    writer = csv.writer(response)
    writer.writerow(
        [
            "Occurred at",
            "SKU",
            "Product",
            "Warehouse",
            "Type",
            "Quantity",
            "Unit cost",
            "Total value",
            "Previous qty",
            "Resulting qty",
            "Reference",
            "Note",
            "Recorded by",
        ]
    )
    for movement in movements:
        writer.writerow(
            [
                timezone.localtime(movement.occurred_at).strftime(
                    "%Y-%m-%d %H:%M:%S"
                ),
                movement.product.sku,
                movement.product.name,
                movement.warehouse.name,
                movement.get_movement_type_display(),
                movement.quantity,
                movement.unit_cost if movement.unit_cost is not None else "",
                movement.total_value,
                movement.previous_quantity,
                movement.resulting_quantity,
                movement.reference,
                movement.note,
                movement.created_by.username if movement.created_by else "",
            ]
        )
    return response


# ---------------------------------------------------------------------------
# Categories, suppliers and warehouses
# ---------------------------------------------------------------------------
@staff_required
def category_list(request):
    categories = Category.objects.annotate(product_count=Count("products")).order_by(
        "name"
    )
    return render(
        request,
        "inventory/category_list.html",
        {
            "categories": categories,
            "active_nav": "categories",
            "page_title": "Categories",
            "page_subtitle": "Group products for reporting",
        },
    )


@staff_required
def category_create(request):
    form = CategoryForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        category = form.save()
        messages.success(request, f"Category “{category.name}” was created.")
        return redirect("inventory:category_list")
    return render(
        request,
        "inventory/category_form.html",
        {
            "form": form,
            "is_edit": False,
            "active_nav": "categories",
            "page_title": "Add category",
            "page_subtitle": "Create a product category",
        },
    )


@staff_required
def category_update(request, pk):
    category = get_object_or_404(Category, pk=pk)
    form = CategoryForm(request.POST or None, instance=category)
    if request.method == "POST" and form.is_valid():
        category = form.save()
        messages.success(request, f"Category “{category.name}” was updated.")
        return redirect("inventory:category_list")
    return render(
        request,
        "inventory/category_form.html",
        {
            "form": form,
            "category": category,
            "is_edit": True,
            "active_nav": "categories",
            "page_title": f"Edit {category.name}",
            "page_subtitle": "Update category details",
        },
    )


@require_POST
@staff_required
def category_delete(request, pk):
    category = get_object_or_404(Category, pk=pk)
    try:
        category.delete()
    except ProtectedError:
        messages.error(
            request,
            "This category still has products. Move or delete those products first.",
        )
        return redirect("inventory:category_list")
    messages.success(request, f"Category “{category.name}” was deleted.")
    return redirect("inventory:category_list")


@staff_required
def supplier_list(request):
    suppliers = Supplier.objects.annotate(product_count=Count("products")).order_by(
        "name"
    )
    return render(
        request,
        "inventory/supplier_list.html",
        {
            "suppliers": suppliers,
            "active_nav": "suppliers",
            "page_title": "Suppliers",
            "page_subtitle": "Vendors that supply your products",
        },
    )


@staff_required
def supplier_create(request):
    form = SupplierForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        supplier = form.save()
        messages.success(request, f"Supplier “{supplier.name}” was created.")
        return redirect("inventory:supplier_list")
    return render(
        request,
        "inventory/supplier_form.html",
        {
            "form": form,
            "is_edit": False,
            "active_nav": "suppliers",
            "page_title": "Add supplier",
            "page_subtitle": "Create a vendor record",
        },
    )


@staff_required
def supplier_update(request, pk):
    supplier = get_object_or_404(Supplier, pk=pk)
    form = SupplierForm(request.POST or None, instance=supplier)
    if request.method == "POST" and form.is_valid():
        supplier = form.save()
        messages.success(request, f"Supplier “{supplier.name}” was updated.")
        return redirect("inventory:supplier_list")
    return render(
        request,
        "inventory/supplier_form.html",
        {
            "form": form,
            "supplier": supplier,
            "is_edit": True,
            "active_nav": "suppliers",
            "page_title": f"Edit {supplier.name}",
            "page_subtitle": "Update supplier details",
        },
    )


@require_POST
@staff_required
def supplier_delete(request, pk):
    supplier = get_object_or_404(Supplier, pk=pk)
    supplier.delete()
    messages.success(request, f"Supplier “{supplier.name}” was deleted.")
    return redirect("inventory:supplier_list")


@staff_required
def warehouse_list(request):
    warehouses = analytics.stock_value_by_warehouse()
    return render(
        request,
        "inventory/warehouse_list.html",
        {
            "warehouses": warehouses,
            "active_nav": "warehouses",
            "page_title": "Warehouses",
            "page_subtitle": "Locations holding stock",
        },
    )


@staff_required
def warehouse_create(request):
    form = WarehouseForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        warehouse = form.save()
        messages.success(request, f"Warehouse “{warehouse.name}” was created.")
        return redirect("inventory:warehouse_list")
    return render(
        request,
        "inventory/warehouse_form.html",
        {
            "form": form,
            "is_edit": False,
            "active_nav": "warehouses",
            "page_title": "Add warehouse",
            "page_subtitle": "Create a stock location",
        },
    )


@staff_required
def warehouse_update(request, pk):
    warehouse = get_object_or_404(Warehouse, pk=pk)
    form = WarehouseForm(request.POST or None, instance=warehouse)
    if request.method == "POST" and form.is_valid():
        warehouse = form.save()
        messages.success(request, f"Warehouse “{warehouse.name}” was updated.")
        return redirect("inventory:warehouse_list")
    return render(
        request,
        "inventory/warehouse_form.html",
        {
            "form": form,
            "warehouse": warehouse,
            "is_edit": True,
            "active_nav": "warehouses",
            "page_title": f"Edit {warehouse.name}",
            "page_subtitle": "Update warehouse details",
        },
    )


@require_POST
@staff_required
def warehouse_delete(request, pk):
    warehouse = get_object_or_404(Warehouse, pk=pk)
    try:
        warehouse.delete()
    except ProtectedError:
        messages.error(
            request,
            "This warehouse still has stock or movement history and cannot be "
            "deleted. Deactivate it instead.",
        )
        return redirect("inventory:warehouse_list")
    messages.success(request, f"Warehouse “{warehouse.name}” was deleted.")
    return redirect("inventory:warehouse_list")
