from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.http import Http404

from apps.accounts.models import Membership
from apps.audits.models import (
    Control,
    Objective,
    Project,
    ProjectAssignment,
    Risk,
    RiskControl,
)
from apps.audits.services import _get_authorized_actor


class ConflictError(Exception):
    """Raised when an operation is blocked by dependent records."""


def _get_project_for_actor(actor, project_id, *, lock=False):
    queryset = Project.objects.filter(
        pk=project_id,
        organization_id=actor.organization_id,
    )
    if lock:
        queryset = queryset.select_for_update()

    project = queryset.first()
    if project is None:
        raise Http404("Project not found.")

    if actor.role != Membership.Role.ADMIN:
        has_assignment = ProjectAssignment.objects.filter(
            project=project,
            membership=actor,
            revoked_at__isnull=True,
        ).exists()
        if not has_assignment:
            raise Http404("Project not found.")

    return project


def authorize_project_action(*, actor_membership, project_id, permission):
    """Verify active membership, role permission, and project visibility."""
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission=permission,
    )
    return _get_project_for_actor(actor, project_id)


def _clean_required_text(value, field_name, label):
    if not isinstance(value, str) or not value.strip():
        raise ValidationError({field_name: f"{label} is required."})
    return value.strip()


def _clean_optional_text(value, field_name):
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValidationError({field_name: "Must be text."})
    return value.strip()


# ---------- Objectives ----------


def list_objectives(*, actor_membership, project_id):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="view_projects",
    )
    project = _get_project_for_actor(actor, project_id)
    return Objective.objects.filter(project=project).order_by("position", "pk")


def get_objective(*, actor_membership, project_id, objective_id):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="view_projects",
    )
    project = _get_project_for_actor(actor, project_id)
    objective = Objective.objects.filter(pk=objective_id, project=project).first()
    if objective is None:
        raise Http404("Objective not found.")
    return objective


@transaction.atomic
def create_objective(
    *,
    actor_membership,
    project_id,
    title,
    description="",
    position=0,
):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="plan_objectives",
        lock_organization=True,
    )
    project = _get_project_for_actor(actor, project_id, lock=True)

    objective = Objective(
        project=project,
        title=_clean_required_text(title, "title", "Objective title"),
        description=_clean_optional_text(description, "description"),
        position=position,
    )
    objective.full_clean()
    objective.save()
    return objective


@transaction.atomic
def update_objective(*, actor_membership, project_id, objective_id, **fields):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="plan_objectives",
        lock_organization=True,
    )
    project = _get_project_for_actor(actor, project_id, lock=True)

    allowed_fields = {"title", "description", "position"}
    unknown_fields = set(fields) - allowed_fields
    if unknown_fields:
        raise ValidationError(
            {"fields": f"Unsupported fields: {', '.join(sorted(unknown_fields))}"}
        )

    objective = (
        Objective.objects.select_for_update().filter(pk=objective_id, project=project).first()
    )
    if objective is None:
        raise Http404("Objective not found.")

    if not fields:
        return objective

    if "title" in fields:
        fields["title"] = _clean_required_text(fields["title"], "title", "Objective title")
    if "description" in fields:
        fields["description"] = _clean_optional_text(fields["description"], "description")

    for field, value in fields.items():
        setattr(objective, field, value)

    objective.full_clean()
    objective.save()
    return objective


@transaction.atomic
def delete_objective(*, actor_membership, project_id, objective_id):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="plan_objectives",
        lock_organization=True,
    )
    project = _get_project_for_actor(actor, project_id, lock=True)

    objective = (
        Objective.objects.select_for_update().filter(pk=objective_id, project=project).first()
    )
    if objective is None:
        raise Http404("Objective not found.")

    try:
        with transaction.atomic():
            objective.delete()
    except ProtectedError as exc:
        raise ConflictError("Cannot delete objective while dependent risks exist.") from exc


# ---------- Risks ----------


def list_risks(*, actor_membership, project_id, objective_id=None):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="view_projects",
    )
    project = _get_project_for_actor(actor, project_id)
    queryset = (
        Risk.objects.filter(objective__project=project)
        .select_related("objective", "created_by__user")
        .prefetch_related("risk_controls")
        .order_by("pk")
    )
    if objective_id is not None:
        queryset = queryset.filter(objective_id=objective_id)
    return queryset


def get_risk(*, actor_membership, project_id, risk_id):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="view_projects",
    )
    project = _get_project_for_actor(actor, project_id)
    risk = (
        Risk.objects.filter(pk=risk_id, objective__project=project)
        .select_related("objective", "created_by__user")
        .prefetch_related("risk_controls")
        .first()
    )
    if risk is None:
        raise Http404("Risk not found.")
    return risk


def _resolve_objective(project, objective):
    if isinstance(objective, Objective):
        objective_id = objective.pk
    else:
        objective_id = objective

    verified = Objective.objects.filter(pk=objective_id, project=project).first()
    if verified is None:
        raise Http404("Objective not found.")
    return verified


@transaction.atomic
def create_risk(
    *,
    actor_membership,
    project_id,
    objective,
    title,
    description="",
    inherent_rating=None,
    residual_rating=None,
):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="manage_risks_controls",
        lock_organization=True,
    )
    project = _get_project_for_actor(actor, project_id, lock=True)
    verified_objective = _resolve_objective(project, objective)

    risk = Risk(
        objective=verified_objective,
        title=_clean_required_text(title, "title", "Risk title"),
        description=_clean_optional_text(description, "description"),
        inherent_rating=inherent_rating,
        residual_rating=residual_rating,
        created_by=actor,
    )
    risk.full_clean()
    risk.save()
    return risk


@transaction.atomic
def update_risk(*, actor_membership, project_id, risk_id, **fields):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="manage_risks_controls",
        lock_organization=True,
    )
    project = _get_project_for_actor(actor, project_id, lock=True)

    allowed_fields = {
        "objective",
        "title",
        "description",
        "inherent_rating",
        "residual_rating",
    }
    unknown_fields = set(fields) - allowed_fields
    if unknown_fields:
        raise ValidationError(
            {"fields": f"Unsupported fields: {', '.join(sorted(unknown_fields))}"}
        )

    risk = Risk.objects.select_for_update().filter(pk=risk_id, objective__project=project).first()
    if risk is None:
        raise Http404("Risk not found.")

    if not fields:
        return risk

    if "objective" in fields:
        fields["objective"] = _resolve_objective(project, fields["objective"])
    if "title" in fields:
        fields["title"] = _clean_required_text(fields["title"], "title", "Risk title")
    if "description" in fields:
        fields["description"] = _clean_optional_text(fields["description"], "description")

    for field, value in fields.items():
        setattr(risk, field, value)

    risk.full_clean()
    risk.save()
    return risk


@transaction.atomic
def delete_risk(*, actor_membership, project_id, risk_id):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="manage_risks_controls",
        lock_organization=True,
    )
    project = _get_project_for_actor(actor, project_id, lock=True)

    risk = Risk.objects.select_for_update().filter(pk=risk_id, objective__project=project).first()
    if risk is None:
        raise Http404("Risk not found.")

    try:
        with transaction.atomic():
            risk.delete()
    except ProtectedError as exc:
        raise ConflictError("Cannot delete risk while linked controls exist.") from exc


# ---------- Controls ----------


def list_controls(*, actor_membership, project_id):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="view_projects",
    )
    project = _get_project_for_actor(actor, project_id)
    return (
        Control.objects.filter(project=project)
        .select_related("owner__user", "created_by__user")
        .prefetch_related("risk_controls")
        .order_by("pk")
    )


def get_control(*, actor_membership, project_id, control_id):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="view_projects",
    )
    project = _get_project_for_actor(actor, project_id)
    control = (
        Control.objects.filter(pk=control_id, project=project)
        .select_related("owner__user", "created_by__user")
        .prefetch_related("risk_controls")
        .first()
    )
    if control is None:
        raise Http404("Control not found.")
    return control


def _resolve_owner(organization_id, owner):
    if owner is None:
        return None
    owner_id = owner.pk if isinstance(owner, Membership) else owner

    member = (
        Membership.objects.select_related("user")
        .filter(pk=owner_id, organization_id=organization_id)
        .first()
    )
    if member is None:
        raise Http404("Owner membership not found.")

    if member.status != Membership.Status.ACTIVE or not member.user.is_active:
        raise ValidationError({"owner": "Control owner must be an active member."})

    return member


@transaction.atomic
def create_control(
    *,
    actor_membership,
    project_id,
    title,
    reference="",
    description="",
    control_type="",
    frequency="",
    owner=None,
):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="manage_risks_controls",
        lock_organization=True,
    )
    project = _get_project_for_actor(actor, project_id, lock=True)
    verified_owner = _resolve_owner(actor.organization_id, owner)

    control = Control(
        project=project,
        reference=_clean_optional_text(reference, "reference"),
        title=_clean_required_text(title, "title", "Control title"),
        description=_clean_optional_text(description, "description"),
        control_type=_clean_optional_text(control_type, "control_type"),
        frequency=_clean_optional_text(frequency, "frequency"),
        owner=verified_owner,
        created_by=actor,
    )
    control.full_clean()
    control.save()
    return control


@transaction.atomic
def update_control(*, actor_membership, project_id, control_id, **fields):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="manage_risks_controls",
        lock_organization=True,
    )
    project = _get_project_for_actor(actor, project_id, lock=True)

    allowed_fields = {
        "reference",
        "title",
        "description",
        "control_type",
        "frequency",
        "owner",
    }
    unknown_fields = set(fields) - allowed_fields
    if unknown_fields:
        raise ValidationError(
            {"fields": f"Unsupported fields: {', '.join(sorted(unknown_fields))}"}
        )

    control = Control.objects.select_for_update().filter(pk=control_id, project=project).first()
    if control is None:
        raise Http404("Control not found.")

    if not fields:
        return control

    if "title" in fields:
        fields["title"] = _clean_required_text(fields["title"], "title", "Control title")
    for text_field in ("reference", "description", "control_type", "frequency"):
        if text_field in fields:
            fields[text_field] = _clean_optional_text(fields[text_field], text_field)
    if "owner" in fields:
        fields["owner"] = _resolve_owner(actor.organization_id, fields["owner"])

    for field, value in fields.items():
        setattr(control, field, value)

    control.full_clean()
    control.save()
    return control


@transaction.atomic
def delete_control(*, actor_membership, project_id, control_id):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="manage_risks_controls",
        lock_organization=True,
    )
    project = _get_project_for_actor(actor, project_id, lock=True)

    control = Control.objects.select_for_update().filter(pk=control_id, project=project).first()
    if control is None:
        raise Http404("Control not found.")

    try:
        with transaction.atomic():
            control.delete()
    except ProtectedError as exc:
        raise ConflictError(
            "Cannot delete control while linked risks or control tests exist."
        ) from exc


# ---------- Risk-Control Links ----------


def list_risk_controls(
    *,
    actor_membership,
    project_id,
    risk_id=None,
    control_id=None,
):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="view_projects",
    )
    project = _get_project_for_actor(actor, project_id)
    queryset = (
        RiskControl.objects.filter(
            risk__objective__project=project,
            control__project=project,
        )
        .select_related("risk", "control")
        .order_by("pk")
    )
    if risk_id is not None:
        queryset = queryset.filter(risk_id=risk_id)
    if control_id is not None:
        queryset = queryset.filter(control_id=control_id)
    return queryset


@transaction.atomic
def link_risk_control(*, actor_membership, project_id, risk, control):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="manage_risks_controls",
        lock_organization=True,
    )
    project = _get_project_for_actor(actor, project_id, lock=True)

    risk_id = risk.pk if isinstance(risk, Risk) else risk
    control_id = control.pk if isinstance(control, Control) else control

    verified_risk = Risk.objects.filter(pk=risk_id, objective__project=project).first()
    if verified_risk is None:
        raise Http404("Risk not found.")

    verified_control = Control.objects.filter(pk=control_id, project=project).first()
    if verified_control is None:
        raise Http404("Control not found.")

    if RiskControl.objects.filter(risk=verified_risk, control=verified_control).exists():
        raise ValidationError({"non_field_errors": ["This risk and control are already linked."]})

    link = RiskControl(risk=verified_risk, control=verified_control)
    try:
        with transaction.atomic():
            link.full_clean()
            link.save()
    except IntegrityError as exc:
        raise ValidationError(
            {"non_field_errors": ["This risk and control are already linked."]}
        ) from exc

    return link


@transaction.atomic
def unlink_risk_control(*, actor_membership, project_id, link_id):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="manage_risks_controls",
        lock_organization=True,
    )
    project = _get_project_for_actor(actor, project_id, lock=True)

    link = (
        RiskControl.objects.select_for_update()
        .filter(
            pk=link_id,
            risk__objective__project=project,
            control__project=project,
        )
        .first()
    )
    if link is None:
        raise Http404("Risk-Control link not found.")

    link.delete()
