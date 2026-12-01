from django.test import TestCase
from django.urls import reverse
from .models import City, Customer, Seller, CustomUser


class WorkspaceTest(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(username="workspace")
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
        for kind in ("clientes", "productos", "vendedores", "ciudades", "direcciones"):
            self.assertEqual(self.client.get(reverse("master", args=[kind])).status_code, 200)
