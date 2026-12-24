from django.test import TestCase
from django.urls import reverse
from .models import City, Customer, Seller, CustomUser


class WorkspaceTest(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(is_superuser=True, username="workspace")
        self.client.force_login(self.user)
        city = City.objects.create(name="Cali", department="Valle del Cauca")
        seller = Seller.objects.create(name="Equipo demo")
        for n, active in enumerate((True, False), 1):
            Customer.objects.create(identification=f"TEST-{n}", name=f"Cliente {n}", city=city,
                                    seller=seller, address="Prueba", created_by=self.user, active=active)

    def test_customer_directory_filters(self):
        url = reverse("master", args=["clientes"])
        response = self.client.get(url, {"q": "Cali", "active": "1"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["counts"], {"total": 2, "active": 1, "inactive": 1})
        self.assertEqual(response.context["page"].paginator.count, 1)
        self.assertContains(response, "Cliente 1")
        self.assertNotContains(response, "Cliente 2")
        self.assertContains(response, "Módulos principales")

    def test_all_directories(self):
        for kind in ("clientes", "productos", "ciudades", "direcciones"):
            self.assertEqual(self.client.get(reverse("master", args=[kind])).status_code, 200)

    def test_master_navigation(self):
        html = self.client.get(reverse("master", args=["clientes"])).content.decode()
        sidebar = html.split('<aside id="app-sidebar"', 1)[1].split("</aside>", 1)[0]
        header = html.split('<header class="workspace-header">', 1)[1].split("</header>", 1)[0]
        for kind in ("clientes", "productos", "ciudades", "direcciones"):
            href = 'href="{}"'.format(reverse("master", args=[kind]))
            self.assertEqual(sidebar.count(href), 1)
            if kind in ("ciudades", "direcciones"):
                self.assertEqual(header.count(href), 1)

        self.assertNotIn(reverse("master", args=["vendedores"]), sidebar + header)
        self.assertIn(reverse("accounts"), sidebar)

    def test_seller_create_edit_and_assign(self):
        url = reverse("master", args=["vendedores"])
        self.assertRedirects(self.client.get(url), reverse("accounts"))
        self.assertEqual(self.client.post(url, {"name": "Ana Ruiz"}).status_code, 403)
        data = {"username": "ana.perez", "profile": "Vendedor", "temporary": "Cielo!5598Claro"}
        self.assertRedirects(self.client.post(reverse("account_new"), data), reverse("accounts"))
        seller = Seller.objects.get(name="Ana Perez")
        edit = reverse("master_edit", args=["vendedores", seller.pk])
        self.assertEqual(self.client.post(edit, {"name": "Otro"}).status_code, 403)
        customers = reverse("master", args=["clientes"])
        form = self.client.get(customers, {"new": 1})
        self.assertContains(form, "Ana Perez")
        self.assertNotContains(form, "Equipo demo")
        data = {"identification": "900.123-4", "name": "Prueba", "city": City.objects.get().pk,
                "seller": seller.pk, "address": "Calle 1", "active": "on"}
        self.assertRedirects(self.client.post(customers, data), customers)
        self.assertEqual(Customer.objects.get(identification="900.123-4").seller_id, seller.pk)
        data["identification"] = "9001234"
        self.assertContains(self.client.post(customers, data), "Ya existe un cliente")
        self.assertEqual(Customer.objects.filter(seller=seller).count(), 1)

    def test_master_duplicates(self):
        customer = Customer.objects.first()
        address = {"customer": customer.pk, "city": customer.city_id, "address": "Calle 1"}
        for kind, data, field in (
            ("productos", {"name": "Panel A", "list_price": "100", "vat_rate": "19"}, "name"),
            ("ciudades", {"name": "Santa Marta", "department": "Magdalena"}, "name"),
            ("direcciones", address, "address"),
        ):
            with self.subTest(kind=kind):
                url = reverse("master", args=[kind])
                self.assertRedirects(self.client.post(url, data), url)
                duplicate = {**data, field: data[field].upper().replace(" ", "  ")}
                self.assertContains(self.client.post(url, duplicate), "Ya existe")
        other = Customer.objects.exclude(pk=customer.pk).get()
        self.assertRedirects(self.client.post(url, {**address, "customer": other.pk}), url)
        data = {"username": "equipo.demo", "profile": "Vendedor", "temporary": "Cielo!5598Claro"}
        self.assertContains(self.client.post(reverse("account_new"), data), "Ese vendedor ya existe")
        self.assertFalse(CustomUser.objects.filter(username="equipo.demo").exists())

    def test_historical_duplicate_names_across_statuses(self):
        from .models import Product

        Product.objects.bulk_create([
            Product(name="Thermogel 150 g", list_price=100),
            Product(name="THERMOGEL  150 G", list_price=50, active=False),
            Product(name="Nevera 10 L", list_price=150),
        ])
        url = reverse("master", args=["productos"])
        self.assertContains(self.client.get(url), "Ver duplicados")
        page = self.client.get(url, {"duplicates": "1"})
        self.assertEqual(page.context["duplicate_groups"], 1)
        self.assertEqual(page.context["page"].paginator.count, 2)
        self.assertContains(page, "Nombre duplicado · 2 registros", count=2)
        self.assertNotContains(page, "Nevera 10 L")
        active = self.client.get(url, {"duplicates": "1", "active": "1"})
        self.assertEqual(active.context["page"].paginator.count, 1)
        self.assertEqual(Product.objects.count(), 3)

