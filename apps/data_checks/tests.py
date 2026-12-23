from django.test import SimpleTestCase

from apps.data_checks import urls


class DataChecksURLConfigTests(SimpleTestCase):
    def test_app_name(self):
        self.assertEqual(urls.app_name, "data_checks")

    def test_urlpatterns_are_empty(self):
        self.assertEqual(urls.urlpatterns, [])
