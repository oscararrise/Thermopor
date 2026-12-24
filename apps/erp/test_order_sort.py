from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import City, Customer, Order, Seller


class OrderSortingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="sort-admin", is_superuser=True)
        city = City.objects.create(name="Cali", department="Valle")
        for number, name, agent, status in (
            (1, "Zeta", "Ana", "ORDER"),
            (2, "Álamo", "Zoe", "INVOICED"),
            (3, "beta", "Carlos", "CANCELLED"),
        ):
            seller = Seller.objects.create(name=agent)
            customer = Customer.objects.create(name=name, identification=str(number), seller=seller,
                                               city=city, address="Calle 1", created_by=cls.user)
            order = Order.objects.create(number=number, customer=customer, seller=seller, status=status,
                                         customer_name=name, customer_identification=str(number),
                                         delivery_address="Calle 1", delivery_city=city,
                                         created_by=cls.user, updated_by=cls.user)
            Order.objects.filter(pk=order.pk).update(created_at=timezone.now() - timedelta(days=number))

    def setUp(self):
        self.client.force_login(self.user)

    def numbers(self, **filters):
        response = self.client.get(reverse("orders"), filters)
        self.assertEqual(response.status_code, 200)
        return [o.number for o in response.context["page"]]

    def test_directions_and_filters(self):
        for column, expected in (("cliente", [2, 3, 1]), ("vendedor", [1, 3, 2]),
                                 ("fecha", [3, 2, 1]), ("estado", [3, 2, 1])):
            self.assertEqual(self.numbers(sort=column), expected)
            self.assertEqual(self.numbers(sort="-" + column), expected[::-1])
        self.assertEqual(self.numbers(sort="cliente", state="ORDER"), [1])
        self.assertEqual(self.numbers(sort="unknown"), [1, 2, 3])

    def test_sort_before_pagination(self):
        order = Order.objects.get(number=1)
        for n in range(4, 30):
            order.pk = None
            order.number = n
            order.customer_name = f"Grupo {30-n:02d}"
            order.save()
        response = self.client.get(reverse("orders"), {"sort": "cliente", "q": "Grupo"})
        self.assertContains(response, "page=2&amp;sort=cliente&amp;q=Grupo")
        self.assertEqual([o.number for o in response.context["page"]], list(range(29, 4, -1)))
        self.assertEqual(self.numbers(sort="cliente", q="Grupo", page=2), [4])
