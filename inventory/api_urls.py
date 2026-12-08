from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .api_views import (
    CategoryViewSet,
    DashboardView,
    HealthView,
    MeView,
    ProductViewSet,
    StockLevelViewSet,
    StockMovementViewSet,
    SupplierViewSet,
    TokenLoginView,
    ValuationReportView,
    WarehouseViewSet,
)

router = DefaultRouter()
router.register("categories", CategoryViewSet, basename="category")
router.register("suppliers", SupplierViewSet, basename="supplier")
router.register("warehouses", WarehouseViewSet, basename="warehouse")
router.register("products", ProductViewSet, basename="product")
router.register("stock-levels", StockLevelViewSet, basename="stock-level")
router.register("movements", StockMovementViewSet, basename="movement")

urlpatterns = [
    path("auth/token/", TokenLoginView.as_view(), name="api-token"),
    path("auth/me/", MeView.as_view(), name="api-me"),
    path("analytics/dashboard/", DashboardView.as_view(), name="api-dashboard"),
    path("analytics/valuation/", ValuationReportView.as_view(), name="api-valuation"),
    path("health/", HealthView.as_view(), name="api-health"),
    path("", include(router.urls)),
]
