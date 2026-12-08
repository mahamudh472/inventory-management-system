"""Django forms used by the server-rendered web interface."""

from datetime import timedelta

from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.utils import timezone

from .models import Category, Product, StockMovement, Supplier, Warehouse
from .services import stock_level_for


class BootstrapMixin:
    """Add sensible Bootstrap 5 classes to every widget."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                css = "form-check-input"
            elif isinstance(widget, forms.Select):
                css = "form-select"
            elif isinstance(widget, forms.Textarea):
                css = "form-control"
                widget.attrs.setdefault("rows", 3)
            else:
                css = "form-control"
            classes = widget.attrs.get("class", "")
            if css not in classes.split():
                widget.attrs["class"] = f"{classes} {css}".strip()


class LoginForm(BootstrapMixin, AuthenticationForm):
    username = forms.CharField(
        widget=forms.TextInput(attrs={"placeholder": "Username", "autofocus": True})
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={"placeholder": "Password"})
    )


class CategoryForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Category
        fields = ["name", "description"]


class SupplierForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Supplier
        fields = [
            "name",
            "contact_person",
            "email",
            "phone",
            "address",
            "is_active",
        ]


class WarehouseForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Warehouse
        fields = ["name", "code", "address", "is_active"]

    def clean_code(self):
        return self.cleaned_data["code"].strip().upper()


class ProductForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Product
        fields = [
            "sku",
            "name",
            "category",
            "supplier",
            "barcode",
            "description",
            "unit",
            "cost_price",
            "unit_price",
            "reorder_level",
            "is_active",
        ]

    def clean_sku(self):
        return self.cleaned_data["sku"].strip().upper()


class StockMovementForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = StockMovement
        fields = [
            "product",
            "warehouse",
            "movement_type",
            "quantity",
            "unit_cost",
            "occurred_at",
            "reference",
            "note",
        ]
        widgets = {
            "occurred_at": forms.DateTimeInput(
                attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"
            ),
            "note": forms.Textarea(attrs={"rows": 2}),
            "unit_cost": forms.NumberInput(attrs={"step": "0.01", "min": "0"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["occurred_at"].input_formats = [
            "%Y-%m-%dT%H:%M",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d %H:%M",
        ]
        if not self.is_bound and not self.initial.get("occurred_at"):
            self.initial["occurred_at"] = timezone.localtime().strftime(
                "%Y-%m-%dT%H:%M"
            )
        self.fields["unit_cost"].required = False
        self.fields["unit_cost"].help_text = (
            "Optional. Defaults to the product's cost price."
        )

    def clean(self):
        cleaned = super().clean()
        movement_type = cleaned.get("movement_type")
        quantity = cleaned.get("quantity")
        product = cleaned.get("product")
        warehouse = cleaned.get("warehouse")
        occurred_at = cleaned.get("occurred_at")

        if quantity is not None:
            if (
                movement_type
                in {
                    StockMovement.MovementType.IN,
                    StockMovement.MovementType.OUT,
                }
                and quantity <= 0
            ):
                self.add_error("quantity", "Quantity must be greater than zero.")
            if (
                movement_type == StockMovement.MovementType.OUT
                and product
                and warehouse
                and quantity > 0
            ):
                available = stock_level_for(product, warehouse)
                if quantity > available:
                    self.add_error(
                        "quantity",
                        f"Only {available} {product.unit} available in "
                        f"{warehouse.code}.",
                    )

        if occurred_at and occurred_at > timezone.now() + timedelta(hours=1):
            self.add_error("occurred_at", "The movement date cannot be in the future.")

        return cleaned
