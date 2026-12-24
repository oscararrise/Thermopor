from io import BytesIO

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from openpyxl import load_workbook

from .models import City, Customer, CustomUser, DeliveryAddress, Product, Seller


class MasterExportTests(TestCase):
    def setUp(self):
        user = CustomUser.objects.create_user(is_superuser=True, username="export-test")
        self.client.force_login(user)
        city = City.objects.create(name="Cali", department="Valle")
        seller = Seller.objects.create(name="=1+1", user=user)
        customer = Customer.objects.create(name="Cliente", identification="001234", city=city,
                                           address="Calle 1", seller=seller, created_by=user)
        DeliveryAddress.objects.create(customer=customer, city=city, address="Calle 2")
        self.product = Product.objects.create(name="THERMONEVERA 15 LTS", list_price=15378,
                                              vat_rate=19, active=False)

    def download(self, kind):
        url = reverse("master", args=[kind])
        response = self.client.get(url, {"export": "xlsx", "q": "sin-resultados", "active": "1", "page": "2"})
        self.assertEqual(response.status_code, 200)
        self.assertIn(f"thermopor-{kind}.xlsx", response["Content-Disposition"])
        sheet = load_workbook(BytesIO(response.content)).active
        self.assertEqual(sheet.freeze_panes, "A2")
        self.assertEqual(sheet.auto_filter.ref, sheet.dimensions)
        return sheet

    def test_all_directories(self):
        for kind, expected in (("clientes", "Cliente"), ("productos", self.product.name),
                               ("ciudades", "Cali"), ("vendedores", "=1+1"), ("direcciones", "Calle 2")):
            with self.subTest(kind=kind):
                url = reverse("master", args=[kind])
                pages = [reverse("accounts")] if kind == "vendedores" else [url, url + "?new=1"]
                for page in pages:
                    self.assertContains(self.client.get(page), f'href="{url}?export=xlsx"')
                sheet = self.download(kind)
                self.assertEqual(sheet["A2"].value, expected)
                self.assertEqual(sheet["A2"].data_type, "s")
                if kind == "clientes":
                    self.assertEqual(sheet["B2"].value, "001234")
                if kind == "productos":
                    self.assertEqual(sheet["C2"].value, 15378)
                    self.assertAlmostEqual(sheet["D2"].value, 0.19)
                    self.assertEqual(sheet["D2"].number_format, "0.00%")
                    self.assertEqual(sheet["E2"].value, "Inactivo")

    def test_full_directory(self):
        City.objects.bulk_create([City(name=f"Ciudad {i}", department="Valle") for i in range(30)])
        self.assertEqual(self.download("ciudades").max_row, 32)
        self.client.logout()
        url = reverse("master", args=["clientes"])
        self.assertEqual(self.client.get(url, {"export": "xlsx"}).status_code, 302)

    def test_product_duplicate_across_statuses(self):
        url = reverse("master", args=["productos"])
        data = {"name": "thermonevera  15 LTS", "list_price": "5", "vat_rate": "19", "active": "on"}
        self.assertContains(self.client.post(url, data), "Ya existe un producto")
        with self.assertRaises(ValidationError):
            Product.objects.create(name="THERMO\u200bNEVERA 15 LTS", list_price=5)
        self.assertEqual(Product.objects.count(), 1)
        other = Product.objects.create(name="Otro", list_price=1)
        edit = reverse("master_edit", args=["productos", other.pk])
        self.assertContains(self.client.post(edit, data), "Ya existe un producto")
        data["name"] = other.name
        self.assertRedirects(self.client.post(edit, data), url)

