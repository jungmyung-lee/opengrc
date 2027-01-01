import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase

from apps.accounts.models import Membership, Organization, User
from apps.audits.models import (
    Control,
    ControlTest,
    Evidence,
    Objective,
    Project,
    ProjectType,
    Risk,
    RiskControl,
    Sample,
    TestSignoff,
)


class AuditPlanningTestingModelTests(TestCase):
    pytestmark = [pytest.mark.isolation]

    def setUp(self):
        self.org = Organization.objects.create(name="Model Test Org")
        self.other_org = Organization.objects.create(name="Other Model Test Org")

        self.project_type = ProjectType.objects.create(
            organization=self.org,
            name="Financial Audit",
            labels={"risk": "Risk", "control": "Control"},
            rating_scales={
                "inherent_risk": ["Low", "Medium", "High"],
                "residual_risk": ["Low", "Medium", "High"],
            },
            testing_rounds=["walkthrough", "interim", "year_end"],
        )
        self.empty_scale_type = ProjectType.objects.create(
            organization=self.org,
            name="Empty Scale Audit",
            labels={},
            rating_scales={},
            testing_rounds=[],
        )
        self.other_type = ProjectType.objects.create(
            organization=self.other_org,
            name="Other Audit",
            labels={},
            rating_scales={},
            testing_rounds=[],
        )

        self.project = Project.objects.create(
            organization=self.org,
            project_type=self.project_type,
            name="Project A",
        )
        self.project_b = Project.objects.create(
            organization=self.org,
            project_type=self.empty_scale_type,
            name="Project B",
        )
        self.other_project = Project.objects.create(
            organization=self.other_org,
            project_type=self.other_type,
            name="Foreign Project",
        )

        self.admin = self._member("m-admin", Membership.Role.ADMIN, self.org)
        self.auditor = self._member("m-auditor", Membership.Role.AUDITOR, self.org)
        self.pm = self._member("m-pm", Membership.Role.PROJECT_MANAGER, self.org)
        self.biz = self._member("m-biz", Membership.Role.BUSINESS_USER, self.org)
        self.foreign_member = self._member("m-foreign", Membership.Role.AUDITOR, self.other_org)

        self.objective = Objective.objects.create(project=self.project, title="Obj 1", position=1)
        self.objective_b = Objective.objects.create(project=self.project_b, title="Obj B")

        self.risk = Risk.objects.create(
            objective=self.objective,
            title="Risk 1",
            inherent_rating=2,
            residual_rating=1,
            created_by=self.admin,
        )
        self.control = Control.objects.create(
            project=self.project,
            title="Control 1",
            owner=self.biz,
            created_by=self.admin,
        )
        self.control_b = Control.objects.create(project=self.project_b, title="Control B")

    def _member(self, username, role, org):
        user = User.objects.create_user(username=username, password="pw")
        return Membership.objects.create(
            user=user,
            organization=org,
            role=role,
            status=Membership.Status.ACTIVE,
        )

    def test_risk_rating_validated_against_project_type_scale(self):
        # Out of range
        bad_risk = Risk(objective=self.objective, title="Bad", inherent_rating=3)
        with self.assertRaises(ValidationError) as ctx:
            bad_risk.full_clean()
        self.assertIn("inherent_rating", ctx.exception.message_dict)

        # Negative
        neg_risk = Risk(objective=self.objective, title="Neg", residual_rating=-1)
        with self.assertRaises(ValidationError) as ctx:
            neg_risk.full_clean()
        self.assertIn("residual_rating", ctx.exception.message_dict)

        # No scale configured rejects non-null rating
        no_scale_risk = Risk(objective=self.objective_b, title="NoScale", inherent_rating=0)
        with self.assertRaises(ValidationError) as ctx:
            no_scale_risk.full_clean()
        self.assertIn("inherent_rating", ctx.exception.message_dict)

        # Null rating allowed when no scale configured
        null_risk = Risk(objective=self.objective_b, title="NullOk", inherent_rating=None)
        null_risk.full_clean()

    def test_risk_rejects_foreign_creator(self):
        risk = Risk(objective=self.objective, title="Bad Creator", created_by=self.foreign_member)
        with self.assertRaises(ValidationError) as ctx:
            risk.full_clean()
        self.assertIn("created_by", ctx.exception.message_dict)

    def test_control_accepts_same_org_business_user_owner_and_rejects_foreign(self):
        self.control.full_clean()
        bad = Control(project=self.project, title="Bad Owner", owner=self.foreign_member)
        with self.assertRaises(ValidationError) as ctx:
            bad.full_clean()
        self.assertIn("owner", ctx.exception.message_dict)

    def test_risk_control_same_project_and_unique_constraints(self):
        link = RiskControl(risk=self.risk, control=self.control)
        link.full_clean()
        link.save()

        # Duplicate prevented by DB constraint
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                RiskControl.objects.create(risk=self.risk, control=self.control)

        # Cross-project rejected
        cross = RiskControl(risk=self.risk, control=self.control_b)
        with self.assertRaises(ValidationError) as ctx:
            cross.full_clean()
        self.assertIn("control", ctx.exception.message_dict)

    def test_control_test_round_and_steps_validation(self):
        ok_test = ControlTest(
            control=self.control,
            round="interim",
            test_steps=["Step 1"],
            performed_by=self.auditor,
        )
        ok_test.full_clean()

        bad_round = ControlTest(control=self.control, round="nonexistent")
        with self.assertRaises(ValidationError) as ctx:
            bad_round.full_clean()
        self.assertIn("round", ctx.exception.message_dict)

        bad_steps = ControlTest(control=self.control, test_steps={"not": "a list"})
        with self.assertRaises(ValidationError) as ctx:
            bad_steps.full_clean()
        self.assertIn("test_steps", ctx.exception.message_dict)

        foreign_perf = ControlTest(control=self.control, performed_by=self.foreign_member)
        with self.assertRaises(ValidationError) as ctx:
            foreign_perf.full_clean()
        self.assertIn("performed_by", ctx.exception.message_dict)

    def test_test_signoff_rejects_self_approval_and_missing_performer(self):
        test_obj = ControlTest.objects.create(control=self.control, performed_by=self.admin)

        self_signoff = TestSignoff(
            control_test=test_obj,
            signed_by=self.admin,
            decision=TestSignoff.Decision.APPROVED,
        )
        with self.assertRaises(ValidationError) as ctx:
            self_signoff.full_clean()
        self.assertIn("signed_by", ctx.exception.message_dict)

        foreign_signoff = TestSignoff(
            control_test=test_obj,
            signed_by=self.foreign_member,
            decision=TestSignoff.Decision.APPROVED,
        )
        with self.assertRaises(ValidationError) as ctx:
            foreign_signoff.full_clean()
        self.assertIn("signed_by", ctx.exception.message_dict)

        no_perf_test = ControlTest.objects.create(control=self.control, performed_by=None)
        signoff_no_perf = TestSignoff(
            control_test=no_perf_test,
            signed_by=self.pm,
            decision=TestSignoff.Decision.APPROVED,
        )
        with self.assertRaises(ValidationError) as ctx:
            signoff_no_perf.full_clean()
        self.assertIn("control_test", ctx.exception.message_dict)

    def test_sample_random_seed_model_and_db_constraint(self):
        test_obj = ControlTest.objects.create(control=self.control, performed_by=self.auditor)

        # random without seed fails
        bad_random = Sample(control_test=test_obj, source=Sample.Source.RANDOM, random_seed=None)
        with self.assertRaises(ValidationError):
            bad_random.full_clean()
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                bad_random.save()

        # manual with seed fails
        bad_manual = Sample(control_test=test_obj, source=Sample.Source.MANUAL, random_seed=42)
        with self.assertRaises(ValidationError):
            bad_manual.full_clean()
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                bad_manual.save()

        # valid random with seed passes
        ok_random = Sample(
            control_test=test_obj,
            source=Sample.Source.RANDOM,
            random_seed=42,
            created_by=self.auditor,
        )
        ok_random.full_clean()
        ok_random.save()

        # foreign creator rejected
        bad_creator = Sample(
            control_test=test_obj,
            source=Sample.Source.MANUAL,
            created_by=self.foreign_member,
        )
        with self.assertRaises(ValidationError):
            bad_creator.full_clean()

    def test_protected_parent_deletion_raises_protected_error(self):
        with self.assertRaises(ProtectedError):
            self.objective.delete()

        RiskControl.objects.create(risk=self.risk, control=self.control)
        with self.assertRaises(ProtectedError):
            self.risk.delete()
        with self.assertRaises(ProtectedError):
            self.control.delete()

    def test_evidence_clean_checks_size_and_org(self):
        test_obj = ControlTest.objects.create(control=self.control, performed_by=self.auditor)
        sample = Sample.objects.create(control_test=test_obj, source=Sample.Source.MANUAL)

        bad_ev = Evidence(
            sample=sample,
            file="evidence/fake.txt",
            original_name="fake.txt",
            size_bytes=-1,
            sha256="a" * 64,
            readability=Evidence.Readability.MACHINE_READABLE,
            uploaded_by=self.foreign_member,
        )
        with self.assertRaises(ValidationError) as ctx:
            bad_ev.full_clean()
        self.assertIn("size_bytes", ctx.exception.message_dict)
        self.assertIn("uploaded_by", ctx.exception.message_dict)
