"""Serializers for the StockPilot REST API."""

from datetime import timedelta

from django.contrib.auth import authenticate
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Sum
from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from rest_framework.authtoken.models import Token

from .models import (
    Category,
    Product,
    StockLevel,
    StockMovement,
    Supplier,
    Warehouse,
)
from .services import record_stock_movement


class CategorySerializer(serializers.ModelSerializer):
    product_count = serializers.SerializerMethodField()

    class Meta:
        model = Category
        fields = [
            "id",
            "name",
            "description",
            "product_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]

    def get_product_count(self, obj) -> int:
        annotated = getattr(obj, "product_count", None)
        return annotated if annotated is not None else obj.products.count()


class SupplierSerializer(serializers.ModelSerializer):
    product_count = serializers.SerializerMethodField()

    class Meta:
        model = Supplier
        fields = [
            "id",
            "name",
            "contact_person",
            "email",
            "phone",
            "address",
            "is_active",
            "product_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]

    def get_product_count(self, obj) -> int:
        annotated = getattr(obj, "product_count", None)
        return annotated if annotated is not None else obj.products.count()


class WarehouseSerializer(serializers.ModelSerializer):
    product_count = serializers.SerializerMethodField()
    stock_units = serializers.SerializerMethodField()

    class Meta:
        model = Warehouse
        fields = [
            "id",
            "name",
            "code",
            "address",
            "is_active",
            "product_count",
            "stock_units",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]

    def get_product_count(self, obj) -> int:
        annotated = getattr(obj, "product_count", None)
        if annotated is not None:
            return annotated
        return obj.stock_levels.filter(quantity__gt=0).values("product").distinct().count()

    def get_stock_units(self, obj) -> int:
        annotated = getattr(obj, "stock_units", None)
        if annotated is not None:
            return int(annotated)
        return int(obj.stock_levels.aggregate(total=Sum("quantity"))["total"] or 0)


class StockLevelSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    warehouse_name = serializers.CharField(source="warehouse.name", read_only=True)
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)

    class Meta:
        model = StockLevel
        fields = [
            "id",
            "product",
            "product_name",
            "product_sku",
            "warehouse",
            "warehouse_name",
            "warehouse_code",
            "quantity",
            "updated_at",
        ]
        read_only_fields = fields


class ProductSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)
    supplier_name = serializers.CharField(
        source="supplier.name", read_only=True, allow_null=True
    )
    stock_on_hand = serializers.SerializerMethodField()
    is_low_stock = serializers.BooleanField(read_only=True)
    stock_value = serializers.DecimalField(
        max_digits=18, decimal_places=2, read_only=True
    )

    class Meta:
        model = Product
        fields = [
            "id",
            "sku",
            "name",
            "description",
            "category",
            "category_name",
            "supplier",
            "supplier_name",
            "barcode",
            "unit",
            "measure_type",
            "cost_price",
            "unit_price",
            "reorder_level",
            "is_active",
            "stock_on_hand",
            "is_low_stock",
            "stock_value",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]

    def get_stock_on_hand(self, obj) -> int:
        return obj.total_stock

    def validate_sku(self, value: str) -> str:
        return value.strip().upper()


class ProductDetailSerializer(ProductSerializer):
    stock_levels = serializers.SerializerMethodField()

    class Meta(ProductSerializer.Meta):
        fields = ProductSerializer.Meta.fields + ["stock_levels"]

    @extend_schema_field(StockLevelSerializer(many=True))
    def get_stock_levels(self, obj):
        levels = obj.stock_levels.select_related("warehouse").all()
        return StockLevelSerializer(levels, many=True).data


class StockMovementSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    warehouse_name = serializers.CharField(source="warehouse.name", read_only=True)
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    movement_type_display = serializers.CharField(
        source="get_movement_type_display", read_only=True
    )
    created_by_username = serializers.CharField(
        source="created_by.username", read_only=True, allow_null=True, default=None
    )
    signed_quantity = serializers.IntegerField(read_only=True)
    total_value = serializers.DecimalField(
        max_digits=18, decimal_places=2, read_only=True
    )

    class Meta:
        model = StockMovement
        fields = [
            "id",
            "product",
            "product_name",
            "product_sku",
            "warehouse",
            "warehouse_name",
            "warehouse_code",
            "movement_type",
            "movement_type_display",
            "quantity",
            "signed_quantity",
            "unit_cost",
            "total_value",
            "previous_quantity",
            "resulting_quantity",
            "reference",
            "note",
            "occurred_at",
            "created_by",
            "created_by_username",
            "created_at",
        ]
        read_only_fields = fields


class StockMovementCreateSerializer(serializers.ModelSerializer):
    quantity = serializers.IntegerField(min_value=0)

    class Meta:
        model = StockMovement
        fields = [
            "product",
            "warehouse",
            "movement_type",
            "quantity",
            "unit_cost",
            "reference",
            "note",
            "occurred_at",
        ]
        extra_kwargs = {
            "unit_cost": {"required": False, "allow_null": True, "min_value": 0},
            "occurred_at": {"required": False},
            "reference": {"required": False},
            "note": {"required": False},
        }

    def validate(self, attrs):
        movement_type = attrs.get("movement_type")
        quantity = attrs.get("quantity")
        if (
            movement_type
            in {StockMovement.MovementType.IN, StockMovement.MovementType.OUT}
            and quantity == 0
        ):
            raise serializers.ValidationError(
                {"quantity": "Quantity must be greater than zero for stock in/out."}
            )
        occurred_at = attrs.get("occurred_at")
        if occurred_at and occurred_at > timezone.now() + timedelta(hours=1):
            raise serializers.ValidationError(
                {"occurred_at": "The movement date cannot be in the future."}
            )
        return attrs

    def _record(self, product, validated_data):
        data = {key: value for key, value in validated_data.items() if key != "product"}
        user = self.context["request"].user
        try:
            return record_stock_movement(product=product, user=user, **data)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc

    def create(self, validated_data):
        return self._record(validated_data["product"], validated_data)


class StockAdjustmentSerializer(StockMovementCreateSerializer):
    """Used by ``POST /api/products/{id}/adjust-stock/`` (product from URL)."""

    class Meta(StockMovementCreateSerializer.Meta):
        fields = [
            "warehouse",
            "movement_type",
            "quantity",
            "unit_cost",
            "reference",
            "note",
            "occurred_at",
        ]
        extra_kwargs = StockMovementCreateSerializer.Meta.extra_kwargs

    def create(self, validated_data):
        return self._record(self.context["product"], validated_data)


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        from django.contrib.auth import get_user_model

        model = get_user_model()
        fields = [
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
            "is_staff",
            "is_superuser",
        ]
        read_only_fields = fields


class TokenLoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(
        write_only=True, style={"input_type": "password"}, trim_whitespace=False
    )

    def validate(self, attrs):
        user = authenticate(
            request=self.context.get("request"),
            username=attrs.get("username"),
            password=attrs.get("password"),
        )
        if not user or not user.is_active:
            raise serializers.ValidationError("Invalid username or password.")
        token, _ = Token.objects.get_or_create(user=user)
        attrs["user"] = user
        attrs["token"] = token
        return attrs
