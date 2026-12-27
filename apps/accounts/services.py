from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models.functions import Lower, Trim

from apps.accounts.models import (
    Membership,
    MembershipRoleHistory,
    MembershipStatusHistory,
    Organization,
)


def _get_membership_organization_id(membership, label):
    if not isinstance(membership, Membership) or membership.pk is None or membership._state.adding:
        raise ValidationError(f"{label} membership must be a saved Membership.")

    try:
        return Membership.objects.values_list(
            "organization_id",
            flat=True,
        ).get(pk=membership.pk)
    except Membership.DoesNotExist as exc:
        raise ValidationError(f"{label} membership does not exist.") from exc


def _lock_memberships(*membership_ids):
    """Lock membership rows in deterministic primary-key order."""
    locked_memberships = {}

    for membership_id in sorted(set(membership_ids)):
        membership = Membership.objects.select_for_update().filter(pk=membership_id).first()

        if membership is not None:
            locked_memberships[membership_id] = membership

    return locked_memberships


@transaction.atomic
def create_organization_with_admin(*, name, admin_user):
    if not name or not name.strip():
        raise ValidationError("Organization name is required.")

    if not admin_user or not admin_user.is_active:
        raise ValidationError("An active user is required.")

    normalized_name = name.strip()

    duplicate_exists = (
        Organization.objects.annotate(
            normalized_name=Lower(Trim("name")),
        )
        .filter(normalized_name=normalized_name.lower())
        .exists()
    )

    if duplicate_exists:
        raise ValidationError("An organization with this name already exists.")

    try:
        with transaction.atomic():
            organization = Organization.objects.create(
                name=normalized_name,
            )
    except IntegrityError as exc:
        raise ValidationError("An organization with this name already exists.") from exc

    admin_membership = Membership.objects.create(
        user=admin_user,
        organization=organization,
        role=Membership.Role.ADMIN,
        status=Membership.Status.ACTIVE,
    )

    MembershipStatusHistory.objects.create(
        membership=admin_membership,
        old_status=None,
        new_status=Membership.Status.ACTIVE,
        changed_by=admin_membership,
        reason="Organization created",
    )

    MembershipRoleHistory.objects.create(
        membership=admin_membership,
        old_role=None,
        new_role=Membership.Role.ADMIN,
        changed_by=admin_membership,
        reason="Organization created",
    )

    return organization, admin_membership


@transaction.atomic
def change_membership_status(
    *,
    actor_membership,
    target_membership,
    new_status,
    reason,
):
    # Serialize membership changes within this organization.
    target_org_id = _get_membership_organization_id(
        target_membership,
        "Target",
    )

    actor_org_id = _get_membership_organization_id(
        actor_membership,
        "Actor",
    )

    if actor_org_id != target_org_id:
        raise PermissionDenied("You cannot modify membership in another organization.")

    Organization.objects.select_for_update().get(pk=target_org_id)

    # Lock and retrieve fresh records from the database.
    locked_memberships = _lock_memberships(
        actor_membership.pk,
        target_membership.pk,
    )

    actor = locked_memberships.get(actor_membership.pk)
    target = locked_memberships.get(target_membership.pk)

    if actor is None or target is None:
        raise ValidationError("Actor or target membership does not exist.")

    if not actor.user.is_active:
        raise PermissionDenied("Inactive user accounts cannot perform membership changes.")

    # The actor must be an active Admin.
    if actor.status != Membership.Status.ACTIVE or actor.role != Membership.Role.ADMIN:
        raise PermissionDenied("Only an active Admin can change membership status.")

    # Both memberships must belong to the same organization.
    if actor.organization_id != target.organization_id:
        raise PermissionDenied("You cannot modify membership in another organization.")

    # Ordinary changes cannot reactivate a LEAVER.
    if target.status == Membership.Status.LEAVER:
        raise ValidationError("A LEAVER membership requires an explicit rehire.")

    if target.status not in (
        Membership.Status.ACTIVE,
        Membership.Status.INACTIVE,
    ):
        raise ValidationError("Invalid current membership status.")

    if new_status not in (
        Membership.Status.ACTIVE,
        Membership.Status.INACTIVE,
        Membership.Status.LEAVER,
    ):
        raise ValidationError("Invalid status transition.")

    if not reason or not reason.strip():
        raise ValidationError("A reason is required for a status change.")

    if target.status == new_status:
        raise ValidationError("Membership already has this status.")

    # An organization must always retain at least one active Admin.
    if (
        target.role == Membership.Role.ADMIN
        and target.status == Membership.Status.ACTIVE
        and new_status != Membership.Status.ACTIVE
    ):
        active_admin_count = Membership.objects.filter(
            organization_id=target.organization_id,
            role=Membership.Role.ADMIN,
            status=Membership.Status.ACTIVE,
        ).count()

        if active_admin_count <= 1:
            raise ValidationError("An organization must have at least one active Admin.")

    old_status = target.status
    target.status = new_status
    target.save(update_fields=["status", "updated_at"])

    MembershipStatusHistory.objects.create(
        membership=target,
        old_status=old_status,
        new_status=new_status,
        changed_by=actor,
        reason=reason.strip(),
    )

    return target


@transaction.atomic
def rehire_membership(
    *,
    actor_membership,
    target_membership,
    reason,
):
    # Lock the organization first.
    target_org_id = _get_membership_organization_id(
        target_membership,
        "Target",
    )

    actor_org_id = _get_membership_organization_id(
        actor_membership,
        "Actor",
    )

    if actor_org_id != target_org_id:
        raise PermissionDenied("You cannot modify membership in another organization.")

    Organization.objects.select_for_update().get(pk=target_org_id)

    locked_memberships = _lock_memberships(
        actor_membership.pk,
        target_membership.pk,
    )

    actor = locked_memberships.get(actor_membership.pk)
    target = locked_memberships.get(target_membership.pk)

    if actor is None or target is None:
        raise ValidationError("Actor or target membership does not exist.")

    if not actor.user.is_active:
        raise PermissionDenied("Inactive user accounts cannot perform membership changes.")

    if actor.status != Membership.Status.ACTIVE or actor.role != Membership.Role.ADMIN:
        raise PermissionDenied("Only an active Admin can rehire a membership.")

    if actor.organization_id != target.organization_id:
        raise PermissionDenied("You cannot modify membership in another organization.")

    if target.status != Membership.Status.LEAVER:
        raise ValidationError("Only a LEAVER membership can be rehired.")

    if not reason or not reason.strip():
        raise ValidationError("A reason is required for rehire.")

    old_status = target.status
    target.status = Membership.Status.ACTIVE
    target.save(update_fields=["status", "updated_at"])

    MembershipStatusHistory.objects.create(
        membership=target,
        old_status=old_status,
        new_status=Membership.Status.ACTIVE,
        changed_by=actor,
        reason=f"Rehire: {reason.strip()}",
    )

    return target


@transaction.atomic
def change_membership_role(
    *,
    actor_membership,
    target_membership,
    new_role,
    reason,
):
    # Serialize membership changes within this organization.
    target_org_id = _get_membership_organization_id(
        target_membership,
        "Target",
    )

    actor_org_id = _get_membership_organization_id(
        actor_membership,
        "Actor",
    )

    if actor_org_id != target_org_id:
        raise PermissionDenied("You cannot modify membership in another organization.")

    Organization.objects.select_for_update().get(pk=target_org_id)

    # Lock and retrieve fresh records from the database.
    locked_memberships = _lock_memberships(
        actor_membership.pk,
        target_membership.pk,
    )

    actor = locked_memberships.get(actor_membership.pk)
    target = locked_memberships.get(target_membership.pk)

    if actor is None or target is None:
        raise ValidationError("Actor or target membership does not exist.")

    if not actor.user.is_active:
        raise PermissionDenied("Inactive user accounts cannot perform membership changes.")

    # The actor must be an active Admin.
    if actor.status != Membership.Status.ACTIVE or actor.role != Membership.Role.ADMIN:
        raise PermissionDenied("Only an active Admin can change membership roles.")

    # Both memberships must belong to the same organization.
    if actor.organization_id != target.organization_id:
        raise PermissionDenied("You cannot modify membership in another organization.")

    # Only ACTIVE memberships can have their roles changed.
    if target.status != Membership.Status.ACTIVE:
        raise ValidationError("Only ACTIVE memberships can have their roles changed.")

    if new_role not in Membership.Role.values:
        raise ValidationError("Invalid membership role.")

    if not reason or not reason.strip():
        raise ValidationError("A reason is required for a role change.")

    if target.role == new_role:
        raise ValidationError("Membership already has this role.")

    # An organization must always retain at least one active Admin.
    if target.role == Membership.Role.ADMIN and new_role != Membership.Role.ADMIN:
        active_admin_count = Membership.objects.filter(
            organization_id=target.organization_id,
            role=Membership.Role.ADMIN,
            status=Membership.Status.ACTIVE,
        ).count()

        if active_admin_count <= 1:
            raise ValidationError("An organization must have at least one active Admin.")

    old_role = target.role
    target.role = new_role
    target.save(update_fields=["role", "updated_at"])

    MembershipRoleHistory.objects.create(
        membership=target,
        old_role=old_role,
        new_role=new_role,
        changed_by=actor,
        reason=reason.strip(),
    )

    return target
