from collections import defaultdict

import django.db.models.deletion
from django.db import migrations, models


def reconcile_legacy_ai_records(apps, schema_editor):
    """Repair legacy integer references before adding AI foreign keys.

    Legacy ``AIRun.requested_by_id`` was documented as a User id, while the new
    FK points at ``Membership``. For each run:

    * a valid organization is kept;
    * a legacy ``requested_by_id`` that matches a User is resolved to that
      user's Membership in the run organization;
    * if it does not match a User, it may be treated as a Membership id, but
      only if that Membership belongs to the run organization (or supplies the
      organization when the run's organization is missing);
    * a missing organization can be inferred when the resolved user has
      exactly one Membership;
    * runs that cannot be attributed safely are deleted together with their
      suggestions.

    Suggestion actors are already documented as Membership ids. A valid
    Membership in the run organization is kept; otherwise a legacy User id is
    mapped to the matching Membership; unresolvable actors become NULL.
    """
    AIRun = apps.get_model("ai", "AIRun")
    AISuggestion = apps.get_model("ai", "AISuggestion")
    Organization = apps.get_model("accounts", "Organization")
    Membership = apps.get_model("accounts", "Membership")
    User = apps.get_model("accounts", "User")
    db = schema_editor.connection.alias

    valid_org_ids = set(Organization.objects.using(db).values_list("id", flat=True))
    valid_user_ids = set(User.objects.using(db).values_list("id", flat=True))
    memberships = list(
        Membership.objects.using(db).values("id", "user_id", "organization_id")
    )
    membership_by_id = {membership["id"]: membership for membership in memberships}
    membership_by_user_org = {
        (membership["user_id"], membership["organization_id"]): membership["id"]
        for membership in memberships
    }
    memberships_by_user = defaultdict(list)
    for membership in memberships:
        memberships_by_user[membership["user_id"]].append(membership)

    unresolved_run_ids = []
    for run in AIRun.objects.using(db).all().iterator():
        old_org_id = run.organization_id
        legacy_requested_by = run.requested_by_id
        org_id = old_org_id if old_org_id in valid_org_ids else None
        membership_id = None

        if legacy_requested_by in valid_user_ids:
            if org_id is not None:
                membership_id = membership_by_user_org.get((legacy_requested_by, org_id))
            else:
                user_memberships = memberships_by_user.get(legacy_requested_by, [])
                if len(user_memberships) == 1:
                    membership = user_memberships[0]
                    membership_id = membership["id"]
                    org_id = membership["organization_id"]
        elif legacy_requested_by in membership_by_id:
            membership = membership_by_id[legacy_requested_by]
            if org_id is None:
                org_id = membership["organization_id"]
                membership_id = membership["id"]
            elif membership["organization_id"] == org_id:
                membership_id = membership["id"]

        if org_id is None or membership_id is None:
            unresolved_run_ids.append(run.pk)
        elif org_id != old_org_id or membership_id != legacy_requested_by:
            AIRun.objects.using(db).filter(pk=run.pk).update(
                organization_id=org_id,
                requested_by_id=membership_id,
            )

    if unresolved_run_ids:
        AISuggestion.objects.using(db).filter(run_id__in=unresolved_run_ids).delete()
        AIRun.objects.using(db).filter(pk__in=unresolved_run_ids).delete()

    run_organizations = dict(AIRun.objects.using(db).values_list("id", "organization_id"))
    for suggestion in AISuggestion.objects.using(db).all().iterator():
        org_id = run_organizations.get(suggestion.run_id)
        if org_id is None:
            continue
        updates = {}
        for field in ("edited_by_id", "decided_by_id"):
            legacy_actor = getattr(suggestion, field)
            if legacy_actor is None:
                continue
            membership = membership_by_id.get(legacy_actor)
            if membership is not None:
                resolved_actor = (
                    membership["id"] if membership["organization_id"] == org_id else None
                )
            elif legacy_actor in valid_user_ids:
                resolved_actor = membership_by_user_org.get((legacy_actor, org_id))
            else:
                resolved_actor = None
            if resolved_actor != legacy_actor:
                updates[field] = resolved_actor
        if updates:
            AISuggestion.objects.using(db).filter(pk=suggestion.pk).update(**updates)

    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute("SET CONSTRAINTS ALL IMMEDIATE")


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0004_alter_membershiprolehistory_old_role_and_more"),
        ("ai", "0002_aisuggestion_edited_at_aisuggestion_edited_by_id_and_more"),
    ]

    operations = [
        migrations.RemoveIndex(
            model_name="airun",
            name="ai_airun_organiz_987900_idx",
        ),
        migrations.RemoveIndex(
            model_name="airun",
            name="ai_airun_organiz_5f1197_idx",
        ),
        migrations.RunPython(
            reconcile_legacy_ai_records,
            reverse_code=migrations.RunPython.noop,
        ),
        migrations.RenameField(
            model_name="airun",
            old_name="organization_id",
            new_name="organization",
        ),
        migrations.RenameField(
            model_name="airun",
            old_name="requested_by_id",
            new_name="requested_by",
        ),
        migrations.AlterField(
            model_name="airun",
            name="organization",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="ai_runs",
                to="accounts.organization",
            ),
        ),
        migrations.AlterField(
            model_name="airun",
            name="requested_by",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="requested_ai_runs",
                to="accounts.membership",
            ),
        ),
        migrations.RenameField(
            model_name="aisuggestion",
            old_name="decided_by_id",
            new_name="decided_by",
        ),
        migrations.RenameField(
            model_name="aisuggestion",
            old_name="edited_by_id",
            new_name="edited_by",
        ),
        migrations.AlterField(
            model_name="aisuggestion",
            name="decided_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="decided_ai_suggestions",
                to="accounts.membership",
            ),
        ),
        migrations.AlterField(
            model_name="aisuggestion",
            name="edited_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="edited_ai_suggestions",
                to="accounts.membership",
            ),
        ),
        migrations.AddIndex(
            model_name="airun",
            index=models.Index(
                fields=["organization", "feature"],
                name="ai_airun_organiz_987900_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="airun",
            index=models.Index(
                fields=["organization", "project_id"],
                name="ai_airun_organiz_5f1197_idx",
            ),
        ),
    ]
