from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.http import Http404
from django.utils import timezone

from apps.accounts.models import Membership, Organization
from apps.accounts.permissions import can_membership
from apps.audits.models import Project, ProjectAssignment, ProjectType


@transaction.atomic
def create_project(
    *,
    actor_membership,
    project_type,
    name,
    period_start=None,
    period_end=None,
    custom_fields=None,
):
    """Create a project within the actor's active organization."""

    # Verify that the supplied objects are saved model instances.
    if (
        not isinstance(actor_membership, Membership)
        or actor_membership.pk is None
        or actor_membership._state.adding
    ):
        raise ValidationError("A saved actor membership is required.")

    if (
        not isinstance(project_type, ProjectType)
        or project_type.pk is None
        or project_type._state.adding
    ):
        raise ValidationError("A saved project type is required.")

    # Find the actor's organization using a fresh database lookup.
    organization_id = (
        Membership.objects.filter(pk=actor_membership.pk)
        .values_list("organization_id", flat=True)
        .first()
    )

    if organization_id is None:
        raise ValidationError("Actor membership does not exist.")

    # Follow the existing account-service locking convention.
    Organization.objects.select_for_update().get(pk=organization_id)

    actor = (
        Membership.objects.select_for_update()
        .select_related("user")
        .filter(pk=actor_membership.pk)
        .first()
    )

    if actor is None or actor.organization_id != organization_id:
        raise ValidationError("Actor membership is invalid.")

    if actor.status != Membership.Status.ACTIVE or not actor.user.is_active:
        raise PermissionDenied("Inactive memberships cannot create projects.")

    # Reuse the existing centralized permission matrix.
    if not can_membership(actor, "create_projects"):
        raise PermissionDenied("You cannot create projects.")

    # Fetch the project type from the database.
    verified_project_type = (
        ProjectType.objects.select_for_update()
        .filter(
            pk=project_type.pk,
            organization_id=actor.organization_id,
        )
        .first()
    )
    if verified_project_type is None:
        raise Http404("Not found.")

    if not isinstance(name, str) or not name.strip():
        raise ValidationError({"name": "Project name is required."})

    if custom_fields is None:
        custom_fields = {}

    if not isinstance(custom_fields, dict):
        raise ValidationError({"custom_fields": "Custom fields must be a JSON object."})

    project = Project(
        organization_id=actor.organization_id,
        project_type=verified_project_type,
        name=name.strip(),
        period_start=period_start,
        period_end=period_end,
        custom_fields=custom_fields,
        created_by=actor,
    )

    # Explicitly execute model validation before saving.
    project.full_clean()
    project.save()

    # A Project Manager who creates a project is automatically assigned.
    if actor.role == Membership.Role.PROJECT_MANAGER:
        assignment = ProjectAssignment(
            project=project,
            membership=actor,
            assigned_by=actor,
        )
        assignment.full_clean()
        assignment.save()

    return project


@transaction.atomic
def assign_project_member(
    *,
    actor_membership,
    project,
    target_membership,
):
    """Assign an active organization member to an existing project."""

    # Validate the supplied model instances.
    for instance, model, label in (
        (actor_membership, Membership, "Actor membership"),
        (project, Project, "Project"),
        (target_membership, Membership, "Target membership"),
    ):
        if not isinstance(instance, model) or instance.pk is None or instance._state.adding:
            raise ValidationError(f"A saved {label} is required.")

    # Resolve the actor's organization from the database.
    organization_id = (
        Membership.objects.filter(pk=actor_membership.pk)
        .values_list("organization_id", flat=True)
        .first()
    )

    if organization_id is None:
        raise ValidationError("Actor membership does not exist.")

    # Follow the existing account-service locking convention.
    Organization.objects.select_for_update().get(pk=organization_id)

    # Lock memberships in primary-key order to avoid inconsistent lock ordering.
    memberships = {
        membership.pk: membership
        for membership in (
            Membership.objects.select_for_update()
            .select_related("user")
            .filter(
                pk__in=[actor_membership.pk, target_membership.pk],
                organization_id=organization_id,
            )
            .order_by("pk")
        )
    }

    actor = memberships.get(actor_membership.pk)
    target = memberships.get(target_membership.pk)

    if actor is None:
        raise ValidationError("Actor membership does not exist.")

    if target is None:
        raise Http404("Not found.")

    # Verify the actor.
    if actor.status != Membership.Status.ACTIVE or not actor.user.is_active:
        raise PermissionDenied("Inactive members cannot assign projects.")

    if not can_membership(actor, "assign_project_team"):
        raise PermissionDenied("You cannot assign project team members.")

    # Retrieve and lock the project.
    verified_project = (
        Project.objects.select_for_update()
        .filter(
            pk=project.pk,
            organization_id=actor.organization_id,
        )
        .first()
    )

    if verified_project is None:
        raise Http404("Not found.")

    # Admins can access every project in their organization.
    # Other authorized roles must already be assigned.
    if actor.role != Membership.Role.ADMIN:
        has_assignment = ProjectAssignment.objects.filter(
            project=verified_project,
            membership=actor,
            revoked_at__isnull=True,
        ).exists()

        if not has_assignment:
            raise Http404("Not found.")

    if target.status != Membership.Status.ACTIVE or not target.user.is_active:
        raise ValidationError("Only active members can be assigned.")

    # Project assignments are for project-visible roles.
    # Admins already see every project; Business Users use issue/action assignments.
    assignable_roles = {
        Membership.Role.PROJECT_MANAGER,
        Membership.Role.AUDITOR,
        Membership.Role.VIEWER,
    }

    if target.role not in assignable_roles:
        raise ValidationError(
            "Only Project Managers, Auditors and Viewers can be assigned to projects."
        )

    # Give a clear error for an existing assignment.
    if ProjectAssignment.objects.filter(
        project=verified_project,
        membership=target,
        revoked_at__isnull=True,
    ).exists():
        raise ValidationError("This member is already assigned to the project.")

    assignment = ProjectAssignment(
        project=verified_project,
        membership=target,
        assigned_by=actor,
    )

    try:
        # Nested transaction protects the outer transaction if the
        # database unique constraint catches a concurrent duplicate.
        with transaction.atomic():
            assignment.full_clean()
            assignment.save()
    except IntegrityError as exc:
        raise ValidationError("This member is already assigned to the project.") from exc

    return assignment


@transaction.atomic
def revoke_project_member(
    *,
    actor_membership,
    project,
    target_membership,
    reason="",
):
    """Revoke an active project assignment without deleting its history."""

    # Validate the supplied model instances.
    for instance, model, label in (
        (actor_membership, Membership, "Actor membership"),
        (project, Project, "Project"),
        (target_membership, Membership, "Target membership"),
    ):
        if not isinstance(instance, model) or instance.pk is None or instance._state.adding:
            raise ValidationError(f"A saved {label} is required.")

    # Validate the optional reason.
    if reason is None:
        reason = ""

    if not isinstance(reason, str):
        raise ValidationError({"reason": "Revocation reason must be text."})

    reason = reason.strip()

    # Resolve the actor's organization from the database.
    organization_id = (
        Membership.objects.filter(pk=actor_membership.pk)
        .values_list("organization_id", flat=True)
        .first()
    )

    if organization_id is None:
        raise ValidationError("Actor membership does not exist.")

    # Follow the existing account-service locking convention.
    Organization.objects.select_for_update().get(pk=organization_id)

    # Lock memberships in primary-key order.
    memberships = {
        membership.pk: membership
        for membership in (
            Membership.objects.select_for_update()
            .select_related("user")
            .filter(
                pk__in=[actor_membership.pk, target_membership.pk],
                organization_id=organization_id,
            )
            .order_by("pk")
        )
    }

    actor = memberships.get(actor_membership.pk)
    target = memberships.get(target_membership.pk)

    if actor is None:
        raise ValidationError("Actor membership does not exist.")

    if target is None:
        raise Http404("Not found.")

    # Verify that the actor is active.
    if actor.status != Membership.Status.ACTIVE or not actor.user.is_active:
        raise PermissionDenied("Inactive members cannot revoke assignments.")

    # Reuse centralized permissions.
    if not can_membership(actor, "assign_project_team"):
        raise PermissionDenied("You cannot revoke project assignments.")

    # Retrieve and lock the project within the actor's organization.
    verified_project = (
        Project.objects.select_for_update()
        .filter(
            pk=project.pk,
            organization_id=actor.organization_id,
        )
        .first()
    )

    if verified_project is None:
        raise Http404("Not found.")

    # Admins can manage every project in their organization.
    # Other authorized actors must already be assigned to this project.
    if actor.role != Membership.Role.ADMIN:
        actor_has_assignment = ProjectAssignment.objects.filter(
            project=verified_project,
            membership=actor,
            revoked_at__isnull=True,
        ).exists()

        if not actor_has_assignment:
            raise Http404("Not found.")

    # Find and lock the target's active assignment.
    assignment = (
        ProjectAssignment.objects.select_for_update()
        .filter(
            project=verified_project,
            membership=target,
            revoked_at__isnull=True,
        )
        .first()
    )

    if assignment is None:
        raise Http404("Not found.")

    # Preserve the historical assignment and record its revocation.
    assignment.revoked_at = timezone.now()
    assignment.revoked_by = actor
    assignment.revocation_reason = reason

    assignment.full_clean()
    assignment.save(
        update_fields=[
            "revoked_at",
            "revoked_by",
            "revocation_reason",
        ]
    )

    return assignment
