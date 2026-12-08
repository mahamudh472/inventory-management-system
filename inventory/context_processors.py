from django.conf import settings

from .analytics import low_stock_products


def inventory_context(request):
    context = {
        "app_name": "StockPilot",
        "debug": settings.DEBUG,
        "low_stock_badge_count": 0,
    }
    if request.user.is_authenticated and request.user.is_staff:
        context["low_stock_badge_count"] = low_stock_products().count()
    return context
