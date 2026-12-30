"""Editing extracted fields, exporting letters, and input a real client can send."""
import io
from datetime import timedelta
from unittest.mock import patch

import fitz
import pytest
from sqlalchemy import select

from app.jobs import worker
from app.models import AuditLog, DenialClaim, Document, Job
from app.models.base import utcnow
from app.models.job import JOB_FAILED
from app.repositories import jobs as jobs_repo


@pytest.fixture
def claim(db, user):
    row = DenialClaim(payer="Aetna", patient_id="P-1", cpt_codes="29881", classification="medical_necessity",
                      denial_reason="old reason", risk_score=50, user_id=user.id, status="analyzed")
    db.add(row)
    db.commit()
    return row


def test_corrections_are_saved_audited_and_used_for_the_appeal(client, user, auth_headers, db, claim):
    headers = auth_headers(user)
    res = client.patch(f"/claims/{claim.id}", headers=headers,
                       json={"payer": "UnitedHealthcare", "cpt_codes": ["27447", " "], "patient_id": None})
    assert res.status_code == 200, res.text
    body = res.json()
    assert (body["payer"], body["cpt_codes"], body["patient_id"]) == ("UnitedHealthcare", ["27447"], None)
    assert body["denial_reason"] == "old reason"       # untouched
    entry = db.scalars(select(AuditLog).where(AuditLog.action == "claim.updated")).one()
    assert entry.details == {"fields": ["cpt_codes", "patient_id", "payer"]}

    with patch("app.services.claim_service.retrieve_policy", return_value=[]), \
         patch("app.services.claim_service.generate_appeal",
               return_value={"appeal_letter": "x", "confidence_score": 1}) as draft:
        client.post(f"/claims/{claim.id}/appeal", headers=headers)
        worker.process_pending()
    assert draft.call_args.args[0]["payer"] == "UnitedHealthcare"


def test_only_the_owner_can_edit(client, other_user, auth_headers, db, claim):
    assert client.patch(f"/claims/{claim.id}", headers=auth_headers(other_user), json={"payer": "x"}).status_code == 404
    db.add(DenialClaim(id=999, payer="Demo", user_id=None, status="analyzed"))
    db.commit()
    assert client.patch("/claims/999", headers=auth_headers(other_user), json={"payer": "x"}).status_code == 403
    assert client.patch(f"/claims/{claim.id}", json={"payer": "x"}).status_code == 401


def test_internal_fields_cannot_be_edited(client, user, auth_headers, claim):
    res = client.patch(f"/claims/{claim.id}", headers=auth_headers(user), json={"risk_score": 0, "user_id": 1})
    assert res.status_code == 422


def test_double_click_reuses_the_running_job(client, user, auth_headers, db, claim):
    first = client.post(f"/claims/{claim.id}/appeal", headers=auth_headers(user)).json()
    second = client.post(f"/claims/{claim.id}/appeal", headers=auth_headers(user)).json()
    assert first["job_id"] == second["job_id"]
    assert len(db.scalars(select(Job)).all()) == 1


def test_missing_upload_gets_a_clear_message(client, user, auth_headers, db, claim):
    db.add(Document(claim_id=claim.id, stored_filename="gone.pdf", size_bytes=1, sha256="a" * 64))
    db.commit()
    client.post(f"/claims/{claim.id}/analyze", headers=auth_headers(user))
    worker.process_pending()
    assert "upload the PDF again" in client.get(f"/claims/{claim.id}", headers=auth_headers(user)).json()["error_message"]


def test_job_that_keeps_killing_its_worker_is_not_retried_forever(db, claim):
    job = jobs_repo.enqueue(db, "analyze_claim", claim_id=claim.id, max_attempts=1)
    db.commit()
    jobs_repo.claim_next(db)
    job.started_at = utcnow() - timedelta(minutes=30)
    db.commit()
    assert worker.sweep_stale(db) == 0
    db.expire_all()
    assert db.get(Job, job.id).status == JOB_FAILED and db.get(DenialClaim, claim.id).status == "failed"


def _export(client, headers, letter, claim):
    res = client.post("/export/export-pdf", headers=headers, json={
        "appeal_letter": letter, "structured_claim": claim, "confidence_score": 1, "classification": "x"})
    assert res.status_code == 200, res.text
    with fitz.open(stream=res.content, filetype="pdf") as doc:
        return "".join(page.get_text() for page in doc)


def test_pdf_export_survives_markup_and_missing_fields(client, user, auth_headers):
    text = _export(client, auth_headers(user), "BMI < 40 & pain > 6 weeks\n<b>unclosed, angle ≥ 30°",
                   {"payer": "A & B <Health>", "patient_id": None, "cpt_codes": None})
    assert "BMI < 40 & pain > 6 weeks" in text and "<b>unclosed" in text and ">= 30°" in text
    assert "A & B <Health>" in text and "None" not in text


def test_overlong_client_headers_do_not_break_requests(client, user, auth_headers, db):
    # Postgres rejects values longer than the audit_logs columns.
    res = client.post("/auth/login", json={"email": user.email, "password": "password123"},
                      headers={"X-Request-ID": "r" * 500, "X-Forwarded-For": "9" * 500})
    assert res.status_code == 200
    entry = db.scalars(select(AuditLog)).one()
    assert len(entry.request_id) == 64 and len(entry.ip_address) == 64


@patch("app.routes.prior_auth.retrieve_policy", return_value=[])
@patch("app.routes.prior_auth.client")
def test_prior_auth_documents_warns_about_unreadable_files(mock_client, _retrieve, client, user, auth_headers):
    mock_client.chat.completions.create.side_effect = RuntimeError("secret vendor detail")
    res = client.post("/api/prior-auth-check-documents", headers=auth_headers(user),
                      data={"payer": "Aetna", "cpt_codes": "29881", "procedure_name": "Knee arthroscopy"},
                      files=[("files", ("a.txt", io.BytesIO(b"six weeks of PT failed"), "text/plain")),
                             ("files", ("old.doc", io.BytesIO(b"\xd0\xcf\x11\xe0"), "application/msword"))])
    assert res.status_code == 200, res.text
    body = res.json()
    assert [d["filename"] for d in body["documents_processed"]] == ["a.txt"]
    assert "save it as .docx" in body["warnings"][0]
    assert "secret vendor detail" not in res.text
    assert "Knee arthroscopy" in mock_client.chat.completions.create.call_args.kwargs["messages"][0]["content"]
