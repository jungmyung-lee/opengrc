import django.db.models.deletion
from django.db import migrations, models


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
