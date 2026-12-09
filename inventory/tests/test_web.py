from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from inventory.models import (
    Category,
    Product,
    StockLevel,
    StockMovement,
    Supplier,
    Warehouse,
)
from inventory.services import record_stock_movement


class WebTestBase(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_user(
            username="webadmin", password="password123", is_staff=True
        )
        self.member = User.objects.create_user(
            username="webmember", password="password123", is_staff=False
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
        record_stock_movement(
            product=self.product,
            warehouse=self.warehouse,
            movement_type=StockMovement.MovementType.IN,
            quantity=6,
            user=self.admin,
        )
        self.client.force_login(self.admin)


class AuthenticationAndAccessTests(WebTestBase):
    def test_anonymous_user_redirected_to_login(self):
        self.client.logout()
        response = self.client.get(reverse("inventory:dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)

    def test_login_page_renders(self):
        self.client.logout()
        response = self.client.get(reverse("login"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Welcome back")

    def test_login_with_credentials(self):
        self.client.logout()
        response = self.client.post(
            reverse("login"),
            {"username": "webadmin", "password": "password123"},
        )
        self.assertEqual(response.status_code, 302)

    def test_non_staff_user_gets_forbidden(self):
        self.client.force_login(self.member)
        response = self.client.get(reverse("inventory:dashboard"))
        self.assertEqual(response.status_code, 403)

    def test_all_main_pages_render(self):
        urls = [
            reverse("inventory:dashboard"),
            reverse("inventory:product_list"),
            reverse("inventory:product_detail", args=[self.product.pk]),
            reverse("inventory:movement_list"),
            reverse("inventory:low_stock"),
            reverse("inventory:reports"),
            reverse("inventory:category_list"),
            reverse("inventory:supplier_list"),
            reverse("inventory:warehouse_list"),
        ]
        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)


class ProductWebTests(WebTestBase):
    def test_create_product(self):
        response = self.client.post(
            reverse("inventory:product_create"),
            {
                "sku": "sku-777",
                "name": "New Widget",
                "category": self.category.pk,
                "supplier": self.supplier.pk,
                "barcode": "12345",
                "unit": "pcs",
                "cost_price": "2.50",
                "unit_price": "4.50",
                "reorder_level": "4",
                "is_active": "on",
                "description": "A test product",
            },
        )
        self.assertEqual(response.status_code, 302)
        product = Product.objects.get(sku="SKU-777")
        self.assertEqual(product.name, "New Widget")
        self.assertEqual(product.cost_price, Decimal("2.50"))
        self.assertEqual(
            product.measure_type, Product.MeasureType.PIECES
        )

    def test_create_weight_product(self):
        response = self.client.post(
            reverse("inventory:product_create"),
            {
                "sku": "sku-kg1",
                "name": "Coffee Beans",
                "category": self.category.pk,
                "supplier": self.supplier.pk,
                "unit": "kg",
                "measure_type": Product.MeasureType.WEIGHT,
                "cost_price": "5.00",
                "unit_price": "9.00",
                "reorder_level": "3",
                "is_active": "on",
            },
        )
        self.assertEqual(response.status_code, 302)
        product = Product.objects.get(sku="SKU-KG1")
        self.assertEqual(product.unit, "kg")
        self.assertEqual(product.measure_type, Product.MeasureType.WEIGHT)

    def test_update_product(self):
        response = self.client.post(
            reverse("inventory:product_update", args=[self.product.pk]),
            {
                "sku": self.product.sku,
                "name": "Renamed Widget",
                "category": self.category.pk,
                "supplier": self.supplier.pk,
                "unit": "pcs",
                "cost_price": "11.00",
                "unit_price": "16.00",
                "reorder_level": "10",
                "is_active": "on",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.product.refresh_from_db()
        self.assertEqual(self.product.name, "Renamed Widget")

    def test_product_search(self):
        response = self.client.get(reverse("inventory:product_list"), {"q": "Widget"})
        self.assertContains(response, "SKU-001")
        response = self.client.get(reverse("inventory:product_list"), {"q": "Nothing"})
        self.assertContains(response, "No products found")

    def test_delete_product_with_stock_is_blocked(self):
        response = self.client.post(
            reverse("inventory:product_delete", args=[self.product.pk]), follow=True
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(Product.objects.filter(pk=self.product.pk).exists())
        self.assertContains(response, "cannot be deleted")


class MovementWebTests(WebTestBase):
    def test_record_stock_in(self):
        response = self.client.post(
            reverse("inventory:movement_create"),
            {
                "product": self.product.pk,
                "warehouse": self.warehouse.pk,
                "movement_type": "IN",
                "quantity": "4",
                "unit_cost": "",
                "occurred_at": timezone.localtime().strftime("%Y-%m-%dT%H:%M"),
                "reference": "PO-77",
                "note": "Test receipt",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.product.total_stock, 10)
        self.assertTrue(StockMovement.objects.filter(reference="PO-77").exists())

    def test_record_stock_out(self):
        response = self.client.post(
            reverse("inventory:movement_create"),
            {
                "product": self.product.pk,
                "warehouse": self.warehouse.pk,
                "movement_type": "OUT",
                "quantity": "2",
                "occurred_at": timezone.localtime().strftime("%Y-%m-%dT%H:%M"),
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.product.total_stock, 4)

    def test_out_movement_exceeding_stock_shows_error(self):
        response = self.client.post(
            reverse("inventory:movement_create"),
            {
                "product": self.product.pk,
                "warehouse": self.warehouse.pk,
                "movement_type": "OUT",
                "quantity": "99",
                "occurred_at": timezone.localtime().strftime("%Y-%m-%dT%H:%M"),
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Only 6")
        self.assertEqual(self.product.total_stock, 6)
        self.assertEqual(StockMovement.objects.count(), 1)

    def test_filter_movements_by_type(self):
        record_stock_movement(
            product=self.product,
            warehouse=self.warehouse,
            movement_type=StockMovement.MovementType.OUT,
            quantity=2,
        )
        response = self.client.get(reverse("inventory:movement_list"), {"type": "OUT"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Stock Out")

    def test_csv_export(self):
        response = self.client.get(reverse("inventory:export_movements"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/csv")
        content = response.content.decode()
        self.assertIn("Occurred at", content)
        self.assertIn("SKU-001", content)


class ManageWebTests(WebTestBase):
    def test_create_category(self):
        response = self.client.post(
            reverse("inventory:category_create"),
            {"name": "Networking", "description": "Routers"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Category.objects.filter(name="Networking").exists())

    def test_delete_category_with_products_blocked(self):
        response = self.client.post(
            reverse("inventory:category_delete", args=[self.category.pk]), follow=True
        )
        self.assertContains(response, "still has products")
        self.assertTrue(Category.objects.filter(pk=self.category.pk).exists())

    def test_create_supplier(self):
        response = self.client.post(
            reverse("inventory:supplier_create"),
            {
                "name": "New Vendor",
                "contact_person": "Sam",
                "email": "sam@example.com",
                "phone": "123",
                "address": "Somewhere",
                "is_active": "on",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Supplier.objects.filter(name="New Vendor").exists())

    def test_create_warehouse_code_is_uppercased(self):
        response = self.client.post(
            reverse("inventory:warehouse_create"),
            {"name": "North Depot", "code": "north", "address": "", "is_active": "on"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Warehouse.objects.filter(code="NORTH").exists())

    def test_low_stock_page_lists_product(self):
        response = self.client.get(reverse("inventory:low_stock"))
        self.assertContains(response, "SKU-001")
        self.assertContains(response, "Reorder queue")
