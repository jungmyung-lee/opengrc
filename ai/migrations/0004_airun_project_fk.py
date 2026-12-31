from django.db import migrations, models
import django.db.models.deletion


def null_invalid_project_ids(apps, schema_editor):
    AIRun = apps.get_model("ai", "AIRun")
    Project = apps.get_model("audits", "Project")
    db = schema_editor.connection.alias
    valid_project_orgs = dict(Project.objects.using(db).values_list("id", "organization_id"))
    null_ids = [
        run_id
        for run_id, org_id, project_id in AIRun.objects.using(db)
        .exclude(project_id__isnull=True)
        .values_list("id", "organization_id", "project_id")
        if valid_project_orgs.get(project_id) != org_id
    ]
    if null_ids:
        AIRun.objects.using(db).filter(id__in=null_ids).update(project_id=None)


class Migration(migrations.Migration):

    dependencies = [
        ("audits", "0002_project"),
        ("ai", "0003_ai_foreign_keys"),
    ]

    operations = [
        migrations.RunPython(null_invalid_project_ids, migrations.RunPython.noop),
        migrations.RemoveIndex(
            model_name="airun",
            name="ai_airun_organiz_5f1197_idx",
        ),
        migrations.AlterField(
            model_name="airun",
            name="project_id",
            field=models.ForeignKey(
                blank=True,
                db_index=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="ai_runs",
                to="audits.project",
            ),
        ),
        migrations.RenameField(
            model_name="airun",
            old_name="project_id",
            new_name="project",
        ),
        migrations.AddIndex(
            model_name="airun",
            index=models.Index(
                fields=["organization", "project"],
                name="ai_airun_organiz_5f1197_idx",
            ),
        ),
    ]
