"""Seed a realistic demo dataset.

Usage:
    python manage.py seed_demo
    python manage.py seed_demo --reset
"""

import os
import random
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from inventory.models import (
    Category,
    Memo,
    Product,
    StockLevel,
    StockMovement,
    Supplier,
    Warehouse,
)
from inventory.services import record_stock_movement

CATEGORIES = {
    "Electronics": "Computers, peripherals and consumer electronics.",
    "Accessories": "Carry cases, adapters and everyday add-ons.",
    "Office Supplies": "Consumables and stationery for the office.",
    "Networking": "Routers, switches and cabling.",
    "Storage": "External drives, memory cards and flash storage.",
    "Pantry": "Break-room and pantry supplies sold by weight.",
}

SUPPLIERS = [
    {
        "name": "Acme Distribution",
        "contact_person": "Riley Chen",
        "email": "orders@acmedistribution.example",
        "phone": "+1 555 010 2000",
        "address": "1420 Harbor Way, Long Beach, CA 90802",
    },
    {
        "name": "Northwind Traders",
        "contact_person": "Morgan Patel",
        "email": "sales@northwindtraders.example",
        "phone": "+1 555 010 3100",
        "address": "88 Commerce Park, Austin, TX 78701",
    },
    {
        "name": "Global Tech Supply",
        "contact_person": "Alex Rivera",
        "email": "hello@globaltech.example",
        "phone": "+1 555 010 4200",
        "address": "27 Innovation Drive, Seattle, WA 98109",
    },
]

WAREHOUSES = [
    {"name": "Main Warehouse", "code": "MAIN", "address": "1 Distribution Way, Springfield"},
    {"name": "Downtown Store", "code": "DTN", "address": "220 Market Street, Springfield"},
    {"name": "Overflow Depot", "code": "OVR", "address": "9 Freight Line Road, Shelbyville"},
]

PRODUCTS = [
    {
        "sku": "ELEC-001",
        "name": "Wireless Mouse",
        "category": "Electronics",
        "supplier": "Acme Distribution",
        "cost": "18.50",
        "price": "29.99",
        "reorder": 15,
        "unit": "pcs",
        "description": "Ergonomic 2.4 GHz wireless mouse with USB receiver.",
        "stock": {"MAIN": 42, "DTN": 12},
    },
    {
        "sku": "ELEC-002",
        "name": "Mechanical Keyboard",
        "category": "Electronics",
        "supplier": "Global Tech Supply",
        "cost": "64.00",
        "price": "99.00",
        "reorder": 10,
        "unit": "pcs",
        "description": "Tenkeyless mechanical keyboard with tactile switches.",
        "stock": {"MAIN": 6, "DTN": 2},
    },
    {
        "sku": "ELEC-003",
        "name": '27" QHD Monitor',
        "category": "Electronics",
        "supplier": "Global Tech Supply",
        "cost": "212.00",
        "price": "319.00",
        "reorder": 5,
        "unit": "pcs",
        "description": "27-inch 1440p IPS monitor with height-adjustable stand.",
        "stock": {"MAIN": 4},
    },
    {
        "sku": "ELEC-004",
        "name": "USB-C Hub 7-in-1",
        "category": "Electronics",
        "supplier": "Acme Distribution",
        "cost": "27.75",
        "price": "44.99",
        "reorder": 12,
        "unit": "pcs",
        "description": "HDMI, USB-A, SD and PD pass-through in a compact hub.",
        "stock": {"MAIN": 18, "DTN": 6},
    },
    {
        "sku": "ACC-001",
        "name": "Laptop Sleeve 14”",
        "category": "Accessories",
        "supplier": "Northwind Traders",
        "cost": "11.20",
        "price": "21.50",
        "reorder": 20,
        "unit": "pcs",
        "description": "Water-resistant padded sleeve with accessory pocket.",
        "stock": {"MAIN": 35, "DTN": 9},
    },
    {
        "sku": "ACC-002",
        "name": "Webcam Privacy Cover",
        "category": "Accessories",
        "supplier": "Northwind Traders",
        "cost": "1.40",
        "price": "4.99",
        "reorder": 25,
        "unit": "pcs",
        "description": "Ultra-thin sliding cover for laptop webcams.",
        "stock": {},
    },
    {
        "sku": "ACC-003",
        "name": "Cable Organizer Clips",
        "category": "Accessories",
        "supplier": "Acme Distribution",
        "cost": "3.10",
        "price": "8.50",
        "reorder": 15,
        "unit": "pack",
        "description": "Silicone clips, pack of six, adhesive backed.",
        "stock": {"MAIN": 3},
    },
    {
        "sku": "OFC-001",
        "name": "A4 Paper Ream",
        "category": "Office Supplies",
        "supplier": "Northwind Traders",
        "cost": "4.25",
        "price": "7.99",
        "reorder": 50,
        "unit": "ream",
        "description": "500 sheets of 80 gsm bright white copier paper.",
        "stock": {"MAIN": 120, "DTN": 40},
    },
    {
        "sku": "OFC-002",
        "name": "Gel Pens (Black, 12-pack)",
        "category": "Office Supplies",
        "supplier": "Northwind Traders",
        "cost": "5.60",
        "price": "11.99",
        "reorder": 25,
        "unit": "pack",
        "description": "Quick-dry 0.7 mm gel ink pens.",
        "stock": {"MAIN": 18, "DTN": 7},
    },
    {
        "sku": "OFC-003",
        "name": "Sticky Notes 3x3",
        "category": "Office Supplies",
        "supplier": "Northwind Traders",
        "cost": "2.05",
        "price": "5.49",
        "reorder": 20,
        "unit": "pack",
        "description": "Pastel sticky notes, 100 sheets per pad.",
        "stock": {"MAIN": 55},
    },
    {
        "sku": "OFC-004",
        "name": "Heavy-Duty Stapler",
        "category": "Office Supplies",
        "supplier": "Acme Distribution",
        "cost": "9.80",
        "price": "18.00",
        "reorder": 10,
        "unit": "pcs",
        "description": "Metal stapler rated for 40 sheets.",
        "stock": {},
    },
    {
        "sku": "NET-001",
        "name": "Wi-Fi 6 Router",
        "category": "Networking",
        "supplier": "Global Tech Supply",
        "cost": "78.00",
        "price": "129.00",
        "reorder": 8,
        "unit": "pcs",
        "description": "Dual-band AX3000 router with four Gigabit ports.",
        "stock": {"MAIN": 14, "DTN": 4, "OVR": 3},
    },
    {
        "sku": "NET-002",
        "name": "Cat6 Ethernet Cable 3m",
        "category": "Networking",
        "supplier": "Acme Distribution",
        "cost": "2.35",
        "price": "6.99",
        "reorder": 30,
        "unit": "pcs",
        "description": "Snagless shielded Cat6 patch cable.",
        "stock": {"MAIN": 60, "DTN": 25},
    },
    {
        "sku": "NET-003",
        "name": "8-Port PoE Switch",
        "category": "Networking",
        "supplier": "Global Tech Supply",
        "cost": "56.00",
        "price": "94.00",
        "reorder": 5,
        "unit": "pcs",
        "description": "Unmanaged 8-port switch with 4 PoE+ ports.",
        "stock": {"MAIN": 7},
    },
    {
        "sku": "STO-001",
        "name": "External SSD 1TB",
        "category": "Storage",
        "supplier": "Global Tech Supply",
        "cost": "72.00",
        "price": "119.00",
        "reorder": 10,
        "unit": "pcs",
        "description": "USB-C portable SSD with 1050 MB/s reads.",
        "stock": {"MAIN": 22, "DTN": 5},
    },
    {
        "sku": "STO-002",
        "name": "USB Flash Drive 64GB",
        "category": "Storage",
        "supplier": "Acme Distribution",
        "cost": "4.80",
        "price": "12.99",
        "reorder": 20,
        "unit": "pcs",
        "description": "Compact USB 3.2 flash drive with keyring loop.",
        "stock": {"MAIN": 40, "DTN": 15},
    },
    {
        "sku": "STO-003",
        "name": "SD Card 128GB",
        "category": "Storage",
        "supplier": "Global Tech Supply",
        "cost": "14.25",
        "price": "27.99",
        "reorder": 12,
        "unit": "pcs",
        "description": "UHS-I V30 card for cameras and handhelds.",
        "stock": {"MAIN": 9},
    },
    {
        "sku": "STO-004",
        "name": "HDD 2TB Desktop Drive",
        "category": "Storage",
        "supplier": "Global Tech Supply",
        "cost": "48.00",
        "price": "79.00",
        "reorder": 6,
        "unit": "pcs",
        "description": "7200 RPM desktop hard drive for backups.",
        "stock": {"MAIN": 11, "DTN": 3},
    },
    {
        "sku": "PAN-001",
        "name": "Arabica Coffee Beans (1 kg)",
        "category": "Pantry",
        "supplier": "Northwind Traders",
        "cost": "9.50",
        "price": "18.00",
        "reorder": 8,
        "unit": "kg",
        "measure": "weight",
        "description": "Whole-bean medium roast for the break room.",
        "stock": {"MAIN": 24, "DTN": 6},
    },
    {
        "sku": "PAN-002",
        "name": "Basmati Rice (1 kg)",
        "category": "Pantry",
        "supplier": "Northwind Traders",
        "cost": "1.20",
        "price": "2.50",
        "reorder": 20,
        "unit": "kg",
        "measure": "weight",
        "description": "Long-grain basmati rice for office catering.",
        "stock": {"MAIN": 60, "DTN": 20},
    },
]

# A few outbound movements layered on top of the opening stock.
SALES = [
    ("ELEC-001", "MAIN", 5, "SO-1001"),
    ("OFC-001", "MAIN", 30, "SO-1002"),
    ("STO-001", "MAIN", 4, "SO-1003"),
    ("STO-002", "MAIN", 10, "SO-1004"),
    ("NET-002", "DTN", 15, "SO-1005"),
    ("ELEC-004", "DTN", 3, "SO-1006"),
]


class Command(BaseCommand):
    help = "Create demo categories, suppliers, warehouses, products and movements."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Delete existing inventory data before seeding (users are kept).",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        random.seed(2026)
        User = get_user_model()
        password = os.getenv("DEMO_ADMIN_PASSWORD", "admin12345")
        admin, created = User.objects.get_or_create(
            username="admin",
            defaults={
                "email": "admin@example.com",
                "first_name": "Inventory",
                "last_name": "Admin",
                "is_staff": True,
                "is_superuser": True,
            },
        )
        if created:
            admin.set_password(password)
            admin.save(update_fields=["password"])
        elif not (admin.is_staff and admin.is_superuser):
            admin.is_staff = True
            admin.is_superuser = True
            admin.save(update_fields=["is_staff", "is_superuser"])

        if options["reset"]:
            Memo.objects.all().delete()
            StockMovement.objects.all().delete()
            StockLevel.objects.all().delete()
            Product.objects.all().delete()
            Category.objects.all().delete()
            Supplier.objects.all().delete()
            Warehouse.objects.all().delete()
            self.stdout.write(self.style.WARNING("Existing inventory data deleted."))
        elif Product.objects.exists():
            self.stdout.write(
                self.style.WARNING(
                    "Products already exist. Use --reset to rebuild the demo data."
                )
            )
            return

        categories = {
            name: Category.objects.create(name=name, description=description)
            for name, description in CATEGORIES.items()
        }

        suppliers = {}
        for data in SUPPLIERS:
            suppliers[data["name"]] = Supplier.objects.create(**data)

        warehouses = {}
        for data in WAREHOUSES:
            warehouses[data["code"]] = Warehouse.objects.create(**data)

        products = {}
        for index, data in enumerate(PRODUCTS, start=1):
            product = Product.objects.create(
                sku=data["sku"],
                name=data["name"],
                description=data["description"],
                category=categories[data["category"]],
                supplier=suppliers[data["supplier"]],
                barcode=f"890123{index:06d}",
                unit=data["unit"],
                measure_type=data.get("measure", Product.MeasureType.PIECES),
                cost_price=Decimal(data["cost"]),
                unit_price=Decimal(data["price"]),
                reorder_level=data["reorder"],
            )
            products[product.sku] = product

        # Build opening stock entries first so they can be recorded in
        # chronological order (keeping the running balance chain sensible).
        now = timezone.now()
        planned = []
        day_cycle = [6, 5, 4, 3, 2, 1, 5, 3, 2, 1, 6, 4]
        index = 0
        for data in PRODUCTS:
            product = products[data["sku"]]
            for code, quantity in data["stock"].items():
                occurred = now - timedelta(
                    days=day_cycle[index % len(day_cycle)],
                    hours=random.randint(1, 9),
                    minutes=random.randint(0, 59),
                )
                planned.append(
                    {
                        "occurred_at": occurred,
                        "product": product,
                        "warehouse": warehouses[code],
                        "movement_type": StockMovement.MovementType.IN,
                        "quantity": quantity,
                        "reference": f"GRN-{1000 + index}",
                        "note": "Opening stock receipt",
                    }
                )
                index += 1

        for sku, code, quantity, reference in SALES:
            occurred = now - timedelta(hours=random.randint(1, 8))
            planned.append(
                {
                    "occurred_at": occurred,
                    "product": products[sku],
                    "warehouse": warehouses[code],
                    "movement_type": StockMovement.MovementType.OUT,
                    "quantity": quantity,
                    "reference": reference,
                    "note": "Customer order fulfilment",
                }
            )

        # One stock-take adjustment for realism. The counted quantity is
        # resolved at execution time from the running balance.
        planned.append(
            {
                "occurred_at": now - timedelta(hours=2),
                "product": products["OFC-003"],
                "warehouse": warehouses["MAIN"],
                "movement_type": StockMovement.MovementType.ADJUSTMENT,
                "quantity": 0,
                "reference": "COUNT-2026-03",
                "note": "Quarterly stock take",
            }
        )

        planned.sort(key=lambda item: item["occurred_at"])

        movement_count = 0
        for entry in planned:
            # The adjustment is planned before opening stock exists in memory, so
            # recalculate its counted quantity at execution time.
            if entry["movement_type"] == StockMovement.MovementType.ADJUSTMENT:
                level = StockLevel.objects.filter(
                    product=entry["product"], warehouse=entry["warehouse"]
                ).first()
                entry["quantity"] = max((level.quantity if level else 0) - 2, 0)
            record_stock_movement(**entry, user=admin)
            movement_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Demo data ready: {len(categories)} categories, "
                f"{len(suppliers)} suppliers, {len(warehouses)} warehouses, "
                f"{len(products)} products, {movement_count} movements."
            )
        )
        if created:
            self.stdout.write(
                self.style.SUCCESS(f"Demo login: admin / {password}")
            )
        else:
            self.stdout.write(
                "Admin user already existed; password was left unchanged."
            )
