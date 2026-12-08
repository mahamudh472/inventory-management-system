from decimal import Decimal

from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APITestCase

from inventory.models import (
    Category,
    Product,
    StockLevel,
    StockMovement,
    Supplier,
    Warehouse,
)
from inventory.services import record_stock_movement


class APITestBase(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_user(
            username="admin_api", password="password123", is_staff=True
        )
        self.member = User.objects.create_user(
            username="member_api", password="password123", is_staff=False
        )
        self.category = Category.objects.create(name="Electronics")
        self.supplier = Supplier.objects.create(name="Acme")
        self.warehouse = Warehouse.objects.create(name="Main", code="MAIN")
        self.product = Product.objects.create(
            sku="SKU-001",
            name="Widget",
            category=self.category,
            supplier=self.supplier,
            cost_price=Decimal("10.00"),
            unit_price=Decimal("15.00"),
            reorder_level=10,
        )

    def authenticate(self, user=None):
        self.client.force_authenticate(user=user or self.admin)


class AuthenticationTests(APITestBase):
    def test_api_requires_authentication(self):
        response = self.client.get(reverse("product-list"))
        self.assertIn(response.status_code, (401, 403))

    def test_token_login_returns_token(self):
        response = self.client.post(
            reverse("api-token"),
            {"username": "admin_api", "password": "password123"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("token", response.data)
        self.assertEqual(response.data["user"]["username"], "admin_api")

    def test_token_login_rejects_bad_password(self):
        response = self.client.post(
            reverse("api-token"),
            {"username": "admin_api", "password": "wrong"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_token_authentication_works(self):
        response = self.client.post(
            reverse("api-token"),
            {"username": "admin_api", "password": "password123"},
            format="json",
        )
        token = response.data["token"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token}")
        response = self.client.get(reverse("product-list"))
        self.assertEqual(response.status_code, 200)

    def test_me_endpoint(self):
        self.authenticate()
        response = self.client.get(reverse("api-me"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["username"], "admin_api")

    def test_health_is_public(self):
        response = self.client.get(reverse("api-health"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "ok")


class ProductAPITests(APITestBase):
    def test_list_returns_stock_annotation(self):
        record_stock_movement(
            product=self.product,
            warehouse=self.warehouse,
            movement_type=StockMovement.MovementType.IN,
            quantity=12,
        )
        self.authenticate()
        response = self.client.get(reverse("product-list"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        row = response.data["results"][0]
        self.assertEqual(row["stock_on_hand"], 12)
        self.assertFalse(row["is_low_stock"])

    def test_search_and_low_stock_filter(self):
        record_stock_movement(
            product=self.product,
            warehouse=self.warehouse,
            movement_type=StockMovement.MovementType.IN,
            quantity=2,
        )
        healthy = Product.objects.create(
            sku="SKU-002", name="Healthy", category=self.category, reorder_level=1
        )
        record_stock_movement(
            product=healthy,
            warehouse=self.warehouse,
            movement_type=StockMovement.MovementType.IN,
            quantity=50,
        )
        self.authenticate()

        response = self.client.get(reverse("product-list"), {"low_stock": "true"})
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["sku"], "SKU-001")

        response = self.client.get(reverse("product-list"), {"search": "Healthy"})
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["sku"], "SKU-002")

    def test_create_product_as_staff(self):
        self.authenticate()
        response = self.client.post(
            reverse("product-list"),
            {
                "sku": "SKU-100",
                "name": "New Product",
                "category": self.category.pk,
                "unit": "pcs",
                "cost_price": "3.50",
                "unit_price": "6.00",
                "reorder_level": 5,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertTrue(Product.objects.filter(sku="SKU-100").exists())

    def test_non_staff_cannot_create(self):
        self.authenticate(self.member)
        response = self.client.post(
            reverse("product-list"),
            {"sku": "SKU-X", "name": "Nope", "category": self.category.pk},
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Product.objects.filter(sku="SKU-X").exists())

    def test_create_movement_updates_stock(self):
        self.authenticate()
        response = self.client.post(
            reverse("movement-list"),
            {
                "product": self.product.pk,
                "warehouse": self.warehouse.pk,
                "movement_type": "IN",
                "quantity": 9,
                "reference": "PO-9",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["resulting_quantity"], 9)
        self.assertEqual(self.product.total_stock, 9)

    def test_out_movement_with_insufficient_stock_rejected(self):
        self.authenticate()
        response = self.client.post(
            reverse("movement-list"),
            {
                "product": self.product.pk,
                "warehouse": self.warehouse.pk,
                "movement_type": "OUT",
                "quantity": 5,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.product.total_stock, 0)
        self.assertEqual(StockMovement.objects.count(), 0)

    def test_adjust_stock_action(self):
        record_stock_movement(
            product=self.product,
            warehouse=self.warehouse,
            movement_type=StockMovement.MovementType.IN,
            quantity=10,
        )
        self.authenticate()
        response = self.client.post(
            reverse("product-adjust-stock", args=[self.product.pk]),
            {
                "warehouse": self.warehouse.pk,
                "movement_type": "ADJ",
                "quantity": 4,
                "note": "Cycle count",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["previous_quantity"], 10)
        self.assertEqual(response.data["resulting_quantity"], 4)
        self.assertEqual(self.product.total_stock, 4)

    def test_low_stock_endpoint(self):
        record_stock_movement(
            product=self.product,
            warehouse=self.warehouse,
            movement_type=StockMovement.MovementType.IN,
            quantity=2,
        )
        self.authenticate()
        response = self.client.get(reverse("product-low-stock"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

    def test_detail_includes_stock_levels(self):
        record_stock_movement(
            product=self.product,
            warehouse=self.warehouse,
            movement_type=StockMovement.MovementType.IN,
            quantity=3,
        )
        self.authenticate()
        response = self.client.get(reverse("product-detail", args=[self.product.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["stock_levels"]), 1)
        self.assertEqual(response.data["stock_levels"][0]["quantity"], 3)

    def test_protected_delete_returns_400(self):
        self.authenticate()
        response = self.client.delete(
            reverse("category-detail", args=[self.category.pk])
        )
        self.assertEqual(response.status_code, 400)
        self.assertTrue(Category.objects.filter(pk=self.category.pk).exists())

    def test_movements_are_read_only_after_creation(self):
        movement = record_stock_movement(
            product=self.product,
            warehouse=self.warehouse,
            movement_type=StockMovement.MovementType.IN,
            quantity=1,
        )
        self.authenticate()
        response = self.client.delete(
            reverse("movement-detail", args=[movement.pk])
        )
        self.assertEqual(response.status_code, 405)
        self.assertTrue(StockMovement.objects.filter(pk=movement.pk).exists())

    def test_stock_levels_endpoint(self):
        record_stock_movement(
            product=self.product,
            warehouse=self.warehouse,
            movement_type=StockMovement.MovementType.IN,
            quantity=5,
        )
        self.authenticate()
        response = self.client.get(reverse("stock-level-list"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)


class AnalyticsAPITests(APITestBase):
    def test_dashboard_endpoint(self):
        record_stock_movement(
            product=self.product,
            warehouse=self.warehouse,
            movement_type=StockMovement.MovementType.IN,
            quantity=5,
        )
        self.authenticate()
        response = self.client.get(reverse("api-dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["summary"]["total_units"], 5)
        self.assertIn("movement_chart", response.data)
        self.assertEqual(len(response.data["recent_movements"]), 1)

    def test_valuation_endpoint(self):
        record_stock_movement(
            product=self.product,
            warehouse=self.warehouse,
            movement_type=StockMovement.MovementType.IN,
            quantity=5,
        )
        self.authenticate()
        response = self.client.get(reverse("api-valuation"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["summary"]["stock_value"], "50.00")
        self.assertEqual(len(response.data["by_category"]), 1)
        self.assertEqual(len(response.data["by_warehouse"]), 1)
