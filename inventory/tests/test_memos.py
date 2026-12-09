from decimal import Decimal
from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from inventory.models import (
    Category,
    Memo,
    MemoItem,
    Product,
    StockMovement,
    Supplier,
    Warehouse,
)
from inventory.services import record_memo, record_stock_movement


class MemoTestBase(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_user(
            username="memoadmin", password="password123", is_staff=True
        )
        self.member = User.objects.create_user(
            username="memomember", password="password123", is_staff=False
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
        self.second_product = Product.objects.create(
            sku="SKU-002",
            name="Gadget",
            category=self.category,
            supplier=self.supplier,
            cost_price=Decimal("4.00"),
            unit_price=Decimal("6.50"),
            reorder_level=5,
        )
        self.weight_product = Product.objects.create(
            sku="SKU-KG1",
            name="Coffee Beans",
            category=self.category,
            supplier=self.supplier,
            unit="kg",
            measure_type=Product.MeasureType.WEIGHT,
            cost_price=Decimal("5.00"),
            unit_price=Decimal("9.00"),
            reorder_level=2,
        )
        record_stock_movement(
            product=self.product,
            warehouse=self.warehouse,
            movement_type=StockMovement.MovementType.IN,
            quantity=20,
        )
        record_stock_movement(
            product=self.second_product,
            warehouse=self.warehouse,
            movement_type=StockMovement.MovementType.IN,
            quantity=10,
        )
        record_stock_movement(
            product=self.weight_product,
            warehouse=self.warehouse,
            movement_type=StockMovement.MovementType.IN,
            quantity=10,
        )
        self.today = timezone.localdate()

    def items(self, *pairs):
        return [
            {"product": product, "quantity": quantity, "unit_price": price}
            for product, quantity, price in pairs
        ]


class RecordMemoServiceTests(MemoTestBase):
    def test_creates_memo_items_and_deducts_stock(self):
        memo = record_memo(
            customer_name="Jane Doe",
            customer_phone="555-0100",
            customer_address="12 Market Street",
            warehouse=self.warehouse,
            memo_date=self.today,
            note="Deliver before noon",
            items=self.items((self.product, 2, "15.00")),
            user=self.admin,
        )

        self.assertTrue(memo.number.startswith(f"MEMO-{self.today.year}-"))
        self.assertEqual(memo.customer_name, "Jane Doe")
        self.assertEqual(memo.subtotal, Decimal("30.00"))
        self.assertEqual(memo.discount_amount, Decimal("0.00"))
        self.assertEqual(memo.total, Decimal("30.00"))
        self.assertEqual(memo.created_by, self.admin)
        self.assertEqual(memo.total_units, 2)

        item = memo.items.get()
        self.assertEqual(item.product, self.product)
        self.assertEqual(item.quantity, 2)
        self.assertEqual(item.unit_price, Decimal("15.00"))
        self.assertEqual(item.line_total, Decimal("30.00"))
        self.assertEqual(self.product.total_stock, 18)

        movement = StockMovement.objects.filter(
            movement_type=StockMovement.MovementType.OUT
        ).get()
        self.assertEqual(movement.product, self.product)
        self.assertEqual(movement.quantity, 2)
        self.assertEqual(movement.reference, memo.number)
        self.assertEqual(movement.unit_cost, Decimal("10.00"))
        self.assertEqual(movement.created_by, self.admin)
        self.assertIn("Jane Doe", movement.note)

    def test_numbers_are_sequential(self):
        first = record_memo(
            customer_name="First",
            warehouse=self.warehouse,
            items=self.items((self.product, 1, "15.00")),
        )
        second = record_memo(
            customer_name="Second",
            warehouse=self.warehouse,
            items=self.items((self.product, 1, "15.00")),
        )
        self.assertEqual(first.number, f"MEMO-{self.today.year}-0001")
        self.assertEqual(second.number, f"MEMO-{self.today.year}-0002")

    def test_multiple_lines_and_custom_prices(self):
        memo = record_memo(
            customer_name="Bulk buyer",
            warehouse=self.warehouse,
            items=self.items(
                (self.product, 3, "12.00"),
                (self.second_product, 4, "6.00"),
            ),
        )
        self.assertEqual(memo.subtotal, Decimal("60.00"))
        self.assertEqual(memo.total, Decimal("60.00"))
        self.assertEqual(memo.total_units, 7)
        self.assertEqual(memo.items.count(), 2)
        self.assertEqual(self.product.total_stock, 17)
        self.assertEqual(self.second_product.total_stock, 6)

    def test_line_uses_product_measure_type_by_default(self):
        memo = record_memo(
            customer_name="Weight buyer",
            warehouse=self.warehouse,
            items=self.items((self.weight_product, 2, "9.00")),
        )
        item = memo.items.get()
        self.assertEqual(item.measure_type, Product.MeasureType.WEIGHT)
        self.assertEqual(self.weight_product.total_stock, 8)

    def test_line_measure_type_can_be_overridden(self):
        memo = record_memo(
            customer_name="Override buyer",
            warehouse=self.warehouse,
            items=[
                {
                    "product": self.product,
                    "quantity": 1,
                    "unit_price": "15.00",
                    "measure_type": Product.MeasureType.WEIGHT,
                }
            ],
        )
        self.assertEqual(
            memo.items.get().measure_type, Product.MeasureType.WEIGHT
        )

    def test_invalid_measure_type_rejected(self):
        with self.assertRaises(ValidationError):
            record_memo(
                customer_name="Bad measure",
                warehouse=self.warehouse,
                items=[
                    {
                        "product": self.product,
                        "quantity": 1,
                        "unit_price": "15.00",
                        "measure_type": "volume",
                    }
                ],
            )
        self.assertEqual(Memo.objects.count(), 0)
        self.assertEqual(self.product.total_stock, 20)

    def test_insufficient_stock_rolls_back_everything(self):
        original_movements = StockMovement.objects.count()
        with self.assertRaises(ValidationError):
            record_memo(
                customer_name="Too much",
                warehouse=self.warehouse,
                items=self.items((self.product, 25, "15.00")),
            )
        self.assertEqual(Memo.objects.count(), 0)
        self.assertEqual(MemoItem.objects.count(), 0)
        self.assertEqual(StockMovement.objects.count(), original_movements)
        self.assertEqual(self.product.total_stock, 20)

    def test_failure_on_later_line_rolls_back_earlier_lines(self):
        original_movements = StockMovement.objects.count()
        with self.assertRaises(ValidationError):
            record_memo(
                customer_name="Partial",
                warehouse=self.warehouse,
                items=self.items(
                    (self.product, 5, "15.00"),
                    (self.second_product, 99, "6.00"),
                ),
            )
        self.assertEqual(Memo.objects.count(), 0)
        self.assertEqual(MemoItem.objects.count(), 0)
        self.assertEqual(StockMovement.objects.count(), original_movements)
        self.assertEqual(self.product.total_stock, 20)
        self.assertEqual(self.second_product.total_stock, 10)

    def test_stock_is_per_warehouse(self):
        record_stock_movement(
            product=self.product,
            warehouse=self.other_warehouse,
            movement_type=StockMovement.MovementType.IN,
            quantity=5,
        )
        record_memo(
            customer_name="Transfer buyer",
            warehouse=self.other_warehouse,
            items=self.items((self.product, 1, "15.00")),
        )
        self.assertEqual(self.product.total_stock, 24)
        self.assertEqual(
            self.product.stock_levels.get(warehouse=self.other_warehouse).quantity, 4
        )
        self.assertEqual(
            self.product.stock_levels.get(warehouse=self.warehouse).quantity, 20
        )

    def test_requires_at_least_one_item(self):
        with self.assertRaises(ValidationError):
            record_memo(
                customer_name="Empty",
                warehouse=self.warehouse,
                items=[],
            )
        self.assertEqual(Memo.objects.count(), 0)

    def test_requires_customer_name(self):
        with self.assertRaises(ValidationError):
            record_memo(
                customer_name="   ",
                warehouse=self.warehouse,
                items=self.items((self.product, 1, "15.00")),
            )
        self.assertEqual(Memo.objects.count(), 0)

    def test_zero_quantity_rejected(self):
        with self.assertRaises(ValidationError):
            record_memo(
                customer_name="Zero",
                warehouse=self.warehouse,
                items=self.items((self.product, 0, "15.00")),
            )
        self.assertEqual(Memo.objects.count(), 0)

    def test_negative_price_rejected(self):
        with self.assertRaises(ValidationError):
            record_memo(
                customer_name="Negative",
                warehouse=self.warehouse,
                items=self.items((self.product, 1, "-1.00")),
            )
        self.assertEqual(Memo.objects.count(), 0)

    def test_future_memo_date_rejected(self):
        with self.assertRaises(ValidationError):
            record_memo(
                customer_name="Future",
                warehouse=self.warehouse,
                memo_date=self.today + timedelta(days=1),
                items=self.items((self.product, 1, "15.00")),
            )
        self.assertEqual(Memo.objects.count(), 0)

    def test_discount_cannot_exceed_subtotal(self):
        with self.assertRaises(ValidationError):
            record_memo(
                customer_name="Discount",
                warehouse=self.warehouse,
                discount_amount="100.00",
                items=self.items((self.product, 1, "15.00")),
            )
        self.assertEqual(Memo.objects.count(), 0)
        self.assertEqual(self.product.total_stock, 20)

    def test_discount_is_applied_to_total(self):
        memo = record_memo(
            customer_name="Discount OK",
            warehouse=self.warehouse,
            discount_amount="5.00",
            items=self.items((self.product, 2, "15.00")),
        )
        self.assertEqual(memo.subtotal, Decimal("30.00"))
        self.assertEqual(memo.discount_amount, Decimal("5.00"))
        self.assertEqual(memo.total, Decimal("25.00"))

    def test_seed_reset_clears_memos_before_products(self):
        record_memo(
            customer_name="Reset me",
            warehouse=self.warehouse,
            items=self.items((self.product, 1, "15.00")),
        )
        call_command("seed_demo", reset=True, stdout=StringIO())
        self.assertEqual(Memo.objects.count(), 0)
        self.assertEqual(MemoItem.objects.count(), 0)
        self.assertTrue(Product.objects.exists())
        self.assertEqual(
            Product.objects.filter(
                measure_type=Product.MeasureType.WEIGHT
            ).count(),
            2,
        )


class MemoWebTests(MemoTestBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)

    def post_data(self, rows, **overrides):
        data = {
            "customer_name": "Walk-in Customer",
            "customer_phone": "01700000000",
            "customer_address": "Dhaka",
            "warehouse": self.warehouse.pk,
            "memo_date": self.today.isoformat(),
            "note": "Thanks for your business",
            "items-TOTAL_FORMS": str(len(rows)),
            "items-INITIAL_FORMS": "0",
            "items-MIN_NUM_FORMS": "0",
            "items-MAX_NUM_FORMS": "1000",
        }
        for index, row in enumerate(rows):
            data[f"items-{index}-product"] = row["product"]
            data[f"items-{index}-quantity"] = row["quantity"]
            data[f"items-{index}-unit_price"] = row["unit_price"]
            if row.get("measure_type"):
                data[f"items-{index}-measure_type"] = row["measure_type"]
        data.update(overrides)
        return data

    def test_list_page_renders(self):
        response = self.client.get(reverse("inventory:memo_list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No memos yet")

    def test_create_page_renders(self):
        response = self.client.get(reverse("inventory:memo_create"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "New memo")
        self.assertContains(response, "customer_name")
        self.assertContains(response, "memo-product-map")
        self.assertContains(response, "data-product-search")
        self.assertContains(response, "Type a product name")
        self.assertContains(response, "Measure")

    def test_create_memo_post(self):
        response = self.client.post(
            reverse("inventory:memo_create"),
            self.post_data(
                [
                    {
                        "product": self.product.pk,
                        "quantity": "3",
                        "unit_price": "15.00",
                    }
                ]
            ),
        )
        memo = Memo.objects.get()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("inventory:memo_detail", args=[memo.pk]))
        self.assertEqual(memo.customer_name, "Walk-in Customer")
        self.assertEqual(memo.subtotal, Decimal("45.00"))
        self.assertEqual(self.product.total_stock, 17)
        self.assertEqual(
            memo.items.get().measure_type, Product.MeasureType.PIECES
        )
        self.assertTrue(
            StockMovement.objects.filter(
                movement_type=StockMovement.MovementType.OUT,
                reference=memo.number,
            ).exists()
        )

    def test_create_weight_memo(self):
        response = self.client.post(
            reverse("inventory:memo_create"),
            self.post_data(
                [
                    {
                        "product": self.weight_product.pk,
                        "quantity": "2",
                        "unit_price": "9.00",
                        "measure_type": Product.MeasureType.WEIGHT,
                    }
                ]
            ),
        )
        memo = Memo.objects.get()
        self.assertEqual(response.status_code, 302)
        item = memo.items.get()
        self.assertEqual(item.measure_type, Product.MeasureType.WEIGHT)
        self.assertEqual(self.weight_product.total_stock, 8)

        detail = self.client.get(
            reverse("inventory:memo_detail", args=[memo.pk])
        )
        self.assertContains(detail, "Weight")
        self.assertContains(detail, "kg")

    def test_weight_measure_defaults_when_omitted(self):
        self.client.post(
            reverse("inventory:memo_create"),
            self.post_data(
                [
                    {
                        "product": self.weight_product.pk,
                        "quantity": "1",
                        "unit_price": "9.00",
                    }
                ]
            ),
        )
        item = MemoItem.objects.get()
        self.assertEqual(item.measure_type, Product.MeasureType.WEIGHT)

    def test_detail_page_renders_memo(self):
        memo = record_memo(
            customer_name="Detail Customer",
            customer_phone="555",
            warehouse=self.warehouse,
            note="Handle with care",
            items=self.items((self.product, 2, "15.00")),
            user=self.admin,
        )
        response = self.client.get(reverse("inventory:memo_detail", args=[memo.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Sales memo")
        self.assertContains(response, memo.number)
        self.assertContains(response, "Detail Customer")
        self.assertContains(response, "Widget")
        self.assertContains(response, "$30.00")
        self.assertContains(response, "Billed to")

    def test_detail_page_without_creator(self):
        memo = record_memo(
            customer_name="No creator",
            warehouse=self.warehouse,
            items=self.items((self.product, 1, "15.00")),
        )
        self.assertIsNone(memo.created_by)
        response = self.client.get(reverse("inventory:memo_detail", args=[memo.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Prepared by")
        self.assertContains(response, memo.number)

    def test_insufficient_stock_post_shows_error(self):
        response = self.client.post(
            reverse("inventory:memo_create"),
            self.post_data(
                [
                    {
                        "product": self.product.pk,
                        "quantity": "999",
                        "unit_price": "15.00",
                    }
                ]
            ),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Insufficient stock")
        self.assertEqual(Memo.objects.count(), 0)
        self.assertEqual(self.product.total_stock, 20)

    def test_post_without_items_shows_error(self):
        data = self.post_data([])
        data["items-TOTAL_FORMS"] = "1"
        data["items-0-product"] = ""
        data["items-0-quantity"] = ""
        data["items-0-unit_price"] = ""
        response = self.client.post(reverse("inventory:memo_create"), data)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Add at least one product")
        self.assertEqual(Memo.objects.count(), 0)

    def test_duplicate_product_lines_rejected(self):
        response = self.client.post(
            reverse("inventory:memo_create"),
            self.post_data(
                [
                    {
                        "product": self.product.pk,
                        "quantity": "1",
                        "unit_price": "15.00",
                    },
                    {
                        "product": self.product.pk,
                        "quantity": "2",
                        "unit_price": "15.00",
                    },
                ]
            ),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "already on the memo")
        self.assertEqual(Memo.objects.count(), 0)
        self.assertEqual(self.product.total_stock, 20)

    def test_future_date_rejected(self):
        response = self.client.post(
            reverse("inventory:memo_create"),
            self.post_data(
                [
                    {
                        "product": self.product.pk,
                        "quantity": "1",
                        "unit_price": "15.00",
                    }
                ],
                memo_date=(self.today + timedelta(days=1)).isoformat(),
            ),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "cannot be in the future")
        self.assertEqual(Memo.objects.count(), 0)

    def test_list_shows_and_searches_memos(self):
        memo = record_memo(
            customer_name="Searchable Customer",
            warehouse=self.warehouse,
            items=self.items((self.product, 1, "15.00")),
        )
        response = self.client.get(reverse("inventory:memo_list"))
        self.assertContains(response, memo.number)
        self.assertContains(response, "Searchable Customer")

        response = self.client.get(
            reverse("inventory:memo_list"), {"q": "Searchable"}
        )
        self.assertContains(response, memo.number)

        response = self.client.get(
            reverse("inventory:memo_list"), {"q": "nobody-by-that-name"}
        )
        self.assertContains(response, "No memos found")

    def test_unknown_memo_returns_404(self):
        response = self.client.get(
            reverse("inventory:memo_detail", args=[99999])
        )
        self.assertEqual(response.status_code, 404)

    def test_anonymous_user_redirected(self):
        self.client.logout()
        response = self.client.get(reverse("inventory:memo_list"))
        self.assertEqual(response.status_code, 302)

    def test_non_staff_user_forbidden(self):
        self.client.force_login(self.member)
        for url in (
            reverse("inventory:memo_list"),
            reverse("inventory:memo_create"),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 403)

    def test_created_memo_is_not_editable_or_deletable(self):
        memo = record_memo(
            customer_name="Immutable",
            warehouse=self.warehouse,
            items=self.items((self.product, 1, "15.00")),
        )
        for url in (
            f"/memos/{memo.pk}/edit/",
            f"/memos/{memo.pk}/delete/",
        ):
            response = self.client.post(url)
            self.assertEqual(response.status_code, 404)
        self.assertTrue(Memo.objects.filter(pk=memo.pk).exists())
