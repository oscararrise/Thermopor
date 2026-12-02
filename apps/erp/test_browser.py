import os
from unittest import skipUnless

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.urls import reverse
from playwright.sync_api import sync_playwright


@skipUnless(os.environ.get("RUN_BROWSER_TESTS")=="1","Activar RUN_BROWSER_TESTS=1 con Chromium instalado.")
class BrowserTest(StaticLiveServerTestCase):
    def test_login_and_responsive(self):
        get_user_model().objects.create_user(username="browser",password="example-browser-password")
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.goto(self.live_server_url+reverse("login"))
            page.locator("#id_username").fill("browser")
            page.locator("#id_password").fill("example-browser-password")
            page.get_by_role("button",name="Ingresar").click()
            page.get_by_role("heading",name="Centro de operaciones").wait_for()
            for width in (1440,1280,768,390):
                page.set_viewport_size({"width":width,"height":900})
                page.goto(self.live_server_url+reverse("dashboard"))
                page.get_by_role("heading",name="Centro de operaciones").wait_for()
                self.assertEqual(page.locator(".priority-card").count(),4)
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
                    self.assertTrue(page.locator(".analytics-filters").is_visible())
                    self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"),width+1)
            browser.close()
