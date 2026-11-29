import re

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from rest_framework.test import APITestCase

from apps.accounts.models import Role, User
from apps.directory.models import Office
from apps.documents.models import AuditLog, Document


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend", MEDIA_ROOT="/tmp/dt-test-media",
                   SECURE_SSL_REDIRECT=False)
class LifecycleTests(APITestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()  # reset throttles between tests
        self.records = Office.objects.create(name="Records", code="records", is_active=True)
        self.acct = Office.objects.create(name="Accounting", code="acct", is_active=True)
        self.hr = Office.objects.create(name="HR", code="hr", is_active=True)
        mk = lambda n, r, o: User.objects.create_user(n, password="pw-for-tests-123", role=r, office=o)
        self.recv = mk("recv", Role.RECEIVING_OFFICER, self.records)
        self.staff = mk("staff", Role.OFFICE_PERSONNEL, self.acct)
        self.approver = mk("appr", Role.APPROVING_OFFICER, self.acct)
        self.other = mk("other", Role.OFFICE_PERSONNEL, self.hr)
        self.admin = mk("adm", Role.ADMIN, None)

    # helpers
    def submit(self, email="juan@example.com"):
        r = self.client.post("/api/public/submissions/", {
            "title": "Scholarship request", "submitter_name": "Juan", "submitter_email": email,
            "category": "financial", "file": SimpleUploadedFile("req.pdf", b"%PDF-1.4 test")}, format="multipart")
        self.assertEqual(r.status_code, 201, r.content)
        return r.data["id"]

    def verify(self, doc_id):
        code = re.search(r"code is (\d{6})", mail.outbox[-1].body).group(1)
        r = self.client.post(f"/api/public/submissions/{doc_id}/verify/", {"code": code})
        self.assertEqual(r.status_code, 200, r.content)

    def as_(self, user):
        self.client.logout()
        self.client.force_login(user)

    def act(self, doc_id, name, data=None, expect=200):
        r = self.client.post(f"/api/documents/{doc_id}/{name}/", data or {}, format="json")
        self.assertEqual(r.status_code, expect, r.content)
        return r

    def registered(self):
        d = self.submit(); self.verify(d)
        self.as_(self.recv)
        self.act(d, "register", {"confidentiality": "internal", "category": "financial"})
        return d

    # tests
    def test_no_tracking_number_before_registration(self):
        d = self.submit()
        self.assertIsNone(Document.objects.get(pk=d).tracking_number)
        self.verify(d)
        self.assertIsNone(Document.objects.get(pk=d).tracking_number)

    def test_wrong_code_attempts_are_counted_and_lock(self):
        d = self.submit()
        for _ in range(5):
            self.assertEqual(self.client.post(f"/api/public/submissions/{d}/verify/", {"code": "000000"}).status_code, 400)
        self.assertEqual(Document.objects.get(pk=d).verification_attempts, 5)
        code = re.search(r"code is (\d{6})", mail.outbox[-1].body).group(1)
        self.assertEqual(self.client.post(f"/api/public/submissions/{d}/verify/", {"code": code}).status_code, 400)

    def test_tracking_number_unique_and_issued_once(self):
        a, b = self.registered(), self.registered()
        na, nb = Document.objects.get(pk=a).tracking_number, Document.objects.get(pk=b).tracking_number
        self.assertRegex(na, r"^DT-\d{4}-\d{6}$")
        self.assertNotEqual(na, nb)
        self.act(a, "register", expect=400)
        self.assertEqual(Document.objects.get(pk=a).tracking_number, na)

    def test_full_lifecycle_requires_receipt(self):
        d = self.registered()
        self.act(d, "route", {"office": self.acct.id, "note": "please process"})
        # sender cannot skip receipt; wrong office cannot receive; destination can
        self.as_(self.other)
        self.assertEqual(self.client.post(f"/api/documents/{d}/receive/").status_code, 404)  # not visible
        self.as_(self.staff)
        self.act(d, "process", expect=400)  # still ROUTED, not received
        self.act(d, "receive")
        self.act(d, "process")
        self.act(d, "submit-review")
        self.as_(self.approver)
        self.act(d, "decide", {"decision": "reject", "note": ""}, expect=400)
        self.act(d, "decide", {"decision": "approve"})
        self.act(d, "complete")
        self.as_(self.recv)
        r = self.act(d, "archive")
        self.assertEqual(r.data["status"], "archived")
        self.assertIsNotNone(r.data["retention_review_date"])
        statuses = list(AuditLog.objects.filter(document_id=d).exclude(to_status="").values_list("to_status", flat=True))
        self.assertEqual(statuses, ["submitted", "verified", "registered", "routed", "received", "processing",
                                    "under_review", "approved", "completed", "archived"])

    def test_staff_actions_are_server_side_enforced(self):
        d = self.registered()
        self.as_(self.staff)  # not routed to them yet -> invisible
        self.assertEqual(self.client.post(f"/api/documents/{d}/archive/").status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.post(f"/api/documents/{d}/archive/").status_code, 403)

    def test_public_tracking_is_limited_and_needs_matching_email(self):
        d = self.registered()
        num = Document.objects.get(pk=d).tracking_number
        self.client.logout()
        bad = self.client.post("/api/public/track/", {"tracking_number": num, "email": "x@example.com"}, format="json")
        self.assertEqual(bad.status_code, 404)
        ok = self.client.post("/api/public/track/", {"tracking_number": num, "email": "JUAN@example.com"}, format="json")
        self.assertEqual(ok.status_code, 200)
        for leaked in ("submitter_email", "description", "assigned_to", "history", "attachments"):
            self.assertNotIn(leaked, ok.data)
        self.assertEqual(ok.data["status"], "registered")

    def test_revision_request_and_public_response(self):
        d = self.registered()
        self.act(d, "route", {"office": self.acct.id})
        self.as_(self.staff); self.act(d, "receive"); self.act(d, "process"); self.act(d, "submit-review")
        self.as_(self.approver)
        self.act(d, "decide", {"decision": "revise", "note": "Attach the signed form."})
        num = Document.objects.get(pk=d).tracking_number
        self.client.logout()
        t = self.client.post("/api/public/track/", {"tracking_number": num, "email": "juan@example.com"}, format="json")
        self.assertTrue(t.data["revision_requested"])
        self.assertIn("Attach the signed form.", [e["note"] for e in t.data["timeline"]])
        r = self.client.post("/api/public/revisions/", {"tracking_number": num, "email": "juan@example.com",
                             "file": SimpleUploadedFile("v2.pdf", b"%PDF v2")}, format="multipart")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(Document.objects.get(pk=d).attachments.count(), 2)
        self.assertEqual(Document.objects.get(pk=d).status, "processing")

    def test_highly_confidential_hidden_from_receiving_officer(self):
        d = self.submit(); self.verify(d)
        Document.objects.filter(pk=d).update(confidentiality="highly_confidential")
        self.as_(self.recv)
        self.assertEqual(self.client.get(f"/api/documents/{d}/").status_code, 404)
        self.as_(self.admin)
        self.assertEqual(self.client.get(f"/api/documents/{d}/").status_code, 200)

    def test_upload_validation(self):
        r = self.client.post("/api/public/submissions/", {
            "title": "x", "submitter_name": "J", "submitter_email": "j@example.com",
            "file": SimpleUploadedFile("evil.exe", b"MZ")}, format="multipart")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(Document.objects.count(), 0)

    def test_audit_log_is_append_only(self):
        d = self.submit()
        entry = AuditLog.objects.filter(document_id=d).first()
        with self.assertRaises(PermissionError):
            entry.action = "tamper"; entry.save()
        with self.assertRaises(PermissionError):
            entry.delete()
