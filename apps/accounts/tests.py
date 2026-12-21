from django.contrib.auth import get_user_model
from django.test import TestCase


class UserModelTests(TestCase):
    def test_custom_user_model_is_configured(self):
        user_model = get_user_model()

        self.assertEqual(user_model.__name__, "User")
        self.assertEqual(user_model._meta.db_table, "accounts_user")

    def test_user_can_be_created(self):
        user_model = get_user_model()

        user = user_model.objects.create_user(
            username="testuser",
            email="test@example.com",
            password="test-password-123",
        )

        self.assertEqual(user.username, "testuser")
        self.assertTrue(user.check_password("test-password-123"))
