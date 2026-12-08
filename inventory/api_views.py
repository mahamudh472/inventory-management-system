"""REST API views for StockPilot."""

from decimal import Decimal, InvalidOperation

from django.db.models import Count, ProtectedError, Q, Sum
from django.db.models.functions import Coalesce
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    extend_schema,
    extend_schema_view,
    inline_serializer,
)
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from . import analytics
from .filters import ProductFilter, StockLevelFilter, StockMovementFilter
from .models import Category, Product, StockLevel, StockMovement, Supplier, Warehouse
from .permissions import IsStaffOrReadOnly
from .serializers import (
    CategorySerializer,
    ProductDetailSerializer,
    ProductSerializer,
    StockAdjustmentSerializer,
    StockLevelSerializer,
    StockMovementCreateSerializer,
    StockMovementSerializer,
    SupplierSerializer,
    TokenLoginSerializer,
    UserSerializer,
    WarehouseSerializer,
)


class ProtectedDeleteMixin:
    """Return a helpful 400 instead of a 500 when a row is referenced."""

    def perform_destroy(self, instance):
        try:
            instance.delete()
        except ProtectedError as exc:
            raise serializers.ValidationError(
                "This record cannot be deleted because other inventory records "
                "still reference it. Deactivate it instead."
            ) from exc


def _money(value) -> str:
    """Format a monetary value consistently (two decimals, string)."""
    try:
        return str(Decimal(value).quantize(Decimal("0.01")))
    except (InvalidOperation, TypeError, ValueError):
        return str(value)


@extend_schema_view(
    list=extend_schema(tags=["Categories"]),
    retrieve=extend_schema(tags=["Categories"]),
    create=extend_schema(tags=["Categories"]),
    update=extend_schema(tags=["Categories"]),
    partial_update=extend_schema(tags=["Categories"]),
    destroy=extend_schema(tags=["Categories"]),
)
class CategoryViewSet(ProtectedDeleteMixin, viewsets.ModelViewSet):
    queryset = Category.objects.annotate(product_count=Count("products"))
    serializer_class = CategorySerializer
    permission_classes = [IsStaffOrReadOnly]
    search_fields = ["name", "description"]
    ordering_fields = ["name", "product_count", "created_at"]
    ordering = ["name"]


@extend_schema_view(
    list=extend_schema(tags=["Suppliers"]),
    retrieve=extend_schema(tags=["Suppliers"]),
    create=extend_schema(tags=["Suppliers"]),
    update=extend_schema(tags=["Suppliers"]),
    partial_update=extend_schema(tags=["Suppliers"]),
    destroy=extend_schema(tags=["Suppliers"]),
)
class SupplierViewSet(viewsets.ModelViewSet):
    queryset = Supplier.objects.annotate(product_count=Count("products"))
    serializer_class = SupplierSerializer
    permission_classes = [IsStaffOrReadOnly]
    filterset_fields = ["is_active"]
    search_fields = ["name", "contact_person", "email", "phone"]
    ordering_fields = ["name", "product_count", "created_at"]
    ordering = ["name"]


@extend_schema_view(
    list=extend_schema(tags=["Warehouses"]),
    retrieve=extend_schema(tags=["Warehouses"]),
    create=extend_schema(tags=["Warehouses"]),
    update=extend_schema(tags=["Warehouses"]),
    partial_update=extend_schema(tags=["Warehouses"]),
    destroy=extend_schema(tags=["Warehouses"]),
)
class WarehouseViewSet(ProtectedDeleteMixin, viewsets.ModelViewSet):
    queryset = Warehouse.objects.annotate(
        product_count=Count(
            "stock_levels__product",
            filter=Q(stock_levels__quantity__gt=0),
            distinct=True,
        ),
        stock_units=Coalesce(Sum("stock_levels__quantity"), 0),
    )
    serializer_class = WarehouseSerializer
    permission_classes = [IsStaffOrReadOnly]
    filterset_fields = ["is_active"]
    search_fields = ["name", "code", "address"]
    ordering_fields = ["name", "code", "stock_units", "created_at"]
    ordering = ["name"]


@extend_schema_view(
    list=extend_schema(tags=["Products"]),
    retrieve=extend_schema(tags=["Products"]),
    create=extend_schema(tags=["Products"]),
    update=extend_schema(tags=["Products"]),
    partial_update=extend_schema(tags=["Products"]),
    destroy=extend_schema(tags=["Products"]),
)
class ProductViewSet(ProtectedDeleteMixin, viewsets.ModelViewSet):
    serializer_class = ProductSerializer
    permission_classes = [IsStaffOrReadOnly]
    filterset_class = ProductFilter
    search_fields = ["sku", "name", "barcode", "description"]
    ordering_fields = [
        "name",
        "sku",
        "unit_price",
        "cost_price",
        "reorder_level",
        "stock_on_hand",
        "created_at",
    ]
    ordering = ["name"]

    def get_queryset(self):
        queryset = analytics.products_with_stock()
        if self.action == "retrieve":
            queryset = queryset.prefetch_related("stock_levels__warehouse")
        return queryset

    def get_serializer_class(self):
        if self.action == "retrieve":
            return ProductDetailSerializer
        return ProductSerializer

    @extend_schema(
        tags=["Products"],
        request=StockAdjustmentSerializer,
        responses={201: StockMovementSerializer},
        description=(
            "Record a stock movement for this product. Use `IN` to receive, "
            "`OUT` to ship (insufficient stock is rejected), or `ADJ` to set the "
            "counted on-hand quantity for the warehouse."
        ),
    )
    @action(detail=True, methods=["post"], url_path="adjust-stock")
    def adjust_stock(self, request, pk=None):
        product = self.get_object()
        serializer = StockAdjustmentSerializer(
            data=request.data,
            context={"request": request, "product": product},
        )
        serializer.is_valid(raise_exception=True)
        movement = serializer.save()
        return Response(
            StockMovementSerializer(movement).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        tags=["Products"],
        responses=ProductSerializer(many=True),
        description="Active products whose total on-hand quantity is at or below "
        "their reorder level.",
    )
    @action(detail=False, methods=["get"], url_path="low-stock")
    def low_stock(self, request):
        queryset = analytics.low_stock_products()
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = ProductSerializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        return Response(ProductSerializer(queryset, many=True).data)


@extend_schema_view(
    list=extend_schema(tags=["Stock movements"]),
    retrieve=extend_schema(tags=["Stock movements"]),
    create=extend_schema(tags=["Stock movements"]),
)
class StockMovementViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """Immutable stock ledger: entries may be created and read, never edited."""

    queryset = StockMovement.objects.select_related("product", "warehouse", "created_by")
    permission_classes = [IsStaffOrReadOnly]
    filterset_class = StockMovementFilter
    search_fields = ["product__sku", "product__name", "reference", "note"]
    ordering_fields = ["occurred_at", "quantity", "created_at", "movement_type"]
    ordering = ["-occurred_at", "-id"]
    http_method_names = ["get", "post", "head", "options"]

    def get_serializer_class(self):
        if self.action == "create":
            return StockMovementCreateSerializer
        return StockMovementSerializer

    def create(self, request, *args, **kwargs):
        serializer = StockMovementCreateSerializer(
            data=request.data, context=self.get_serializer_context()
        )
        serializer.is_valid(raise_exception=True)
        movement = serializer.save()
        output = StockMovementSerializer(
            movement, context=self.get_serializer_context()
        )
        headers = self.get_success_headers(output.data)
        return Response(output.data, status=status.HTTP_201_CREATED, headers=headers)


@extend_schema_view(
    list=extend_schema(tags=["Stock levels"]),
    retrieve=extend_schema(tags=["Stock levels"]),
)
class StockLevelViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = StockLevel.objects.select_related("product", "warehouse")
    serializer_class = StockLevelSerializer
    filterset_class = StockLevelFilter
    search_fields = ["product__sku", "product__name", "warehouse__name"]
    ordering_fields = ["quantity", "updated_at"]
    ordering = ["warehouse__name", "product__name"]


class DashboardView(APIView):
    @extend_schema(
        tags=["Analytics"],
        responses=OpenApiTypes.OBJECT,
        description="Aggregated KPIs, low-stock alerts, recent movements and "
        "chart series for a dashboard.",
    )
    def get(self, request):
        snapshot = analytics.dashboard_snapshot()
        summary = {
            key: (_money(value) if isinstance(value, Decimal) else value)
            for key, value in snapshot["summary"].items()
        }
        return Response(
            {
                "summary": summary,
                "low_stock": ProductSerializer(snapshot["low_stock"], many=True).data,
                "recent_movements": StockMovementSerializer(
                    snapshot["recent_movements"], many=True
                ).data,
                "movement_chart": snapshot["movement_chart"],
                "category_chart": snapshot["category_chart"],
                "top_products": ProductSerializer(
                    snapshot["top_products"], many=True
                ).data,
            }
        )


class ValuationReportView(APIView):
    @extend_schema(
        tags=["Analytics"],
        responses=OpenApiTypes.OBJECT,
        description="Current inventory valuation grouped by category and warehouse.",
    )
    def get(self, request):
        categories = [
            {
                "id": row.id,
                "name": row.name,
                "product_count": row.product_count,
                "stock_units": int(row.stock_units or 0),
                "stock_value": _money(row.stock_value),
            }
            for row in analytics.stock_value_by_category()
        ]
        warehouses = [
            {
                "id": row.id,
                "name": row.name,
                "code": row.code,
                "product_count": row.product_count,
                "stock_units": int(row.stock_units or 0),
                "stock_value": _money(row.stock_value),
            }
            for row in analytics.stock_value_by_warehouse()
        ]
        summary = analytics.inventory_summary()
        return Response(
            {
                "summary": {
                    "total_units": summary["total_units"],
                    "stock_value": _money(summary["stock_value"]),
                    "retail_value": _money(summary["retail_value"]),
                },
                "by_category": categories,
                "by_warehouse": warehouses,
            }
        )


class TokenLoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(
        tags=["Authentication"],
        request=TokenLoginSerializer,
        responses={
            200: inline_serializer(
                name="TokenLoginResponse",
                fields={
                    "token": serializers.CharField(),
                    "user": UserSerializer(),
                },
            )
        },
        description="Exchange username/password for a DRF auth token.",
    )
    def post(self, request):
        serializer = TokenLoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(
            {
                "token": serializer.validated_data["token"].key,
                "user": UserSerializer(serializer.validated_data["user"]).data,
            }
        )


class MeView(APIView):
    @extend_schema(
        tags=["Authentication"],
        responses=UserSerializer,
        description="Details of the currently authenticated user.",
    )
    def get(self, request):
        return Response(UserSerializer(request.user).data)


class HealthView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(tags=["System"], responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return Response({"status": "ok"})
