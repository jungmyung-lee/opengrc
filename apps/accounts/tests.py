from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.accounts.models import (
    Membership,
    MembershipRoleHistory,
    MembershipStatusHistory,
    Organization,
)
from apps.accounts.services import (
    change_membership_role,
    change_membership_status,
    create_organization_with_admin,
    rehire_membership,
)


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


class OrganizationMembershipTests(TestCase):
    def setUp(self):
        user_model = get_user_model()

        self.user = user_model.objects.create_user(
            username="harshal",
            password="test-password-123",
        )

        self.org1 = Organization.objects.create(name="Organization One")
        self.org2 = Organization.objects.create(name="Organization Two")

    def test_organization_can_be_created(self):
        self.assertEqual(self.org1.name, "Organization One")

    def test_user_can_belong_to_multiple_organizations(self):
        membership1 = Membership.objects.create(
            user=self.user,
            organization=self.org1,
            role=Membership.Role.ADMIN,
        )
        membership2 = Membership.objects.create(
            user=self.user,
            organization=self.org2,
            role=Membership.Role.VIEWER,
        )

        self.assertEqual(self.user.memberships.count(), 2)
        self.assertEqual(membership1.role, Membership.Role.ADMIN)
        self.assertEqual(membership2.role, Membership.Role.VIEWER)

    def test_duplicate_user_organization_membership_is_rejected(self):
        Membership.objects.create(
            user=self.user,
            organization=self.org1,
            role=Membership.Role.ADMIN,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Membership.objects.create(
                    user=self.user,
                    organization=self.org1,
                    role=Membership.Role.VIEWER,
                )

    def test_membership_status_history_can_be_created(self):
        membership = Membership.objects.create(
            user=self.user,
            organization=self.org1,
            role=Membership.Role.ADMIN,
        )

        history = MembershipStatusHistory.objects.create(
            membership=membership,
            old_status=Membership.Status.ACTIVE,
            new_status=Membership.Status.INACTIVE,
            changed_by=membership,
            reason="Test status change",
        )

        self.assertEqual(membership.status_history.count(), 1)
        self.assertEqual(history.reason, "Test status change")


class OrganizationCreationAuditAndUniquenessTests(TestCase):
    def setUp(self):
        self.admin_user = get_user_model().objects.create_user(
            username="organization_admin",
            password="test-password-123",
        )

    def test_creation_trims_name_and_records_first_admin_history(self):
        organization, membership = create_organization_with_admin(
            name="  New Organization  ",
            admin_user=self.admin_user,
        )

        self.assertEqual(organization.name, "New Organization")
        self.assertEqual(membership.role, Membership.Role.ADMIN)
        self.assertEqual(membership.status, Membership.Status.ACTIVE)

        status_history = MembershipStatusHistory.objects.get(
            membership=membership,
        )
        self.assertIsNone(status_history.old_status)
        self.assertEqual(
            status_history.new_status,
            Membership.Status.ACTIVE,
        )
        self.assertEqual(status_history.changed_by, membership)
        self.assertEqual(status_history.reason, "Organization created")

        role_history = MembershipRoleHistory.objects.get(
            membership=membership,
        )
        self.assertIsNone(role_history.old_role)
        self.assertEqual(role_history.new_role, Membership.Role.ADMIN)
        self.assertEqual(role_history.changed_by, membership)
        self.assertEqual(role_history.reason, "Organization created")

    def test_duplicate_organization_name_is_rejected_case_insensitively(self):
        Organization.objects.create(name="Existing Organization")

        with self.assertRaises(ValidationError):
            create_organization_with_admin(
                name="  existing organization  ",
                admin_user=self.admin_user,
            )

        self.assertEqual(
            Organization.objects.filter(
                name__icontains="Existing Organization",
            ).count(),
            1,
        )

    def test_database_rejects_case_insensitive_duplicate_names(self):
        Organization.objects.create(name="Unique Organization")

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Organization.objects.create(
                    name=" unique organization ",
                )

    def test_history_failure_rolls_back_entire_organization_creation(self):
        from unittest.mock import patch

        with patch(
            "apps.accounts.services.MembershipRoleHistory.objects.create",
            side_effect=IntegrityError("Simulated role history failure"),
        ):
            with self.assertRaises(IntegrityError):
                create_organization_with_admin(
                    name="Rollback Audit Organization",
                    admin_user=self.admin_user,
                )

        self.assertFalse(
            Organization.objects.filter(
                name="Rollback Audit Organization",
            ).exists()
        )

        self.assertFalse(
            Membership.objects.filter(
                user=self.admin_user,
            ).exists()
        )

        self.assertEqual(MembershipStatusHistory.objects.count(), 0)
        self.assertEqual(MembershipRoleHistory.objects.count(), 0)


class MembershipStatusServiceTests(TestCase):
    def setUp(self):
        user_model = get_user_model()

        self.admin_user = user_model.objects.create_user(
            username="admin_user",
            password="test-password-123",
        )
        self.viewer_user = user_model.objects.create_user(
            username="viewer_user",
            password="test-password-123",
        )
        self.target_user = user_model.objects.create_user(
            username="target_user",
            password="test-password-123",
        )

        self.organization = Organization.objects.create(name="Service Test Organization")
        self.other_organization = Organization.objects.create(name="Other Organization")

        self.admin_membership = Membership.objects.create(
            user=self.admin_user,
            organization=self.organization,
            role=Membership.Role.ADMIN,
        )
        self.viewer_membership = Membership.objects.create(
            user=self.viewer_user,
            organization=self.organization,
            role=Membership.Role.VIEWER,
        )
        self.target_membership = Membership.objects.create(
            user=self.target_user,
            organization=self.organization,
            role=Membership.Role.VIEWER,
        )

    def test_active_admin_can_deactivate_membership(self):
        result = change_membership_status(
            actor_membership=self.admin_membership,
            target_membership=self.target_membership,
            new_status=Membership.Status.INACTIVE,
            reason="Access no longer required",
        )

        self.target_membership.refresh_from_db()

        self.assertEqual(result.status, Membership.Status.INACTIVE)
        self.assertEqual(
            self.target_membership.status,
            Membership.Status.INACTIVE,
        )

        history = MembershipStatusHistory.objects.get(membership=self.target_membership)
        self.assertEqual(history.old_status, Membership.Status.ACTIVE)
        self.assertEqual(history.new_status, Membership.Status.INACTIVE)
        self.assertEqual(history.changed_by, self.admin_membership)

    def test_viewer_cannot_change_membership_status(self):
        with self.assertRaises(PermissionDenied):
            change_membership_status(
                actor_membership=self.viewer_membership,
                target_membership=self.target_membership,
                new_status=Membership.Status.INACTIVE,
                reason="Test",
            )

    def test_inactive_admin_cannot_change_membership_status(self):
        self.admin_membership.status = Membership.Status.INACTIVE
        self.admin_membership.save(update_fields=["status", "updated_at"])

        with self.assertRaises(PermissionDenied):
            change_membership_status(
                actor_membership=self.admin_membership,
                target_membership=self.target_membership,
                new_status=Membership.Status.INACTIVE,
                reason="Test",
            )

    def test_cross_organization_change_is_rejected(self):
        other_membership = Membership.objects.create(
            user=self.target_user,
            organization=self.other_organization,
            role=Membership.Role.VIEWER,
        )

        with self.assertRaises(PermissionDenied):
            change_membership_status(
                actor_membership=self.admin_membership,
                target_membership=other_membership,
                new_status=Membership.Status.INACTIVE,
                reason="Test",
            )

    def test_leaver_cannot_be_reactivated_through_normal_change(self):
        self.target_membership.status = Membership.Status.LEAVER
        self.target_membership.save(update_fields=["status", "updated_at"])

        with self.assertRaises(ValidationError):
            change_membership_status(
                actor_membership=self.admin_membership,
                target_membership=self.target_membership,
                new_status=Membership.Status.ACTIVE,
                reason="Test",
            )

    def test_empty_reason_is_rejected(self):
        with self.assertRaises(ValidationError):
            change_membership_status(
                actor_membership=self.admin_membership,
                target_membership=self.target_membership,
                new_status=Membership.Status.INACTIVE,
                reason="   ",
            )

    def test_same_status_change_is_rejected(self):
        with self.assertRaises(ValidationError):
            change_membership_status(
                actor_membership=self.admin_membership,
                target_membership=self.target_membership,
                new_status=Membership.Status.ACTIVE,
                reason="Test",
            )

    def test_last_active_admin_cannot_be_deactivated(self):
        with self.assertRaises(ValidationError):
            change_membership_status(
                actor_membership=self.admin_membership,
                target_membership=self.admin_membership,
                new_status=Membership.Status.INACTIVE,
                reason="Testing last Admin protection",
            )

        self.admin_membership.refresh_from_db()
        self.assertEqual(
            self.admin_membership.status,
            Membership.Status.ACTIVE,
        )

    def test_one_of_multiple_active_admins_can_be_deactivated(self):
        second_admin_user = get_user_model().objects.create_user(
            username="second_admin",
            password="test-password-123",
        )
        second_admin = Membership.objects.create(
            user=second_admin_user,
            organization=self.organization,
            role=Membership.Role.ADMIN,
        )

        result = change_membership_status(
            actor_membership=self.admin_membership,
            target_membership=self.admin_membership,
            new_status=Membership.Status.INACTIVE,
            reason="Another Admin remains active",
        )

        self.admin_membership.refresh_from_db()
        self.assertEqual(result.status, Membership.Status.INACTIVE)
        self.assertEqual(self.admin_membership.status, Membership.Status.INACTIVE)
        self.assertEqual(second_admin.status, Membership.Status.ACTIVE)

    def test_viewer_can_be_deactivated(self):
        result = change_membership_status(
            actor_membership=self.admin_membership,
            target_membership=self.viewer_membership,
            new_status=Membership.Status.INACTIVE,
            reason="Viewer access removed",
        )

        self.assertEqual(result.status, Membership.Status.INACTIVE)

    def test_admin_can_deactivate_themselves_if_another_admin_remains(self):
        second_admin_user = get_user_model().objects.create_user(
            username="backup_admin",
            password="test-password-123",
        )
        Membership.objects.create(
            user=second_admin_user,
            organization=self.organization,
            role=Membership.Role.ADMIN,
        )

        result = change_membership_status(
            actor_membership=self.admin_membership,
            target_membership=self.admin_membership,
            new_status=Membership.Status.INACTIVE,
            reason="Admin stepping down",
        )

        self.assertEqual(result.status, Membership.Status.INACTIVE)

    def test_admin_can_rehire_leaver(self):
        self.target_membership.status = Membership.Status.LEAVER
        self.target_membership.save(update_fields=["status", "updated_at"])

        result = rehire_membership(
            actor_membership=self.admin_membership,
            target_membership=self.target_membership,
            reason="Employee rehired",
        )

        self.target_membership.refresh_from_db()

        self.assertEqual(result.status, Membership.Status.ACTIVE)
        self.assertEqual(
            self.target_membership.status,
            Membership.Status.ACTIVE,
        )

        history = MembershipStatusHistory.objects.get(membership=self.target_membership)
        self.assertEqual(history.old_status, Membership.Status.LEAVER)
        self.assertEqual(history.new_status, Membership.Status.ACTIVE)
        self.assertEqual(history.changed_by, self.admin_membership)
        self.assertEqual(history.reason, "Rehire: Employee rehired")

    def test_viewer_cannot_rehire_leaver(self):
        self.target_membership.status = Membership.Status.LEAVER
        self.target_membership.save(update_fields=["status", "updated_at"])

        with self.assertRaises(PermissionDenied):
            rehire_membership(
                actor_membership=self.viewer_membership,
                target_membership=self.target_membership,
                reason="Test rehire",
            )

    def test_cross_organization_rehire_is_rejected(self):
        other_membership = Membership.objects.create(
            user=self.target_user,
            organization=self.other_organization,
            role=Membership.Role.VIEWER,
            status=Membership.Status.LEAVER,
        )

        with self.assertRaises(PermissionDenied):
            rehire_membership(
                actor_membership=self.admin_membership,
                target_membership=other_membership,
                reason="Test rehire",
            )

    def test_non_leaver_cannot_be_rehired(self):
        with self.assertRaises(ValidationError):
            rehire_membership(
                actor_membership=self.admin_membership,
                target_membership=self.target_membership,
                reason="Test rehire",
            )

    def test_rehire_requires_reason(self):
        self.target_membership.status = Membership.Status.LEAVER
        self.target_membership.save(update_fields=["status", "updated_at"])

        with self.assertRaises(ValidationError):
            rehire_membership(
                actor_membership=self.admin_membership,
                target_membership=self.target_membership,
                reason="   ",
            )


class MembershipRoleServiceTests(TestCase):
    def setUp(self):
        user_model = get_user_model()

        self.admin_user = user_model.objects.create_user(
            username="role_admin",
            password="test-password-123",
        )
        self.viewer_user = user_model.objects.create_user(
            username="role_viewer",
            password="test-password-123",
        )
        self.target_user = user_model.objects.create_user(
            username="role_target",
            password="test-password-123",
        )

        self.organization = Organization.objects.create(name="Role Test Organization")
        self.other_organization = Organization.objects.create(name="Other Role Organization")

        self.admin_membership = Membership.objects.create(
            user=self.admin_user,
            organization=self.organization,
            role=Membership.Role.ADMIN,
        )
        self.viewer_membership = Membership.objects.create(
            user=self.viewer_user,
            organization=self.organization,
            role=Membership.Role.VIEWER,
        )
        self.target_membership = Membership.objects.create(
            user=self.target_user,
            organization=self.organization,
            role=Membership.Role.VIEWER,
        )

    def test_active_admin_can_change_membership_role(self):
        result = change_membership_role(
            actor_membership=self.admin_membership,
            target_membership=self.target_membership,
            new_role=Membership.Role.AUDITOR,
            reason="Responsibilities changed",
        )

        self.target_membership.refresh_from_db()

        self.assertEqual(result.role, Membership.Role.AUDITOR)
        self.assertEqual(
            self.target_membership.role,
            Membership.Role.AUDITOR,
        )

        history = MembershipRoleHistory.objects.get(membership=self.target_membership)
        self.assertEqual(history.old_role, Membership.Role.VIEWER)
        self.assertEqual(history.new_role, Membership.Role.AUDITOR)
        self.assertEqual(history.changed_by, self.admin_membership)
        self.assertEqual(history.reason, "Responsibilities changed")

    def test_viewer_cannot_change_membership_role(self):
        with self.assertRaises(PermissionDenied):
            change_membership_role(
                actor_membership=self.viewer_membership,
                target_membership=self.target_membership,
                new_role=Membership.Role.AUDITOR,
                reason="Test",
            )

    def test_inactive_admin_cannot_change_membership_role(self):
        self.admin_membership.status = Membership.Status.INACTIVE
        self.admin_membership.save(update_fields=["status", "updated_at"])

        with self.assertRaises(PermissionDenied):
            change_membership_role(
                actor_membership=self.admin_membership,
                target_membership=self.target_membership,
                new_role=Membership.Role.AUDITOR,
                reason="Test",
            )

    def test_inactive_membership_role_cannot_be_changed(self):
        self.target_membership.status = Membership.Status.INACTIVE
        self.target_membership.save(update_fields=["status", "updated_at"])

        with self.assertRaises(ValidationError):
            change_membership_role(
                actor_membership=self.admin_membership,
                target_membership=self.target_membership,
                new_role=Membership.Role.AUDITOR,
                reason="Test",
            )

    def test_leaver_membership_role_cannot_be_changed(self):
        self.target_membership.status = Membership.Status.LEAVER
        self.target_membership.save(update_fields=["status", "updated_at"])

        with self.assertRaises(ValidationError):
            change_membership_role(
                actor_membership=self.admin_membership,
                target_membership=self.target_membership,
                new_role=Membership.Role.AUDITOR,
                reason="Test",
            )

    def test_cross_organization_role_change_is_rejected(self):
        other_membership = Membership.objects.create(
            user=self.target_user,
            organization=self.other_organization,
            role=Membership.Role.VIEWER,
        )

        with self.assertRaises(PermissionDenied):
            change_membership_role(
                actor_membership=self.admin_membership,
                target_membership=other_membership,
                new_role=Membership.Role.AUDITOR,
                reason="Test",
            )

    def test_invalid_role_is_rejected(self):
        with self.assertRaises(ValidationError):
            change_membership_role(
                actor_membership=self.admin_membership,
                target_membership=self.target_membership,
                new_role="super_admin",
                reason="Test",
            )

    def test_empty_reason_is_rejected(self):
        with self.assertRaises(ValidationError):
            change_membership_role(
                actor_membership=self.admin_membership,
                target_membership=self.target_membership,
                new_role=Membership.Role.AUDITOR,
                reason="   ",
            )

    def test_same_role_change_is_rejected(self):
        with self.assertRaises(ValidationError):
            change_membership_role(
                actor_membership=self.admin_membership,
                target_membership=self.target_membership,
                new_role=Membership.Role.VIEWER,
                reason="Test",
            )

    def test_last_active_admin_cannot_be_demoted(self):
        with self.assertRaises(ValidationError):
            change_membership_role(
                actor_membership=self.admin_membership,
                target_membership=self.admin_membership,
                new_role=Membership.Role.VIEWER,
                reason="Testing last Admin protection",
            )

        self.admin_membership.refresh_from_db()

        self.assertEqual(
            self.admin_membership.role,
            Membership.Role.ADMIN,
        )

    def test_admin_can_be_demoted_if_another_active_admin_exists(self):
        second_admin_user = get_user_model().objects.create_user(
            username="second_role_admin",
            password="test-password-123",
        )
        second_admin = Membership.objects.create(
            user=second_admin_user,
            organization=self.organization,
            role=Membership.Role.ADMIN,
        )

        result = change_membership_role(
            actor_membership=self.admin_membership,
            target_membership=self.admin_membership,
            new_role=Membership.Role.VIEWER,
            reason="Admin responsibilities transferred",
        )

        self.admin_membership.refresh_from_db()

        self.assertEqual(result.role, Membership.Role.VIEWER)
        self.assertEqual(
            self.admin_membership.role,
            Membership.Role.VIEWER,
        )
        self.assertEqual(second_admin.role, Membership.Role.ADMIN)

    def test_failed_role_change_does_not_create_history(self):
        with self.assertRaises(ValidationError):
            change_membership_role(
                actor_membership=self.admin_membership,
                target_membership=self.admin_membership,
                new_role=Membership.Role.VIEWER,
                reason="Last Admin protection test",
            )

        self.assertEqual(MembershipRoleHistory.objects.count(), 0)


class OrganizationCreationServiceTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="organization_admin",
            password="test-password-123",
        )

    def test_organization_is_created_with_active_admin(self):
        organization, membership = create_organization_with_admin(
            name="New Organization",
            admin_user=self.user,
        )

        self.assertEqual(organization.name, "New Organization")
        self.assertEqual(membership.organization, organization)
        self.assertEqual(membership.user, self.user)
        self.assertEqual(membership.role, Membership.Role.ADMIN)
        self.assertEqual(membership.status, Membership.Status.ACTIVE)

    def test_organization_name_is_trimmed(self):
        organization, _ = create_organization_with_admin(
            name="  Trimmed Organization  ",
            admin_user=self.user,
        )

        self.assertEqual(organization.name, "Trimmed Organization")

    def test_empty_organization_name_is_rejected(self):
        with self.assertRaises(ValidationError):
            create_organization_with_admin(
                name="   ",
                admin_user=self.user,
            )

        self.assertEqual(Organization.objects.count(), 0)

    def test_membership_failure_rolls_back_organization(self):
        from unittest.mock import patch

        admin_user = get_user_model().objects.create_user(
            username="rollback_admin",
            email="rollback@example.com",
            password="test-password-123",
        )

        with patch(
            "apps.accounts.services.Membership.objects.create",
            side_effect=IntegrityError("Simulated membership failure"),
        ):
            with self.assertRaises(IntegrityError):
                create_organization_with_admin(
                    name="Rollback Organization",
                    admin_user=admin_user,
                )

        self.assertFalse(Organization.objects.filter(name="Rollback Organization").exists())

    def test_inactive_user_cannot_become_initial_admin(self):
        inactive_user = get_user_model().objects.create_user(
            username="inactive_admin",
            email="inactive@example.com",
            password="test-password-123",
            is_active=False,
        )

        with self.assertRaises(ValidationError):
            create_organization_with_admin(
                name="Invalid Organization",
                admin_user=inactive_user,
            )

        self.assertFalse(Organization.objects.filter(name="Invalid Organization").exists())

    def test_none_user_cannot_become_initial_admin(self):
        with self.assertRaises(ValidationError):
            create_organization_with_admin(
                name="Invalid Organization",
                admin_user=None,
            )

        self.assertEqual(Organization.objects.count(), 0)


class MembershipLookupValidationTests(TestCase):
    def setUp(self):
        user_model = get_user_model()

        self.admin_user = user_model.objects.create_user(
            username="lookup_admin",
            password="test-password-123",
        )
        self.target_user = user_model.objects.create_user(
            username="lookup_target",
            password="test-password-123",
        )

        self.organization = Organization.objects.create(
            name="Lookup Validation Organization",
        )

        self.admin_membership = Membership.objects.create(
            user=self.admin_user,
            organization=self.organization,
            role=Membership.Role.ADMIN,
        )
        self.target_membership = Membership.objects.create(
            user=self.target_user,
            organization=self.organization,
            role=Membership.Role.VIEWER,
        )

    def _call_service(self, service, actor, target):
        if service == change_membership_status:
            return service(
                actor_membership=actor,
                target_membership=target,
                new_status=Membership.Status.INACTIVE,
                reason="Lookup validation test",
            )

        if service == rehire_membership:
            return service(
                actor_membership=actor,
                target_membership=target,
                reason="Lookup validation test",
            )

        return service(
            actor_membership=actor,
            target_membership=target,
            new_role=Membership.Role.AUDITOR,
            reason="Lookup validation test",
        )

    def _services(self):
        return (
            change_membership_status,
            rehire_membership,
            change_membership_role,
        )

    def test_missing_actor_raises_validation_error_in_all_services(self):
        missing_actor_user = get_user_model().objects.create_user(
            username="missing_actor",
            password="test-password-123",
        )

        missing_actor = Membership.objects.create(
            user=missing_actor_user,
            organization=self.organization,
            role=Membership.Role.ADMIN,
        )

        Membership.objects.filter(pk=missing_actor.pk).delete()

        for service in self._services():
            with self.subTest(service=service.__name__):
                with self.assertRaises(ValidationError):
                    self._call_service(
                        service,
                        missing_actor,
                        self.target_membership,
                    )

    def test_missing_target_raises_validation_error_in_all_services(self):
        missing_target_user = get_user_model().objects.create_user(
            username="missing_target",
            password="test-password-123",
        )

        missing_target = Membership.objects.create(
            user=missing_target_user,
            organization=self.organization,
            role=Membership.Role.VIEWER,
        )

        Membership.objects.filter(pk=missing_target.pk).delete()

        for service in self._services():
            with self.subTest(service=service.__name__):
                with self.assertRaises(ValidationError):
                    self._call_service(
                        service,
                        self.admin_membership,
                        missing_target,
                    )

    def test_unsaved_actor_and_target_raise_validation_error(self):
        unsaved_actor = Membership(
            user=self.admin_user,
            organization=self.organization,
            role=Membership.Role.ADMIN,
        )
        unsaved_actor.pk = self.admin_membership.pk

        unsaved_target = Membership(
            user=self.target_user,
            organization=self.organization,
            role=Membership.Role.VIEWER,
        )
        unsaved_target.pk = self.target_membership.pk

        for service in self._services():
            with self.subTest(service=service.__name__, membership="actor"):
                with self.assertRaises(ValidationError):
                    self._call_service(
                        service,
                        unsaved_actor,
                        self.target_membership,
                    )

            with self.subTest(service=service.__name__, membership="target"):
                with self.assertRaises(ValidationError):
                    self._call_service(
                        service,
                        self.admin_membership,
                        unsaved_target,
                    )


class InactiveActorAccountTests(TestCase):
    def setUp(self):
        user_model = get_user_model()

        self.admin_user = user_model.objects.create_user(
            username="inactive_account_admin",
            password="test-password-123",
        )
        self.target_user = user_model.objects.create_user(
            username="inactive_account_target",
            password="test-password-123",
        )

        self.organization = Organization.objects.create(
            name="Inactive Actor Organization",
        )

        self.admin_membership = Membership.objects.create(
            user=self.admin_user,
            organization=self.organization,
            role=Membership.Role.ADMIN,
        )
        self.target_membership = Membership.objects.create(
            user=self.target_user,
            organization=self.organization,
            role=Membership.Role.VIEWER,
        )

    def test_inactive_django_user_cannot_use_any_membership_service(self):
        self.admin_user.is_active = False
        self.admin_user.save(update_fields=["is_active"])

        service_calls = [
            (
                "status",
                lambda: change_membership_status(
                    actor_membership=self.admin_membership,
                    target_membership=self.target_membership,
                    new_status=Membership.Status.INACTIVE,
                    reason="Test",
                ),
            ),
            (
                "rehire",
                lambda: rehire_membership(
                    actor_membership=self.admin_membership,
                    target_membership=self.target_membership,
                    reason="Test",
                ),
            ),
            (
                "role",
                lambda: change_membership_role(
                    actor_membership=self.admin_membership,
                    target_membership=self.target_membership,
                    new_role=Membership.Role.AUDITOR,
                    reason="Test",
                ),
            ),
        ]

        for service_name, service_call in service_calls:
            with self.subTest(service=service_name):
                with self.assertRaises(PermissionDenied):
                    service_call()


class LeaverTransitionServiceTests(TestCase):
    def setUp(self):
        user_model = get_user_model()

        self.admin_user = user_model.objects.create_user(
            username="leaver_test_admin",
            password="test-password-123",
        )
        self.target_user = user_model.objects.create_user(
            username="leaver_test_target",
            password="test-password-123",
        )

        self.organization = Organization.objects.create(
            name="Leaver Transition Organization",
        )

        self.admin_membership = Membership.objects.create(
            user=self.admin_user,
            organization=self.organization,
            role=Membership.Role.ADMIN,
        )
        self.target_membership = Membership.objects.create(
            user=self.target_user,
            organization=self.organization,
            role=Membership.Role.VIEWER,
        )

    def test_active_membership_can_become_leaver(self):
        result = change_membership_status(
            actor_membership=self.admin_membership,
            target_membership=self.target_membership,
            new_status=Membership.Status.LEAVER,
            reason="Employment ended",
        )

        self.target_membership.refresh_from_db()

        self.assertEqual(result.status, Membership.Status.LEAVER)
        self.assertEqual(
            self.target_membership.status,
            Membership.Status.LEAVER,
        )

        history = MembershipStatusHistory.objects.get(
            membership=self.target_membership,
        )
        self.assertEqual(history.old_status, Membership.Status.ACTIVE)
        self.assertEqual(history.new_status, Membership.Status.LEAVER)
        self.assertEqual(history.changed_by, self.admin_membership)
        self.assertEqual(history.reason, "Employment ended")

    def test_inactive_membership_can_become_leaver(self):
        self.target_membership.status = Membership.Status.INACTIVE
        self.target_membership.save(update_fields=["status", "updated_at"])

        result = change_membership_status(
            actor_membership=self.admin_membership,
            target_membership=self.target_membership,
            new_status=Membership.Status.LEAVER,
            reason="Membership closed",
        )

        self.assertEqual(result.status, Membership.Status.LEAVER)

        history = MembershipStatusHistory.objects.get(
            membership=self.target_membership,
        )
        self.assertEqual(history.old_status, Membership.Status.INACTIVE)
        self.assertEqual(history.new_status, Membership.Status.LEAVER)
        self.assertEqual(history.reason, "Membership closed")

    def test_last_active_admin_cannot_become_leaver(self):
        with self.assertRaises(ValidationError):
            change_membership_status(
                actor_membership=self.admin_membership,
                target_membership=self.admin_membership,
                new_status=Membership.Status.LEAVER,
                reason="Admin leaving",
            )

        self.admin_membership.refresh_from_db()

        self.assertEqual(
            self.admin_membership.status,
            Membership.Status.ACTIVE,
        )
        self.assertFalse(
            MembershipStatusHistory.objects.filter(
                membership=self.admin_membership,
            ).exists()
        )

    def test_leaver_transition_requires_reason(self):
        with self.assertRaises(ValidationError):
            change_membership_status(
                actor_membership=self.admin_membership,
                target_membership=self.target_membership,
                new_status=Membership.Status.LEAVER,
                reason="   ",
            )
