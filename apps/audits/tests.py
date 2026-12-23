from django.test import SimpleTestCase

from apps.audits import urls


class AuditsURLConfigTests(SimpleTestCase):
    def test_app_name(self):
        self.assertEqual(urls.app_name, "audits")

    def test_urlpatterns_are_empty(self):
        self.assertEqual(urls.urlpatterns, [])
