"""Django forms used by the server-rendered web interface."""

from datetime import timedelta

from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.forms import inlineformset_factory
from django.utils import timezone

from .models import (
    Category,
    Memo,
    MemoItem,
    Product,
    StockMovement,
    Supplier,
    Warehouse,
)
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
            "measure_type",
            "cost_price",
            "unit_price",
            "reorder_level",
            "is_active",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["measure_type"].required = False

    def clean_measure_type(self):
        return (
            self.cleaned_data.get("measure_type")
            or Product.MeasureType.PIECES
        )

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


class MemoForm(BootstrapMixin, forms.ModelForm):
    """Customer and header details for a sales memo."""

    class Meta:
        model = Memo
        fields = [
            "customer_name",
            "customer_phone",
            "customer_address",
            "warehouse",
            "memo_date",
            "note",
        ]
        widgets = {
            "memo_date": forms.DateInput(attrs={"type": "date"}),
            "customer_address": forms.Textarea(attrs={"rows": 2}),
            "note": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["warehouse"].queryset = Warehouse.objects.filter(
            is_active=True
        ).order_by("name")
        self.fields["memo_date"].widget.attrs.setdefault(
            "max", timezone.localdate().isoformat()
        )

    def clean_memo_date(self):
        value = self.cleaned_data["memo_date"]
        if value > timezone.localdate():
            raise forms.ValidationError("The memo date cannot be in the future.")
        return value


class MemoItemForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = MemoItem
        fields = ["product", "measure_type", "quantity", "unit_price"]
        widgets = {
            "quantity": forms.NumberInput(
                attrs={"min": 1, "step": 1, "placeholder": "1"}
            ),
            "unit_price": forms.NumberInput(
                attrs={"min": 0, "step": "0.01", "placeholder": "0.00"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["product"].queryset = Product.objects.filter(
            is_active=True
        ).order_by("name")
        self.fields["product"].empty_label = "Select a product…"
        # The visible control is a type-ahead search box; the native select is
        # kept in sync by JavaScript and stays usable without it.
        self.fields["product"].widget.use_required_attribute = lambda initial: False
        self.fields["measure_type"].required = False
        self.fields["quantity"].min_value = 1
        self.fields["quantity"].widget.attrs["min"] = 1
        self.fields["unit_price"].help_text = "Defaults to the product retail price."

    def clean(self):
        cleaned = super().clean()
        product = cleaned.get("product")
        if product and not cleaned.get("measure_type"):
            cleaned["measure_type"] = product.measure_type
        return cleaned

    def has_changed(self):
        if not super().has_changed():
            return False
        # A measure-type default alone must not turn an empty extra row into
        # a "changed" row (which would surface required-field errors).
        return any(name != "measure_type" for name in self.changed_data)

    def clean_unit_price(self):
        price = self.cleaned_data["unit_price"]
        if price < 0:
            raise forms.ValidationError("Unit price cannot be negative.")
        return price


class BaseMemoItemFormSet(forms.BaseInlineFormSet):
    def clean(self):
        super().clean()
        seen = set()
        selected = 0
        for form in self.forms:
            if not form.cleaned_data or form.cleaned_data.get("DELETE"):
                continue
            product = form.cleaned_data.get("product")
            if not product:
                continue
            selected += 1
            if product.pk in seen:
                form.add_error("product", "This product is already on the memo.")
            seen.add(product.pk)
        if selected == 0 and not any(self.errors):
            raise forms.ValidationError("Add at least one product to the memo.")


MemoItemFormSet = inlineformset_factory(
    Memo,
    MemoItem,
    form=MemoItemForm,
    formset=BaseMemoItemFormSet,
    extra=1,
    can_delete=True,
)
