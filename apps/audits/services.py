import json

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
    status=Project.Status.PLANNING,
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
        status=status,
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
    assignment_id=None,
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
    assignment_query = ProjectAssignment.objects.select_for_update().filter(
        project=verified_project,
        membership=target,
        revoked_at__isnull=True,
    )

    if assignment_id is not None:
        assignment_query = assignment_query.filter(pk=assignment_id)

    assignment = assignment_query.first()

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


def _visible_projects_for(actor):
    queryset = Project.objects.filter(
        organization_id=actor.organization_id,
    )

    if actor.role != Membership.Role.ADMIN:
        queryset = queryset.filter(
            assignments__membership=actor,
            assignments__revoked_at__isnull=True,
        )

    return queryset.select_related(
        "project_type",
        "created_by",
    ).distinct()


def list_projects(*, actor_membership):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="view_projects",
    )

    return _visible_projects_for(actor).order_by("-created_at", "-pk")


def get_project(*, actor_membership, project_id):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="view_projects",
    )

    project = _visible_projects_for(actor).filter(pk=project_id).first()

    if project is None:
        raise Http404("Project not found.")

    return project


@transaction.atomic
def update_project(*, actor_membership, project_id, **fields):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="manage_projects",
        lock_organization=True,
    )

    allowed_fields = {
        "name",
        "project_type",
        "status",
        "period_start",
        "period_end",
        "custom_fields",
    }

    unknown_fields = set(fields) - allowed_fields

    if unknown_fields:
        raise ValidationError(
            {"fields": f"Unsupported fields: {', '.join(sorted(unknown_fields))}"}
        )

    project = (
        Project.objects.select_for_update()
        .filter(
            pk=project_id,
            organization_id=actor.organization_id,
        )
        .first()
    )

    if project is None:
        raise Http404("Project not found.")

    # Non-admin members must have an active assignment.
    if actor.role != Membership.Role.ADMIN:
        has_assignment = ProjectAssignment.objects.filter(
            project=project,
            membership=actor,
            revoked_at__isnull=True,
        ).exists()

        if not has_assignment:
            raise Http404("Project not found.")

    if not fields:
        return project

    if "name" in fields:
        name = fields["name"]

        if not isinstance(name, str) or not name.strip():
            raise ValidationError({"name": "Project name is required."})

        fields["name"] = name.strip()

    if "project_type" in fields:
        project_type = fields["project_type"]

        if (
            not isinstance(project_type, ProjectType)
            or project_type.pk is None
            or project_type._state.adding
        ):
            raise ValidationError({"project_type": "A saved project type is required."})

        verified_type = ProjectType.objects.filter(
            pk=project_type.pk,
            organization_id=actor.organization_id,
        ).first()

        if verified_type is None:
            raise Http404("Project type not found.")

        fields["project_type"] = verified_type

    if "custom_fields" in fields:
        custom_fields = fields["custom_fields"]

        if not isinstance(custom_fields, dict):
            raise ValidationError({"custom_fields": "Custom fields must be a JSON object."})

        try:
            json.dumps(custom_fields, allow_nan=False)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValidationError(
                {"custom_fields": "Custom fields must contain valid JSON."}
            ) from exc

    for field, value in fields.items():
        setattr(project, field, value)

    project.full_clean()
    project.save()

    return project


def list_project_assignments(*, actor_membership, project_id):
    project = get_project(
        actor_membership=actor_membership,
        project_id=project_id,
    )

    return (
        ProjectAssignment.objects.filter(project=project)
        .select_related(
            "membership__user",
            "assigned_by__user",
            "revoked_by__user",
        )
        .order_by("-created_at", "-pk")
    )


def _get_authorized_actor(
    *,
    actor_membership,
    permission,
    lock_organization=False,
):
    if (
        not isinstance(actor_membership, Membership)
        or actor_membership.pk is None
        or actor_membership._state.adding
    ):
        raise PermissionDenied("An active membership is required.")

    organization_id = (
        Membership.objects.filter(pk=actor_membership.pk)
        .values_list("organization_id", flat=True)
        .first()
    )

    if organization_id is None:
        raise PermissionDenied("Membership does not exist.")

    if lock_organization:
        Organization.objects.select_for_update().get(pk=organization_id)

    actor_query = Membership.objects.select_related("user")

    if lock_organization:
        actor_query = actor_query.select_for_update()

    actor = actor_query.filter(
        pk=actor_membership.pk,
        organization_id=organization_id,
    ).first()

    if actor is None or actor.status != Membership.Status.ACTIVE or not actor.user.is_active:
        raise PermissionDenied("An active membership is required.")

    if not can_membership(actor, permission):
        raise PermissionDenied("You do not have permission to perform this action.")

    return actor


@transaction.atomic
def create_project_type(
    *,
    actor_membership,
    name,
    labels,
    rating_scales,
    testing_rounds,
    custom_field_defs=None,
):
    """Create a ProjectType within the actor's organization."""

    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="manage_project_types",
        lock_organization=True,
    )

    # 6. Validate and normalize the name.
    if not isinstance(name, str) or not name.strip():
        raise ValidationError({"name": "Project type name is required."})

    name = name.strip()

    # 7. Validate that configuration values can be stored as JSON.
    configuration = {
        "labels": labels,
        "rating_scales": rating_scales,
        "testing_rounds": testing_rounds,
        "custom_field_defs": ([] if custom_field_defs is None else custom_field_defs),
    }

    for field_name, value in configuration.items():
        try:
            json.dumps(value, allow_nan=False)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValidationError({field_name: "This field must contain valid JSON data."}) from exc

    # 8. Build the ProjectType using the actor's organization.
    project_type = ProjectType(
        organization_id=actor.organization_id,
        name=name,
        **configuration,
    )

    # JSON configuration structure is not finalized yet.
    # Exclude those fields from model blank-value validation,
    # while still checking the name and uniqueness constraints.
    try:
        with transaction.atomic():
            project_type.full_clean(
                exclude=[
                    "labels",
                    "rating_scales",
                    "testing_rounds",
                    "custom_field_defs",
                ]
            )
            project_type.save()
    except IntegrityError as exc:
        raise ValidationError({"name": "A project type with this name already exists."}) from exc

    return project_type


def list_project_types(*, actor_membership):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="view_project_types",
    )

    return ProjectType.objects.filter(organization_id=actor.organization_id).order_by("name", "pk")


def get_project_type(*, actor_membership, project_type_id):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="view_project_types",
    )

    project_type = ProjectType.objects.filter(
        pk=project_type_id,
        organization_id=actor.organization_id,
    ).first()

    if project_type is None:
        raise Http404("Project type not found.")

    return project_type


@transaction.atomic
def update_project_type(
    *,
    actor_membership,
    project_type_id,
    **fields,
):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="manage_project_types",
        lock_organization=True,
    )

    allowed_fields = {
        "name",
        "labels",
        "rating_scales",
        "testing_rounds",
        "custom_field_defs",
    }

    unknown_fields = set(fields) - allowed_fields

    if unknown_fields:
        raise ValidationError(
            {"fields": (f"Unsupported fields: {', '.join(sorted(unknown_fields))}")}
        )

    project_type = (
        ProjectType.objects.select_for_update()
        .filter(
            pk=project_type_id,
            organization_id=actor.organization_id,
        )
        .first()
    )

    if project_type is None:
        raise Http404("Project type not found.")

    if not fields:
        return project_type

    if "name" in fields:
        name = fields["name"]

        if not isinstance(name, str) or not name.strip():
            raise ValidationError({"name": "Name must be a non-empty string."})

        fields["name"] = name.strip()

    json_fields = {
        "labels",
        "rating_scales",
        "testing_rounds",
        "custom_field_defs",
    }

    for field in json_fields.intersection(fields):
        try:
            json.dumps(fields[field], allow_nan=False)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValidationError({field: "Value must be valid JSON."}) from exc

    for field, value in fields.items():
        setattr(project_type, field, value)

    project_type.full_clean(
        exclude=[
            "labels",
            "rating_scales",
            "testing_rounds",
            "custom_field_defs",
        ]
    )

    try:
        with transaction.atomic():
            project_type.save()
    except IntegrityError as exc:
        raise ValidationError({"name": "A project type with this name already exists."}) from exc

    return project_type
