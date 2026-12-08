from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from inventory import analytics
from inventory.models import (
    Category,
    Product,
    StockLevel,
    StockMovement,
    Supplier,
    Warehouse,
)
from inventory.services import record_stock_movement


class InventoryTestBase(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="tester", password="password123", is_staff=True
        )
        self.category = Category.objects.create(name="Electronics")
        self.supplier = Supplier.objects.create(name="Acme")
        self.warehouse = Warehouse.objects.create(name="Main", code="MAIN")
        self.other_warehouse = Warehouse.objects.create(name="Store", code="STN")
        self.product = Product.objects.create(
            sku="SKU-001",
            name="Widget",
            category=self.category,
            supplier=self.supplier,
            cost_price=Decimal("10.00"),
            unit_price=Decimal("15.00"),
            reorder_level=10,
        )


class StockMovementServiceTests(InventoryTestBase):
    def test_stock_in_creates_level_and_audit_entry(self):
        movement = record_stock_movement(
            product=self.product,
            warehouse=self.warehouse,
            movement_type=StockMovement.MovementType.IN,
            quantity=12,
            reference="PO-1",
            user=self.user,
        )
        level = StockLevel.objects.get(product=self.product, warehouse=self.warehouse)
        self.assertEqual(level.quantity, 12)
        self.assertEqual(movement.previous_quantity, 0)
        self.assertEqual(movement.resulting_quantity, 12)
        self.assertEqual(movement.quantity, 12)
        self.assertEqual(movement.created_by, self.user)
        self.assertEqual(movement.unit_cost, Decimal("10.00"))
        self.assertEqual(movement.reference, "PO-1")

    def test_stock_in_accumulates(self):
        for quantity in (5, 7):
            record_stock_movement(
                product=self.product,
                warehouse=self.warehouse,
                movement_type=StockMovement.MovementType.IN,
                quantity=quantity,
            )
        self.assertEqual(self.product.total_stock, 12)

    def test_stock_out_reduces_balance(self):
        record_stock_movement(
            product=self.product,
            warehouse=self.warehouse,
            movement_type=StockMovement.MovementType.IN,
            quantity=10,
        )
        movement = record_stock_movement(
            product=self.product,
            warehouse=self.warehouse,
            movement_type=StockMovement.MovementType.OUT,
            quantity=4,
        )
        self.assertEqual(movement.previous_quantity, 10)
        self.assertEqual(movement.resulting_quantity, 6)
        self.assertEqual(movement.signed_delta, -4)

    def test_insufficient_stock_is_rejected_and_balance_untouched(self):
        record_stock_movement(
            product=self.product,
            warehouse=self.warehouse,
            movement_type=StockMovement.MovementType.IN,
            quantity=3,
        )
        with self.assertRaises(ValidationError):
            record_stock_movement(
                product=self.product,
                warehouse=self.warehouse,
                movement_type=StockMovement.MovementType.OUT,
                quantity=4,
            )
        self.assertEqual(self.product.total_stock, 3)
        self.assertEqual(StockMovement.objects.count(), 1)

    def test_adjustment_sets_counted_quantity(self):
        record_stock_movement(
            product=self.product,
            warehouse=self.warehouse,
            movement_type=StockMovement.MovementType.IN,
            quantity=20,
        )
        movement = record_stock_movement(
            product=self.product,
            warehouse=self.warehouse,
            movement_type=StockMovement.MovementType.ADJUSTMENT,
            quantity=17,
        )
        self.assertEqual(movement.previous_quantity, 20)
        self.assertEqual(movement.resulting_quantity, 17)
        self.assertEqual(self.product.total_stock, 17)

    def test_adjustment_to_zero_is_allowed(self):
        record_stock_movement(
            product=self.product,
            warehouse=self.warehouse,
            movement_type=StockMovement.MovementType.IN,
            quantity=2,
        )
        record_stock_movement(
            product=self.product,
            warehouse=self.warehouse,
            movement_type=StockMovement.MovementType.ADJUSTMENT,
            quantity=0,
        )
        self.assertEqual(self.product.total_stock, 0)

    def test_zero_quantity_rejected_for_in_and_out(self):
        for movement_type in (
            StockMovement.MovementType.IN,
            StockMovement.MovementType.OUT,
        ):
            with self.assertRaises(ValidationError):
                record_stock_movement(
                    product=self.product,
                    warehouse=self.warehouse,
                    movement_type=movement_type,
                    quantity=0,
                )

    def test_negative_quantity_rejected(self):
        with self.assertRaises(ValidationError):
            record_stock_movement(
                product=self.product,
                warehouse=self.warehouse,
                movement_type=StockMovement.MovementType.IN,
                quantity=-3,
            )

    def test_invalid_movement_type_rejected(self):
        with self.assertRaises(ValidationError):
            record_stock_movement(
                product=self.product,
                warehouse=self.warehouse,
                movement_type="NOPE",
                quantity=1,
            )

    def test_balance_is_per_warehouse(self):
        record_stock_movement(
            product=self.product,
            warehouse=self.warehouse,
            movement_type=StockMovement.MovementType.IN,
            quantity=5,
        )
        record_stock_movement(
            product=self.product,
            warehouse=self.other_warehouse,
            movement_type=StockMovement.MovementType.IN,
            quantity=8,
        )
        self.assertEqual(self.product.total_stock, 13)
        self.assertEqual(
            StockLevel.objects.get(
                product=self.product, warehouse=self.warehouse
            ).quantity,
            5,
        )
        self.assertEqual(
            StockLevel.objects.get(
                product=self.product, warehouse=self.other_warehouse
            ).quantity,
            8,
        )


class AnalyticsTests(InventoryTestBase):
    def test_low_stock_and_out_of_stock_detection(self):
        record_stock_movement(
            product=self.product,
            warehouse=self.warehouse,
            movement_type=StockMovement.MovementType.IN,
            quantity=4,
        )
        low = list(analytics.low_stock_products())
        self.assertEqual([product.pk for product in low], [self.product.pk])
        self.assertEqual(analytics.inventory_summary()["low_stock_count"], 1)
        self.assertEqual(analytics.inventory_summary()["out_of_stock_count"], 0)

        record_stock_movement(
            product=self.product,
            warehouse=self.warehouse,
            movement_type=StockMovement.MovementType.ADJUSTMENT,
            quantity=0,
        )
        self.assertEqual(analytics.inventory_summary()["out_of_stock_count"], 1)

    def test_inventory_summary_values(self):
        record_stock_movement(
            product=self.product,
            warehouse=self.warehouse,
            movement_type=StockMovement.MovementType.IN,
            quantity=6,
        )
        summary = analytics.inventory_summary()
        self.assertEqual(summary["total_units"], 6)
        self.assertEqual(summary["stock_value"], Decimal("60.00"))
        self.assertEqual(summary["retail_value"], Decimal("90.00"))

    def test_inactive_products_excluded_from_low_stock(self):
        self.product.is_active = False
        self.product.save()
        self.assertEqual(analytics.low_stock_products().count(), 0)

    def test_stock_value_by_category(self):
        record_stock_movement(
            product=self.product,
            warehouse=self.warehouse,
            movement_type=StockMovement.MovementType.IN,
            quantity=3,
        )
        row = analytics.stock_value_by_category().get(pk=self.category.pk)
        self.assertEqual(row.stock_units, 3)
        self.assertEqual(row.stock_value, Decimal("30.00"))

    def test_movement_activity_includes_today(self):
        record_stock_movement(
            product=self.product,
            warehouse=self.warehouse,
            movement_type=StockMovement.MovementType.IN,
            quantity=5,
            occurred_at=timezone.now(),
        )
        activity = analytics.movement_activity(7)
        self.assertEqual(len(activity["labels"]), 7)
        self.assertEqual(activity["stock_in"][-1], 5)
