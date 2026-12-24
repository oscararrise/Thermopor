import os
from unittest import skipUnless

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import sync_playwright

from .models import City, Customer, InvoiceReference, Order, OrderItem, Product, Seller


@skipUnless(os.environ.get("RUN_BROWSER_TESTS")=="1","Activar RUN_BROWSER_TESTS=1 con Chromium instalado.")
class BrowserTest(StaticLiveServerTestCase):
    def test_login_and_responsive(self):
        get_user_model().objects.create_user(is_superuser=True, username="browser",password="example-browser-password")
        user=get_user_model().objects.get(username="browser")
        city=City.objects.create(name="Cali",department="Valle")
        seller=Seller.objects.create(name="Vendedor demo")
        customer=Customer.objects.create(identification="001",name="Cliente demo",address="Calle 1",city=city,seller=seller,created_by=user)
        product=Product.objects.create(name="Panel demo",list_price=100,vat_rate=19)
        order=Order.objects.create(
            number=1,customer=customer,customer_identification=customer.identification,
            customer_name=customer.name,delivery_address=customer.address,delivery_city=city,
            seller=seller,status="INVOICED",subtotal=100,vat=19,total=119,
            created_by=user,updated_by=user,
        )
        OrderItem.objects.create(
            order=order,product=product,product_code=str(product.code),
            product_name=product.name,quantity=1,unit_price=100,vat_rate=19,
            subtotal=100,vat=19,total=119,
        )
        InvoiceReference.objects.create(
            order=order,number="FV-BROWSER",date=timezone.localdate(),user=user,
        )
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE"))
            page=browser.new_page()
            page.goto(self.live_server_url+reverse("login"))
            page.locator("#id_username").fill("browser")
            page.locator("#id_password").fill("example-browser-password")
            page.get_by_role("button",name="Ingresar").click()
            page.get_by_role("heading",name="Centro de operaciones").wait_for()
            page.goto(self.live_server_url + reverse("account_new"))
            self.assertEqual(page.locator("form.card .fields input:visible, form.card .fields select:visible").count(), 3)
            self.assertEqual(page.locator("#id_seller").count(), 0)
            for width in (1440,1280,768,390):
                page.set_viewport_size({"width":width,"height":900})
                page.goto(self.live_server_url+reverse("dashboard"))
                page.get_by_role("heading",name="Centro de operaciones").wait_for()
                self.assertEqual(page.locator('.priority-grid[aria-label="Colas de trabajo"] .priority-card').count(),4)
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"),width+1)
                if width<=900:
                    toggle=page.get_by_role("button",name="Mostrar u ocultar navegación")
                    toggle.click()
                    page.locator("#app-sidebar").wait_for(state="visible")
                    page.keyboard.press("Escape")
                    page.locator("#app-sidebar").wait_for(state="hidden")
                else:
                    page.locator("#app-sidebar").wait_for(state="visible")
                page.set_viewport_size({"width":width,"height":900})
                page.goto(self.live_server_url+reverse("order_new"))
                page.get_by_role("heading",name="Nuevo pedido").wait_for()
                previous=page.locator("#line-list .line").count()
                page.get_by_role("button",name="Agregar producto").click()
                self.assertEqual(page.locator("#line-list .line").count(),previous+1)
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"),width+1)
                for route,title in (
                    ("analytics","Dashboard comercial"),
                    ("operations_analytics","Dashboard operativo"),
                ):
                    page.goto(self.live_server_url+reverse(route))
                    page.get_by_role("heading",name=title).wait_for()
                    disclosure=page.locator(".filter-disclosure")
                    self.assertTrue(disclosure.is_visible())
                    disclosure.locator("summary").evaluate("(element) => element.scrollIntoView({block: 'center'})")
                    disclosure.locator("summary").click()
                    self.assertTrue(page.locator(".analytics-filters").is_visible())
                    self.assertTrue(page.locator(".primary-kpis").is_visible())
                    self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"),width+1)
                    if route=="analytics":
                        # Chart.js hides the HTML fallback after rendering the canvas.
                        panel = page.locator('[data-type="doughnut"]').filter(
                            has=page.locator(".chart-donut")).first
                        canvas = panel.locator("canvas")
                        if canvas.is_visible():
                            self.assertTrue(canvas.evaluate(
                                "(el) => !!window.Chart?.getChart(el)?.data.datasets[0].data.length"))
                        else:
                            self.assertTrue(panel.locator(".chart-donut").is_visible())
            for width in (320, 390, 768):
                page.set_viewport_size({"width":width, "height":840})
                for path in (reverse("plan"), reverse("inventory"), reverse("production"),
                             reverse("production_report"), reverse("master", args=["productos"]),
                             reverse("reports"), reverse("remittance", args=[order.pk])):
                    with self.subTest(width=width, path=path):
                        response = page.goto(self.live_server_url + path)
                        self.assertEqual(response.status, 200)
                        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width + 1)
                page.goto(self.live_server_url + reverse("order", args=[order.pk]))
                page.locator('input[name="reason"]').fill("Prueba de cancelación")
                page.once("dialog", lambda dialog: dialog.dismiss())
                page.get_by_role("button", name="Regresar a Para facturar").click()
                page.reload()
                self.assertEqual(page.locator(".pill[data-state=INVOICED]").count(), 1)
            browser.close()
        order.refresh_from_db()
        self.assertEqual(order.status, "INVOICED")


    def test_order_form_search_and_responsive_table(self):
        user=get_user_model().objects.create_user(is_superuser=True, username="order-browser",password="example-browser-password")
        city=City.objects.create(name="Cali",department="Valle")
        seller=Seller.objects.create(name="Vendedor demo")
        customer=Customer.objects.create(identification="001234",name="Álvaro",address="Calle 1",city=city,seller=seller,created_by=user)
        Customer.objects.create(identification="009876",name="Beatriz",address="Calle 2",city=city,seller=seller,created_by=user)
        product=Product.objects.create(name="Panel demo",list_price=100,vat_rate=19)
        Product.objects.create(name="Otro panel azul",list_price=150,vat_rate=19)
        Product.objects.create(name="Nevera",list_price=250,vat_rate=19)
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE"))
            page=browser.new_page()
            page.goto(self.live_server_url+reverse("login"))
            page.locator("#id_username").fill("order-browser")
            page.locator("#id_password").fill("example-browser-password")
            page.get_by_role("button",name="Ingresar").click()
            page.get_by_role("heading",name="Centro de operaciones").wait_for()
            for width in (1440,1280,768,390):
                with self.subTest(width=width):
                    page.set_viewport_size({"width":width,"height":900})
                    page.goto(self.live_server_url+reverse("order_new"))
                    page.locator("#customer-search").wait_for(state="visible")
                    if width <= 760:
                        self.assertTrue(page.locator(".line-mobile-label").first.is_visible())
                        self.assertTrue(page.locator(".order-lines").evaluate(
                            "(table) => table.scrollWidth <= table.parentElement.clientWidth + 1"))
                    page.locator("#customer-search").fill("alvaro")
                    self.assertEqual(page.locator("#id_customer option").count(),2)
                    page.locator("#customer-search").fill("001234")
                    page.locator("#customer-search").press("Enter")
                    page.wait_for_function("document.querySelector('#customer-nit').value === '001234'")
                    self.assertEqual(page.locator("#id_customer").input_value(),str(customer.pk))
                    self.assertEqual(page.locator("#id_delivery_address").input_value(),"Calle 1")
                    self.assertTrue(page.locator("#locked-driver").is_disabled())
                    self.assertTrue(page.locator("#locked-invoice").is_disabled())
                    field=page.locator("#id_lines-0-product-search")
                    results=page.locator("#id_lines-0-product-search-results")
                    field.scroll_into_view_if_needed()
                    height=page.locator("#line-list .line").first.bounding_box()["height"]
                    field.press_sequentially("ane")
                    self.assertTrue(results.is_visible())
                    self.assertEqual(results.get_by_role("option").count(),2)
                    self.assertEqual(page.locator("#line-list .line").first.bounding_box()["height"],height)
                    field.press_sequentially("l d")
                    self.assertEqual(results.get_by_role("option").count(),1)
                    self.assertIn(product.name,results.inner_text())
                    field.press("Enter")
                    self.assertEqual(page.evaluate("document.activeElement.id"),"id_lines-0-quantity")
                    page.wait_for_function("Number(document.querySelector('#id_lines-0-unit_price').value) === 100")
                    page.locator("#id_lines-0-quantity").fill("3")
                    page.locator("#id_lines-0-quantity").press("Enter")
                    self.assertEqual(page.evaluate("document.activeElement.id"),"id_lines-0-unit_price")
                    self.assertIn("300",page.locator(".line-total").first.text_content())
                    page.locator("#id_includes_vat").check()
                    self.assertIn("357",page.locator("#preview-total").text_content())
                    page.locator("#id_lines-0-unit_price").fill("200")
                    self.assertIn("600",page.locator(".line-total").first.text_content())
                    before=page.locator("#line-list .line").count()
                    page.get_by_role("button",name="Agregar producto").click()
                    self.assertEqual(page.locator("#line-list .line").count(),before+1)
                    added=page.locator("#line-list .line").last
                    search=added.get_by_role("combobox")
                    self.assertTrue(search.is_visible())
                    search.fill("zul")
                    added.get_by_role("option",name="Otro panel azul").click()
                    search.press("Enter")
                    self.assertEqual(page.evaluate("document.activeElement.name"),f"lines-{before}-quantity")
                    self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"),width+1)
            browser.close()

    def test_seller_phone(self):
        from django.contrib.auth.models import Group
        user = get_user_model().objects.create_user(username="mobile", password="example-browser-password")
        user.groups.add(Group.objects.get_or_create(name="Vendedor")[0])
        seller = Seller.objects.create(name="Zona móvil", user=user)
        city = City.objects.create(name="Cali", department="Valle")
        popayan = City.objects.create(name="Popayán", department="Cauca")
        customer = Customer.objects.create(identification="444", name="Cliente", city=city,
                                           address="Calle 1", seller=seller, created_by=user)
        order = Order.objects.create(number=1, customer=customer, customer_name=customer.name,
            customer_identification="444", delivery_address="Calle 1", delivery_city=city,
            seller=seller, created_by=user, updated_by=user)
        product = Product.objects.create(name="Caja móvil", list_price=100, vat_rate=19)
        OrderItem.objects.create(order=order, product=product, product_name=product.name,
            product_code=str(product.code), quantity=1, unit_price=100, subtotal=100, vat=19, total=119)
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE"))
            page = browser.new_page(viewport={"width": 390, "height": 844})
            page.goto(self.live_server_url + reverse("login"))
            page.locator("#id_username").fill("mobile")
            page.locator("#id_password").fill("example-browser-password")
            page.get_by_role("button", name="Ingresar").click()
            page.get_by_role("heading", name="Mis pedidos del mes").wait_for()
            self.assertEqual(page.locator('a[href="/usuarios/"]').count(), 0)
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
            self.assertEqual(page.locator(".priority-grid a.priority-card").count(), 6)
            page.locator('.priority-card[data-code="ORDER"]').click()
            self.assertEqual(page.locator('select[name="state"]').input_value(), "ORDER")
            self.assertEqual(page.locator("tbody [data-state=ORDER]").count(), 1)
            for direction in ("ascending", "descending"):
                page.locator("thead a", has_text="Cliente").click()
                self.assertEqual(page.locator("th[aria-sort]").get_attribute("aria-sort"), direction)
                self.assertEqual(page.locator("tbody [data-state=ORDER]").count(), 1)
                self.assertIn("state=ORDER", page.url)
            page.goto(self.live_server_url + reverse("order_new"))
            self.assertTrue(page.locator("#id_seller").is_disabled())
            page.locator("#id_purchase_order").fill("OC-22")
            page.locator("#id_lines-0-product-search").fill(product.name)
            page.locator("#id_lines-0-product-search").press("Enter")
            page.locator("#id_lines-0-quantity").fill("5")
            page.locator("#open-customer").click()
            page.locator("#id_new-identification").fill("09.542-8")
            page.locator("#id_new-name").fill("Almacén Sur")
            page.locator("#id_new-address").fill("Calle 20")
            picker = page.locator("#id_new-city-search")
            picker.fill("pop")
            results = page.locator("#id_new-city-search-results [role=option]")
            self.assertEqual(results.count(), 1)
            self.assertEqual(results.first.inner_text(), "Popayán / Cauca")
            results.first.click()
            self.assertEqual(page.locator("#id_new-city").input_value(), str(popayan.pk))
            picker.press("Enter")
            self.assertEqual(page.evaluate("document.activeElement.id"), "id_new-phone")
            page.get_by_role("button", name="Guardar y seleccionar").click()
            page.wait_for_function("document.querySelector('#customer-nit').value === '09.542-8'")
            self.assertEqual(page.locator("#id_purchase_order").input_value(), "OC-22")
            self.assertEqual(page.locator("#id_lines-0-quantity").input_value(), "5")
            self.assertEqual(page.locator("#id_lines-0-product").input_value(), str(product.pk))
            page.locator("#customer-search").fill("almacen")
            self.assertEqual(page.locator("#customer-results [role=option]").count(), 1)
            page.locator("#customer-search").fill("")
            self.assertEqual(page.locator("#customer-results [role=option]").count(), 2)
            page.locator("#customer-search").fill("095428")
            with page.expect_response(lambda res: "/datos/cliente/" in res.url) as refresh:
                page.locator("#customer-results [role=option]").filter(has_text="Almacén Sur").click()
            refresh.value.finished()
            page.wait_for_function("document.querySelector('#id_delivery_city').value === '"+str(popayan.pk)+"'")
            self.assertEqual(page.locator("#id_delivery_address").input_value(), "Calle 20")
            delivery = page.locator("#id_delivery_city-search")
            self.assertEqual(delivery.input_value(), "Popayán / Cauca")
            delivery.fill("OPAyan")
            self.assertEqual(page.locator("#id_delivery_city-search-results [role=option]").count(), 1)
            delivery.fill("")
            self.assertEqual(page.locator("#id_delivery_city-search-results [role=option]").count(), 2)
            delivery.fill("cal")
            delivery.press("Enter")
            self.assertEqual(page.evaluate("document.activeElement.id"), "id_phone")
            self.assertEqual(page.locator("#id_delivery_city").input_value(), str(city.pk))
            page.goto(self.live_server_url + reverse("order", args=[order.pk]))
            self.assertIn("Productos solicitados", page.locator("body").inner_text())
            page.get_by_role("heading", name="Productos solicitados").wait_for()
            self.assertTrue(page.locator(".order-summary tbody").get_by_text("Caja móvil").is_visible())
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
            page.get_by_role("link", name="Editar pedido").click()
            self.assertTrue(page.locator("#id_seller").is_disabled())
            self.assertTrue(page.get_by_role("button", name="Guardar cambios").is_visible())
            self.assertEqual(page.locator('form[action*="/estado/"]').count(), 0)
            page.locator(".account-menu summary").click()
            page.get_by_role("button", name="Cerrar sesión").click()
            page.wait_for_url(self.live_server_url + reverse("login"))
            page.get_by_role("heading", name="Iniciar sesión").wait_for()
            page.goto(self.live_server_url + reverse("logout"))
            page.get_by_role("heading", name="Iniciar sesión").wait_for()
            browser.close()

