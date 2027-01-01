import io
import os
import shutil
import tempfile
from unittest.mock import patch

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from docx import Document
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from rest_framework.test import APIClient

from apps.accounts.models import Membership, Organization, User
from apps.audits.models import (
    Control,
    ControlTest,
    Evidence,
    Objective,
    Project,
    ProjectAssignment,
    ProjectType,
    Risk,
    Sample,
    TestSignoff,
)


def _make_text_pdf(text="Payment approved on 2026-01-15"):
    """Build a valid minimal text-based PDF bytes object."""
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=144)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    font_ref = writer._add_object(font)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
    )
    stream = DecodedStreamObject()
    stream.set_data(f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET".encode("latin-1"))
    page[NameObject("/Contents")] = writer._add_object(stream)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _make_blank_pdf():
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=144)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _make_docx_bytes(text="Vendor onboarding checklist completed"):
    doc = Document()
    doc.add_paragraph(text)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


_MINIMAL_PNG = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
    b"\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\xc9\xfe\x92\xef"
    b"\x00\x00\x00\x00IEND\xaeB`\x82"
)


class AuditPlanningAndTestingAPITests(TestCase):
    pytestmark = [pytest.mark.roles, pytest.mark.isolation]

    def setUp(self):
        self.temp_media = tempfile.mkdtemp(prefix="opengrc_test_media_")
        self.addCleanup(lambda: shutil.rmtree(self.temp_media, ignore_errors=True))
        override = override_settings(MEDIA_ROOT=self.temp_media)
        override.enable()
        self.addCleanup(override.disable)

        self.org = Organization.objects.create(name="Kestrel Supply Co")
        self.other_org = Organization.objects.create(name="Foreign Corp")

        self.project_type = ProjectType.objects.create(
            organization=self.org,
            name="Internal Audit",
            labels={"risk": "Risk", "control": "Control"},
            rating_scales={
                "inherent_risk": ["Low", "Medium", "High"],
                "residual_risk": ["Low", "Medium", "High"],
            },
            testing_rounds=["walkthrough", "interim", "year_end"],
        )
        self.other_type = ProjectType.objects.create(
            organization=self.other_org,
            name="Internal Audit",
            labels={},
            rating_scales={"inherent_risk": ["Low", "High"]},
            testing_rounds=[],
        )

        self.project = Project.objects.create(
            organization=self.org,
            project_type=self.project_type,
            name="P2P Audit 2026",
        )
        self.unassigned_project = Project.objects.create(
            organization=self.org,
            project_type=self.project_type,
            name="Unassigned Audit 2026",
        )
        self.foreign_project = Project.objects.create(
            organization=self.other_org,
            project_type=self.other_type,
            name="Foreign Audit 2026",
        )

        self.admin = self._make_member("api-admin", Membership.Role.ADMIN, self.org)
        self.pm = self._make_member("api-pm", Membership.Role.PROJECT_MANAGER, self.org)
        self.auditor = self._make_member("api-auditor", Membership.Role.AUDITOR, self.org)
        self.viewer = self._make_member("api-viewer", Membership.Role.VIEWER, self.org)
        self.biz = self._make_member("api-biz", Membership.Role.BUSINESS_USER, self.org)
        self.foreign_admin = self._make_member(
            "api-foreign-admin", Membership.Role.ADMIN, self.other_org
        )
        self.superuser = User.objects.create_superuser(
            username="platform-su",
            email="su@example.com",
            password="pw",
        )

        for member in (self.pm, self.auditor, self.viewer):
            ProjectAssignment.objects.create(project=self.project, membership=member)

        # Seed baseline planning records
        self.objective = Objective.objects.create(
            project=self.project, title="Valid payments only", position=1
        )
        self.other_objective = Objective.objects.create(
            project=self.unassigned_project, title="Other project objective"
        )
        self.foreign_objective = Objective.objects.create(
            project=self.foreign_project, title="Foreign objective"
        )

        self.risk = Risk.objects.create(
            objective=self.objective,
            title="Duplicate payment",
            inherent_rating=2,
            residual_rating=1,
            created_by=self.pm,
        )
        self.control = Control.objects.create(
            project=self.project,
            reference="CTL-001",
            title="Three-way match",
            owner=self.biz,
            created_by=self.pm,
        )
        self.other_control = Control.objects.create(
            project=self.unassigned_project,
            title="Unassigned control",
            created_by=self.admin,
        )
        self.foreign_control = Control.objects.create(
            project=self.foreign_project,
            title="Foreign control",
            created_by=self.foreign_admin,
        )

    def _make_member(self, username, role, org):
        user = User.objects.create_user(username=username, password="pw")
        return Membership.objects.create(
            user=user,
            organization=org,
            role=role,
            status=Membership.Status.ACTIVE,
        )

    def _client_for(self, user):
        client = APIClient()
        if user is not None:
            client.force_login(user)
        return client

    # ---------- Objectives ----------

    def test_objective_crud_and_permissions(self):
        url = reverse("api:objective-list", kwargs={"project_id": self.project.pk})

        # Unauthenticated -> 401
        self.assertEqual(self._client_for(None).get(url).status_code, 401)

        # Business User (even when control owner) -> 403
        self.assertEqual(self._client_for(self.biz.user).get(url).status_code, 403)

        # Superuser without membership -> 403
        self.assertEqual(self._client_for(self.superuser).get(url).status_code, 403)

        # Auditor cannot create/update/delete objectives -> 403, can list -> 200
        auditor_client = self._client_for(self.auditor.user)
        self.assertEqual(auditor_client.get(url).status_code, 200)
        self.assertEqual(auditor_client.post(url, {"title": "No"}, format="json").status_code, 403)

        # Viewer read-only
        viewer_client = self._client_for(self.viewer.user)
        self.assertEqual(viewer_client.get(url).status_code, 200)
        self.assertEqual(viewer_client.post(url, {"title": "No"}, format="json").status_code, 403)

        # PM creates, retrieves, updates, deletes an empty objective
        pm_client = self._client_for(self.pm.user)
        resp = pm_client.post(url, {"title": "  New Obj  ", "position": 2}, format="json")
        self.assertEqual(resp.status_code, 201)
        obj_id = resp.data["id"]
        self.assertEqual(resp.data["title"], "New Obj")

        # Unknown field rejected
        bad = pm_client.post(url, {"title": "X", "project_id": 999}, format="json")
        self.assertEqual(bad.status_code, 400)

        detail_url = reverse(
            "api:objective-detail",
            kwargs={"project_id": self.project.pk, "objective_id": obj_id},
        )
        self.assertEqual(pm_client.get(detail_url).status_code, 200)
        patch = pm_client.patch(detail_url, {"title": "Updated Obj"}, format="json")
        self.assertEqual(patch.status_code, 200)
        self.assertEqual(patch.data["title"], "Updated Obj")
        self.assertEqual(pm_client.delete(detail_url).status_code, 204)

        # Deleting objective with dependent risk returns 409 Conflict
        protected_url = reverse(
            "api:objective-detail",
            kwargs={"project_id": self.project.pk, "objective_id": self.objective.pk},
        )
        self.assertEqual(pm_client.delete(protected_url).status_code, 409)

    # ---------- Risks & Controls & Links ----------

    def test_risk_control_and_link_workflows_and_conflict_delete(self):
        risks_url = reverse("api:risk-list", kwargs={"project_id": self.project.pk})
        controls_url = reverse("api:control-list", kwargs={"project_id": self.project.pk})
        links_url = reverse("api:risk-control-list", kwargs={"project_id": self.project.pk})

        # Auditor CAN manage risks and controls (ADR 0001 D4)
        auditor_client = self._client_for(self.auditor.user)
        r_resp = auditor_client.post(
            risks_url,
            {
                "objective": self.objective.pk,
                "title": "Unauthorized vendor",
                "inherent_rating": 2,
                "residual_rating": 0,
            },
            format="json",
        )
        self.assertEqual(r_resp.status_code, 201)
        new_risk_id = r_resp.data["id"]

        # Out-of-range rating rejected
        bad_rating = auditor_client.post(
            risks_url,
            {"objective": self.objective.pk, "title": "Bad", "inherent_rating": 9},
            format="json",
        )
        self.assertEqual(bad_rating.status_code, 400)

        # Cross-project objective rejected
        cross_obj = auditor_client.post(
            risks_url,
            {"objective": self.other_objective.pk, "title": "Cross"},
            format="json",
        )
        self.assertEqual(cross_obj.status_code, 400)

        # Control with Business User owner succeeds
        c_resp = auditor_client.post(
            controls_url,
            {
                "title": "Vendor master review",
                "owner": self.biz.pk,
                "control_type": "detective",
                "frequency": "monthly",
            },
            format="json",
        )
        self.assertEqual(c_resp.status_code, 201)
        new_control_id = c_resp.data["id"]

        # Link risk & control
        link_resp = auditor_client.post(
            links_url,
            {"risk": new_risk_id, "control": new_control_id},
            format="json",
        )
        self.assertEqual(link_resp.status_code, 201)
        link_id = link_resp.data["id"]

        # Duplicate link rejected
        dup_resp = auditor_client.post(
            links_url,
            {"risk": new_risk_id, "control": new_control_id},
            format="json",
        )
        self.assertEqual(dup_resp.status_code, 400)

        # Cross-project link rejected
        cross_link = auditor_client.post(
            links_url,
            {"risk": new_risk_id, "control": self.other_control.pk},
            format="json",
        )
        self.assertEqual(cross_link.status_code, 400)

        # Delete blocked by RiskControl link -> 409 Conflict
        risk_detail = reverse(
            "api:risk-detail",
            kwargs={"project_id": self.project.pk, "risk_id": new_risk_id},
        )
        ctrl_detail = reverse(
            "api:control-detail",
            kwargs={"project_id": self.project.pk, "control_id": new_control_id},
        )
        self.assertEqual(auditor_client.delete(risk_detail).status_code, 409)
        self.assertEqual(auditor_client.delete(ctrl_detail).status_code, 409)

        # Unlink then delete succeeds
        link_detail = reverse(
            "api:risk-control-delete",
            kwargs={"project_id": self.project.pk, "link_id": link_id},
        )
        self.assertEqual(auditor_client.delete(link_detail).status_code, 204)
        self.assertEqual(auditor_client.delete(risk_detail).status_code, 204)
        self.assertEqual(auditor_client.delete(ctrl_detail).status_code, 204)

    def test_cross_org_and_unassigned_project_return_404(self):
        # PM unassigned to self.unassigned_project -> 404
        pm_client = self._client_for(self.pm.user)
        self.assertEqual(
            pm_client.get(
                reverse("api:objective-list", kwargs={"project_id": self.unassigned_project.pk})
            ).status_code,
            404,
        )
        self.assertEqual(
            pm_client.get(
                reverse(
                    "api:objective-detail",
                    kwargs={
                        "project_id": self.project.pk,
                        "objective_id": self.other_objective.pk,
                    },
                )
            ).status_code,
            404,
        )
        # Admin accessing foreign org project -> 404
        admin_client = self._client_for(self.admin.user)
        self.assertEqual(
            admin_client.get(
                reverse("api:risk-list", kwargs={"project_id": self.foreign_project.pk})
            ).status_code,
            404,
        )
        self.assertEqual(
            admin_client.get(
                reverse(
                    "api:control-detail",
                    kwargs={
                        "project_id": self.project.pk,
                        "control_id": self.foreign_control.pk,
                    },
                )
            ).status_code,
            404,
        )

    # ---------- Control Test Workflow, Samples, Sign-off ----------

    def test_control_test_lifecycle_samples_and_signoff(self):
        tests_url = reverse("api:control-test-list", kwargs={"project_id": self.project.pk})
        auditor_client = self._client_for(self.auditor.user)
        pm_client = self._client_for(self.pm.user)
        admin_client = self._client_for(self.admin.user)
        viewer_client = self._client_for(self.viewer.user)

        # PM cannot create control tests -> 403
        self.assertEqual(
            pm_client.post(tests_url, {"control": self.control.pk}, format="json").status_code,
            403,
        )

        # Auditor creates draft test
        create_resp = auditor_client.post(
            tests_url,
            {"control": self.control.pk, "round": "interim", "test_steps": ["Check approval"]},
            format="json",
        )
        self.assertEqual(create_resp.status_code, 201)
        self.assertEqual(create_resp.data["status"], ControlTest.Status.DRAFT)
        test_id = create_resp.data["id"]

        detail_url = reverse(
            "api:control-test-detail",
            kwargs={"project_id": self.project.pk, "control_test_id": test_id},
        )
        start_url = reverse(
            "api:control-test-start",
            kwargs={"project_id": self.project.pk, "control_test_id": test_id},
        )
        submit_url = reverse(
            "api:control-test-submit",
            kwargs={"project_id": self.project.pk, "control_test_id": test_id},
        )
        signoff_url = reverse(
            "api:test-signoff-list",
            kwargs={"project_id": self.project.pk, "control_test_id": test_id},
        )
        samples_url = reverse(
            "api:sample-list",
            kwargs={"project_id": self.project.pk, "control_test_id": test_id},
        )

        # No delete endpoint on ControlTest (405)
        self.assertEqual(auditor_client.delete(detail_url).status_code, 405)

        # Arbitrary status change via PATCH is rejected
        self.assertEqual(
            auditor_client.patch(detail_url, {"status": "signed_off"}, format="json").status_code,
            400,
        )

        # Cannot submit directly from draft
        self.assertEqual(auditor_client.post(submit_url).status_code, 400)

        # Start: draft -> in_progress
        started = auditor_client.post(start_url)
        self.assertEqual(started.status_code, 200)
        self.assertEqual(started.data["status"], ControlTest.Status.IN_PROGRESS)

        # Add samples: random requires seed; manual forbids seed
        self.assertEqual(
            auditor_client.post(samples_url, {"source": "random"}, format="json").status_code,
            400,
        )
        self.assertEqual(
            auditor_client.post(
                samples_url, {"source": "manual", "random_seed": 7}, format="json"
            ).status_code,
            400,
        )
        s_resp = auditor_client.post(
            samples_url,
            {"source": "random", "random_seed": 42, "reference": "PAY-001", "result": "pass"},
            format="json",
        )
        self.assertEqual(s_resp.status_code, 201)
        sample_id = s_resp.data["id"]

        sample_detail_url = reverse(
            "api:sample-detail",
            kwargs={"project_id": self.project.pk, "sample_id": sample_id},
        )
        # No delete endpoint on Sample
        self.assertEqual(auditor_client.delete(sample_detail_url).status_code, 405)

        # Cannot sign off before submitted
        self.assertEqual(
            pm_client.post(signoff_url, {"decision": "approved"}, format="json").status_code,
            400,
        )

        # Submit: in_progress -> submitted
        submitted = auditor_client.post(submit_url)
        self.assertEqual(submitted.status_code, 200)
        self.assertEqual(submitted.data["status"], ControlTest.Status.SUBMITTED)
        self.assertIsNotNone(submitted.data["submitted_at"])

        # Once submitted, test and sample are read-only
        self.assertEqual(
            auditor_client.patch(
                detail_url, {"conclusion": "late edit"}, format="json"
            ).status_code,
            400,
        )
        self.assertEqual(
            auditor_client.patch(
                sample_detail_url, {"result": "exception"}, format="json"
            ).status_code,
            400,
        )

        # Auditor and Viewer cannot sign off -> 403
        self.assertEqual(
            auditor_client.post(signoff_url, {"decision": "approved"}, format="json").status_code,
            403,
        )
        self.assertEqual(
            viewer_client.post(signoff_url, {"decision": "approved"}, format="json").status_code,
            403,
        )

        # PM returns test
        ret = pm_client.post(
            signoff_url,
            {"decision": "returned", "comment": "Need invoice PDF"},
            format="json",
        )
        self.assertEqual(ret.status_code, 201)
        self.assertEqual(auditor_client.get(detail_url).data["status"], ControlTest.Status.RETURNED)

        # Returned test must be explicitly restarted before editing samples.
        self.assertEqual(
            auditor_client.patch(
                detail_url, {"conclusion": "Edit before restart"}, format="json"
            ).status_code,
            400,
        )

        self.assertEqual(
            auditor_client.patch(
                sample_detail_url, {"notes": "Edit before restart"}, format="json"
            ).status_code,
            400,
        )

        # Explicitly transition returned -> in_progress.
        self.assertEqual(auditor_client.post(start_url).status_code, 200)

        # Sample editing is allowed after restart.
        self.assertEqual(
            auditor_client.patch(
                sample_detail_url, {"notes": "Added invoice"}, format="json"
            ).status_code,
            200,
        )

        self.assertEqual(auditor_client.post(submit_url).status_code, 200)

        # Admin approves -> signed_off
        app = admin_client.post(
            signoff_url,
            {"decision": "approved", "comment": "Looks good"},
            format="json",
        )
        self.assertEqual(app.status_code, 201)
        self.assertEqual(
            auditor_client.get(detail_url).data["status"], ControlTest.Status.SIGNED_OFF
        )

        # Sign-off history preserves both return and approval
        history = pm_client.get(signoff_url)
        self.assertEqual(history.status_code, 200)
        self.assertEqual(len(history.data), 2)
        self.assertEqual(
            {item["decision"] for item in history.data},
            {TestSignoff.Decision.RETURNED, TestSignoff.Decision.APPROVED},
        )

        # signed_off is terminal and read-only
        self.assertEqual(auditor_client.post(start_url).status_code, 400)
        self.assertEqual(
            auditor_client.patch(detail_url, {"conclusion": "no"}, format="json").status_code,
            400,
        )
        self.assertEqual(
            pm_client.post(signoff_url, {"decision": "returned"}, format="json").status_code,
            400,
        )

    def test_admin_cannot_approve_own_work(self):
        tests_url = reverse("api:control-test-list", kwargs={"project_id": self.project.pk})
        admin_client = self._client_for(self.admin.user)
        pm_client = self._client_for(self.pm.user)

        test_id = admin_client.post(tests_url, {"control": self.control.pk}, format="json").data[
            "id"
        ]
        admin_client.post(
            reverse(
                "api:control-test-start",
                kwargs={"project_id": self.project.pk, "control_test_id": test_id},
            )
        )
        admin_client.post(
            reverse(
                "api:control-test-submit",
                kwargs={"project_id": self.project.pk, "control_test_id": test_id},
            )
        )

        signoff_url = reverse(
            "api:test-signoff-list",
            kwargs={"project_id": self.project.pk, "control_test_id": test_id},
        )
        # Admin self-approval MUST fail with 403
        self.assertEqual(
            admin_client.post(signoff_url, {"decision": "approved"}, format="json").status_code,
            403,
        )
        # PM approving Admin's work succeeds
        self.assertEqual(
            pm_client.post(signoff_url, {"decision": "approved"}, format="json").status_code,
            201,
        )

    # ---------- Evidence Upload, Extraction, Security & Downloads ----------

    def test_evidence_upload_types_extraction_and_download_security(self):
        test_obj = ControlTest.objects.create(
            control=self.control,
            status=ControlTest.Status.IN_PROGRESS,
            performed_by=self.auditor,
        )
        sample = Sample.objects.create(
            control_test=test_obj,
            source=Sample.Source.MANUAL,
            reference="REF-1",
            created_by=self.auditor,
        )
        upload_url = reverse(
            "api:evidence-list",
            kwargs={"project_id": self.project.pk, "sample_id": sample.pk},
        )
        auditor_client = self._client_for(self.auditor.user)
        pm_client = self._client_for(self.pm.user)
        viewer_client = self._client_for(self.viewer.user)
        biz_client = self._client_for(self.biz.user)
        foreign_client = self._client_for(self.foreign_admin.user)

        # PM and Viewer cannot upload evidence -> 403
        txt_file = SimpleUploadedFile("note.txt", b"Approval confirmed", content_type="text/plain")
        self.assertEqual(pm_client.post(upload_url, {"file": txt_file}).status_code, 403)
        txt_file.seek(0)
        self.assertEqual(viewer_client.post(upload_url, {"file": txt_file}).status_code, 403)

        # Valid TXT upload with path-traversal filename
        traversing = SimpleUploadedFile(
            "../../etc/evidence.txt",
            b"Approval confirmed by CFO",
            content_type="text/plain",
        )
        resp = auditor_client.post(upload_url, {"file": traversing})
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data["original_name"], "evidence.txt")
        self.assertEqual(resp.data["readability"], Evidence.Readability.MACHINE_READABLE)
        self.assertIn("Approval confirmed by CFO", resp.data["extracted_text"])
        self.assertNotIn("file", resp.data)
        self.assertNotIn("path", resp.data)
        self.assertNotIn("url", resp.data)
        ev_id = resp.data["id"]

        # Valid DOCX upload -> machine_readable
        docx_file = SimpleUploadedFile(
            "checklist.docx",
            _make_docx_bytes("Checklist passed"),
            content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
        docx_resp = auditor_client.post(upload_url, {"file": docx_file})
        self.assertEqual(docx_resp.status_code, 201)
        self.assertEqual(docx_resp.data["readability"], Evidence.Readability.MACHINE_READABLE)
        self.assertIn("Checklist passed", docx_resp.data["extracted_text"])

        # Valid text PDF upload -> machine_readable
        pdf_file = SimpleUploadedFile(
            "invoice.pdf",
            _make_text_pdf("Invoice 10042 approved"),
            content_type="application/pdf",
        )
        pdf_resp = auditor_client.post(upload_url, {"file": pdf_file})
        self.assertEqual(pdf_resp.status_code, 201)
        self.assertEqual(pdf_resp.data["readability"], Evidence.Readability.MACHINE_READABLE)
        self.assertIn("Invoice 10042 approved", pdf_resp.data["extracted_text"])

        # Blank/scanned PDF -> manual_review_only
        scanned_pdf = SimpleUploadedFile(
            "scanned.pdf",
            _make_blank_pdf(),
            content_type="application/pdf",
        )
        scan_resp = auditor_client.post(upload_url, {"file": scanned_pdf})
        self.assertEqual(scan_resp.status_code, 201)
        self.assertEqual(scan_resp.data["readability"], Evidence.Readability.MANUAL_REVIEW_ONLY)
        self.assertEqual(scan_resp.data["extracted_text"], "")

        # Valid PNG image -> manual_review_only
        png_file = SimpleUploadedFile("receipt.png", _MINIMAL_PNG, content_type="image/png")
        png_resp = auditor_client.post(upload_url, {"file": png_file})
        self.assertEqual(png_resp.status_code, 201)
        self.assertEqual(png_resp.data["readability"], Evidence.Readability.MANUAL_REVIEW_ONLY)

        # Invalid extension / spoofed content / mismatched MIME / empty / oversized
        self.assertEqual(
            auditor_client.post(
                upload_url,
                {
                    "file": SimpleUploadedFile(
                        "evil.html", b"<script>1</script>", content_type="text/html"
                    )
                },
            ).status_code,
            400,
        )
        self.assertEqual(
            auditor_client.post(
                upload_url,
                {"file": SimpleUploadedFile("fake.png", b"not a png", content_type="image/png")},
            ).status_code,
            400,
        )
        self.assertEqual(
            auditor_client.post(
                upload_url,
                {"file": SimpleUploadedFile("bad.txt", b"hello", content_type="text/html")},
            ).status_code,
            400,
        )
        self.assertEqual(
            auditor_client.post(
                upload_url,
                {"file": SimpleUploadedFile("empty.txt", b"", content_type="text/plain")},
            ).status_code,
            400,
        )
        with override_settings(EVIDENCE_MAX_UPLOAD_BYTES=10):
            self.assertEqual(
                auditor_client.post(
                    upload_url,
                    {"file": SimpleUploadedFile("big.txt", b"x" * 20, content_type="text/plain")},
                ).status_code,
                400,
            )

        # Authorized download succeeds with security headers
        download_url = reverse(
            "api:evidence-download",
            kwargs={"project_id": self.project.pk, "evidence_id": ev_id},
        )
        dl = viewer_client.get(download_url)
        self.assertEqual(dl.status_code, 200)
        self.assertEqual(dl["X-Content-Type-Options"], "nosniff")
        self.assertIn("attachment", dl["Content-Disposition"])
        self.assertEqual(b"".join(dl.streaming_content), b"Approval confirmed by CFO")

        # Unauthorized & cross-org downloads blocked
        self.assertEqual(self._client_for(None).get(download_url).status_code, 401)
        self.assertEqual(biz_client.get(download_url).status_code, 403)
        self.assertEqual(foreign_client.get(download_url).status_code, 404)
        self.assertEqual(
            auditor_client.get(
                reverse(
                    "api:evidence-download",
                    kwargs={"project_id": self.unassigned_project.pk, "evidence_id": ev_id},
                )
            ).status_code,
            404,
        )

        # Evidence metadata detail never exposes storage path
        detail = auditor_client.get(
            reverse(
                "api:evidence-detail",
                kwargs={"project_id": self.project.pk, "evidence_id": ev_id},
            )
        )
        self.assertEqual(detail.status_code, 200)
        self.assertNotIn(self.temp_media, str(detail.data))
        self.assertEqual(
            auditor_client.delete(
                reverse(
                    "api:evidence-detail",
                    kwargs={"project_id": self.project.pk, "evidence_id": ev_id},
                )
            ).status_code,
            405,
        )

    # ---------- Security Regression Tests ----------

    def test_performer_ownership_and_returned_test_takeover(self):
        admin_b = self._make_member("api-admin-b", Membership.Role.ADMIN, self.org)
        admin_a_client = self._client_for(self.admin.user)
        admin_b_client = self._client_for(admin_b.user)
        pm_client = self._client_for(self.pm.user)

        tests_url = reverse("api:control-test-list", kwargs={"project_id": self.project.pk})

        # Client cannot override performed_by during creation
        override_resp = admin_a_client.post(
            tests_url,
            {"control": self.control.pk, "performed_by": admin_b.pk},
            format="json",
        )
        self.assertEqual(override_resp.status_code, 400)

        # 1. Admin A creates a ControlTest
        create_resp = admin_a_client.post(
            tests_url,
            {"control": self.control.pk, "round": "interim", "test_steps": ["Step 1"]},
            format="json",
        )
        self.assertEqual(create_resp.status_code, 201)
        self.assertEqual(create_resp.data["performed_by_membership_id"], self.admin.pk)
        test_id = create_resp.data["id"]

        detail_url = reverse(
            "api:control-test-detail",
            kwargs={"project_id": self.project.pk, "control_test_id": test_id},
        )
        start_url = reverse(
            "api:control-test-start",
            kwargs={"project_id": self.project.pk, "control_test_id": test_id},
        )
        submit_url = reverse(
            "api:control-test-submit",
            kwargs={"project_id": self.project.pk, "control_test_id": test_id},
        )
        samples_url = reverse(
            "api:sample-list",
            kwargs={"project_id": self.project.pk, "control_test_id": test_id},
        )
        signoff_url = reverse(
            "api:test-signoff-list",
            kwargs={"project_id": self.project.pk, "control_test_id": test_id},
        )

        # 2-5. Admin B cannot edit, start, add samples, or submit Admin A's draft test
        self.assertEqual(
            admin_b_client.patch(detail_url, {"conclusion": "hijack"}, format="json").status_code,
            403,
        )
        self.assertEqual(admin_b_client.post(start_url).status_code, 403)
        self.assertEqual(
            admin_b_client.post(samples_url, {"source": "manual"}, format="json").status_code,
            403,
        )
        self.assertEqual(admin_b_client.post(submit_url).status_code, 403)

        # 6. Admin A starts, creates sample, uploads evidence, edits, submits
        self.assertEqual(admin_a_client.post(start_url).status_code, 200)
        sample_resp = admin_a_client.post(
            samples_url,
            {"source": "manual", "reference": "S-1", "result": "pass"},
            format="json",
        )
        self.assertEqual(sample_resp.status_code, 201)
        sample_id = sample_resp.data["id"]
        sample_detail_url = reverse(
            "api:sample-detail",
            kwargs={"project_id": self.project.pk, "sample_id": sample_id},
        )
        upload_url = reverse(
            "api:evidence-list",
            kwargs={"project_id": self.project.pk, "sample_id": sample_id},
        )

        # Admin B cannot modify sample or upload evidence to Admin A's active test
        self.assertEqual(
            admin_b_client.patch(sample_detail_url, {"notes": "nope"}, format="json").status_code,
            403,
        )
        self.assertEqual(
            admin_b_client.post(
                upload_url,
                {"file": SimpleUploadedFile("b.txt", b"by b", content_type="text/plain")},
            ).status_code,
            403,
        )

        # Admin A can upload evidence and submit
        self.assertEqual(
            admin_a_client.post(
                upload_url,
                {"file": SimpleUploadedFile("a.txt", b"by a", content_type="text/plain")},
            ).status_code,
            201,
        )
        self.assertEqual(admin_a_client.post(submit_url).status_code, 200)

        # Evidence upload rejected while submitted
        self.assertEqual(
            admin_a_client.post(
                upload_url,
                {"file": SimpleUploadedFile("late.txt", b"late", content_type="text/plain")},
            ).status_code,
            400,
        )

        # PM returns the test
        self.assertEqual(
            pm_client.post(
                signoff_url, {"decision": "returned", "comment": "Please recheck"}, format="json"
            ).status_code,
            201,
        )

        # Admin B cannot silently edit/upload/submit a returned test without explicit takeover
        self.assertEqual(
            admin_b_client.patch(detail_url, {"conclusion": "silent"}, format="json").status_code,
            403,
        )
        self.assertEqual(
            admin_b_client.patch(sample_detail_url, {"notes": "silent"}, format="json").status_code,
            403,
        )
        self.assertEqual(
            admin_b_client.post(
                upload_url,
                {"file": SimpleUploadedFile("silent.txt", b"no", content_type="text/plain")},
            ).status_code,
            403,
        )

        # 7-8. Admin B explicitly takes over via returned -> in_progress
        takeover = admin_b_client.post(start_url)
        self.assertEqual(takeover.status_code, 200)
        self.assertEqual(takeover.data["status"], ControlTest.Status.IN_PROGRESS)
        self.assertEqual(takeover.data["performed_by_membership_id"], admin_b.pk)

        # 9. Admin A can no longer modify the test, sample, or evidence after takeover
        self.assertEqual(
            admin_a_client.patch(detail_url, {"conclusion": "stale"}, format="json").status_code,
            403,
        )
        self.assertEqual(
            admin_a_client.patch(sample_detail_url, {"notes": "stale"}, format="json").status_code,
            403,
        )
        self.assertEqual(
            admin_a_client.post(
                upload_url,
                {"file": SimpleUploadedFile("stale.txt", b"no", content_type="text/plain")},
            ).status_code,
            403,
        )
        self.assertEqual(admin_a_client.post(submit_url).status_code, 403)

        # 10. Admin B continues testing and submits
        self.assertEqual(
            admin_b_client.patch(
                detail_url, {"conclusion": "Verified by B"}, format="json"
            ).status_code,
            200,
        )
        self.assertEqual(admin_b_client.post(submit_url).status_code, 200)

        # 11. Admin B cannot approve their own work
        self.assertEqual(
            admin_b_client.post(signoff_url, {"decision": "approved"}, format="json").status_code,
            403,
        )

        # 12. Admin A can approve Admin B's submitted work
        approve = admin_a_client.post(
            signoff_url,
            {"decision": "approved", "comment": "Approved after takeover"},
            format="json",
        )
        self.assertEqual(approve.status_code, 201)

        # 13. Signed-off test cannot be taken over, modified, or receive evidence
        self.assertEqual(admin_b_client.post(start_url).status_code, 400)
        self.assertEqual(
            admin_b_client.patch(
                detail_url, {"conclusion": "post-signoff"}, format="json"
            ).status_code,
            400,
        )
        self.assertEqual(
            admin_b_client.post(
                upload_url,
                {"file": SimpleUploadedFile("post.txt", b"no", content_type="text/plain")},
            ).status_code,
            400,
        )

    def test_signoff_rejects_pm_self_approval_and_missing_performer(self):
        # PM recorded directly as performed_by (e.g. legacy/reassigned state) cannot self-approve
        pm_test = ControlTest.objects.create(
            control=self.control,
            status=ControlTest.Status.SUBMITTED,
            performed_by=self.pm,
        )
        pm_signoff_url = reverse(
            "api:test-signoff-list",
            kwargs={"project_id": self.project.pk, "control_test_id": pm_test.pk},
        )
        self.assertEqual(
            self._client_for(self.pm.user)
            .post(pm_signoff_url, {"decision": "approved"}, format="json")
            .status_code,
            403,
        )
        # Admin can approve PM's submitted test
        self.assertEqual(
            self._client_for(self.admin.user)
            .post(pm_signoff_url, {"decision": "approved"}, format="json")
            .status_code,
            201,
        )

        # Missing performer (inconsistent ownership) cannot be approved
        unowned_test = ControlTest.objects.create(
            control=self.control,
            status=ControlTest.Status.SUBMITTED,
            performed_by=None,
        )
        unowned_url = reverse(
            "api:test-signoff-list",
            kwargs={"project_id": self.project.pk, "control_test_id": unowned_test.pk},
        )
        self.assertEqual(
            self._client_for(self.admin.user)
            .post(unowned_url, {"decision": "approved"}, format="json")
            .status_code,
            403,
        )

    def test_authorization_runs_before_foreign_key_serializer_validation(self):
        pm_client = self._client_for(self.pm.user)
        viewer_client = self._client_for(self.viewer.user)
        biz_client = self._client_for(self.biz.user)
        admin_client = self._client_for(self.admin.user)

        # Unassigned project with invalid/foreign FK body must return 404, not 400
        self.assertEqual(
            pm_client.post(
                reverse("api:risk-list", kwargs={"project_id": self.unassigned_project.pk}),
                {"objective": self.foreign_objective.pk, "title": "Probe"},
                format="json",
            ).status_code,
            404,
        )
        self.assertEqual(
            pm_client.post(
                reverse("api:risk-control-list", kwargs={"project_id": self.unassigned_project.pk}),
                {"risk": self.risk.pk, "control": self.foreign_control.pk},
                format="json",
            ).status_code,
            404,
        )

        # Foreign organization project with invalid body must return 404, not 400
        self.assertEqual(
            admin_client.post(
                reverse("api:control-test-list", kwargs={"project_id": self.foreign_project.pk}),
                {"control": 999999},
                format="json",
            ).status_code,
            404,
        )

        # Lacking role permission with invalid/foreign FK body must return 403, not 400
        self.assertEqual(
            viewer_client.post(
                reverse("api:risk-list", kwargs={"project_id": self.project.pk}),
                {"objective": self.foreign_objective.pk, "title": "Probe"},
                format="json",
            ).status_code,
            403,
        )
        self.assertEqual(
            pm_client.post(
                reverse("api:control-test-list", kwargs={"project_id": self.project.pk}),
                {"control": self.other_control.pk},
                format="json",
            ).status_code,
            403,
        )
        self.assertEqual(
            biz_client.post(
                reverse("api:risk-control-list", kwargs={"project_id": self.project.pk}),
                {"risk": 999999, "control": 999999},
                format="json",
            ).status_code,
            403,
        )

        # Cross-project nested sample/evidence URLs with invalid payload return 404, not 400
        foreign_test = ControlTest.objects.create(
            control=self.other_control,
            status=ControlTest.Status.IN_PROGRESS,
            performed_by=self.admin,
        )
        foreign_sample = Sample.objects.create(
            control_test=foreign_test,
            source=Sample.Source.MANUAL,
            created_by=self.admin,
        )
        self.assertEqual(
            admin_client.post(
                reverse(
                    "api:sample-list",
                    kwargs={"project_id": self.project.pk, "control_test_id": foreign_test.pk},
                ),
                {"source": "invalid_source"},
                format="json",
            ).status_code,
            404,
        )
        self.assertEqual(
            admin_client.post(
                reverse(
                    "api:evidence-list",
                    kwargs={"project_id": self.project.pk, "sample_id": foreign_sample.pk},
                ),
                {},
            ).status_code,
            404,
        )

    def test_evidence_upload_cleans_up_stored_file_on_db_save_failure(self):
        test_obj = ControlTest.objects.create(
            control=self.control,
            status=ControlTest.Status.IN_PROGRESS,
            performed_by=self.auditor,
        )
        sample = Sample.objects.create(
            control_test=test_obj,
            source=Sample.Source.MANUAL,
            created_by=self.auditor,
        )
        upload_url = reverse(
            "api:evidence-list",
            kwargs={"project_id": self.project.pk, "sample_id": sample.pk},
        )
        auditor_client = self._client_for(self.auditor.user)

        with patch.object(Evidence, "save", side_effect=RuntimeError("simulated db failure")):
            with self.assertRaises(RuntimeError):
                auditor_client.post(
                    upload_url,
                    {
                        "file": SimpleUploadedFile(
                            "cleanup.txt", b"rollback me", content_type="text/plain"
                        )
                    },
                )

        self.assertEqual(Evidence.objects.count(), 0)
        stored_files = [
            os.path.join(root, f) for root, _, files in os.walk(self.temp_media) for f in files
        ]
        self.assertEqual(stored_files, [])

    def test_samples_and_evidence_require_in_progress_test(self):
        auditor_client = self._client_for(self.auditor.user)

        tests_url = reverse(
            "api:control-test-list",
            kwargs={"project_id": self.project.pk},
        )

        create_response = auditor_client.post(
            tests_url,
            {"control": self.control.pk},
            format="json",
        )

        self.assertEqual(create_response.status_code, 201)

        test_id = create_response.data["id"]

        control_test = ControlTest.objects.get(pk=test_id)

        # Create a sample directly as test setup.
        # Normal API creation must be blocked while the test is Draft.
        sample = Sample.objects.create(
            control_test=control_test,
            source=Sample.Source.MANUAL,
            created_by=self.auditor,
        )

        samples_url = reverse(
            "api:sample-list",
            kwargs={
                "project_id": self.project.pk,
                "control_test_id": test_id,
            },
        )

        sample_detail_url = reverse(
            "api:sample-detail",
            kwargs={
                "project_id": self.project.pk,
                "sample_id": sample.pk,
            },
        )

        evidence_url = reverse(
            "api:evidence-list",
            kwargs={
                "project_id": self.project.pk,
                "sample_id": sample.pk,
            },
        )

        # Sample creation, modification and evidence upload are blocked in Draft.
        self.assertEqual(
            auditor_client.post(
                samples_url,
                {"source": "manual"},
                format="json",
            ).status_code,
            400,
        )

        self.assertEqual(
            auditor_client.patch(
                sample_detail_url,
                {"notes": "Not allowed yet"},
                format="json",
            ).status_code,
            400,
        )

        self.assertEqual(
            auditor_client.post(
                evidence_url,
                {
                    "file": SimpleUploadedFile(
                        "draft.txt",
                        b"Draft evidence",
                        content_type="text/plain",
                    )
                },
            ).status_code,
            400,
        )

        start_url = reverse(
            "api:control-test-start",
            kwargs={
                "project_id": self.project.pk,
                "control_test_id": test_id,
            },
        )

        # Explicit start enables sample creation and evidence operations.
        self.assertEqual(
            auditor_client.post(start_url).status_code,
            200,
        )

        sample_response = auditor_client.post(
            samples_url,
            {"source": "manual"},
            format="json",
        )

        self.assertEqual(sample_response.status_code, 201)

        # Evidence upload is allowed after the test starts.
        evidence_response = auditor_client.post(
            evidence_url,
            {
                "file": SimpleUploadedFile(
                    "active.txt",
                    b"Active test evidence",
                    content_type="text/plain",
                )
            },
        )

        self.assertEqual(evidence_response.status_code, 201)
