"""
Routes behind the Database tab. The paths keep the name of
CLAIRO's first database host, because the frontend and MCP server call them.

  GET  /insforge/status        database health check and claim counts
  GET  /insforge/live-claims   the most recent claims
  POST /insforge/agent-run     answers a question using claim data read for that request

All reads are scoped to the caller: a user sees their own claims plus the shared
demo data; admins see everything.
"""
import json
import logging
import time
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import DATABASE_URL
from app.database import get_db
from app.limiter import limiter
from app.models import DenialClaim, User
from app.repositories.claims import risk_level, visibility_clause
from app.security.auth import get_current_user
from app.services.analytics_service import get_denials_by_payer
from app.services.groq_services import CHAT_MODEL, client
from app.services.llm_json import parse_json_object
from app.services.payers import normalize_payer

router = APIRouter()
logger = logging.getLogger(__name__)

IS_POSTGRES = DATABASE_URL.startswith("postgresql")
DB_LABEL = "PostgreSQL" if IS_POSTGRES else "SQLite (local fallback)"


def _scope(user: User) -> list:
    clause = visibility_clause(user)
    return [] if clause is None else [clause]


@router.get("/status")
def insforge_status(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Confirms the database is reachable and returns live claim stats."""
    is_insforge, backend = IS_POSTGRES, DB_LABEL
    scope = _scope(user)
    try:
        t0 = time.time()
        total = db.scalar(select(func.count(DenialClaim.id)).where(*scope)) or 0
        high_risk = db.scalar(
            select(func.count(DenialClaim.id)).where(DenialClaim.risk_score >= 70, *scope)
        ) or 0
        appeals = db.scalar(
            select(func.count(DenialClaim.id)).where(DenialClaim.appeal_generated == 1, *scope)
        ) or 0
        query_ms = round((time.time() - t0) * 1000, 1)
        return {
            "backend": backend,
            "insforge_connected": is_insforge,
            "status": "healthy",
            "query_latency_ms": query_ms,
            "live_stats": {
                "total_claims": total,
                "high_risk_claims": high_risk,
                "appeals_generated": appeals,
                "appeal_rate_pct": round(appeals / total * 100, 1) if total else 0,
            },
        }
    except Exception:
        return {"backend": backend, "insforge_connected": is_insforge,
                "status": "error", "error": "Database query failed."}


@router.get("/live-claims")
def insforge_live_claims(
    limit: int = 20, db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    """Most recent claims, newest first (the live feed in the Database tab)."""
    rows = db.scalars(
        select(DenialClaim).where(*_scope(user)).order_by(DenialClaim.id.desc())
        .limit(max(1, min(limit, 100)))
    ).all()
    return {
        "claims": [
            {
                "id": r.id,
                "payer": r.payer or "-",
                "patient_id": r.patient_id or "-",
                "cpt_codes": r.cpt_codes or "-",
                "classification": r.classification or "-",
                "risk_score": r.risk_score,
                "risk_level": risk_level(r.risk_score),
                "appeal_generated": bool(r.appeal_generated),
                "service_date": r.service_date or "-",
                "created_at": r.created_at or "-",
            }
            for r in rows
        ],
        "total_returned": len(rows),
    }


class AgentRunRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    payer: Optional[str] = None
    cpt_codes: Optional[list[str]] = None


@router.post("/agent-run")
@limiter.limit("10/minute")
def insforge_agent_run(
    request: Request,
    payload: AgentRunRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Read claim data from the database, then have the LLM answer from it."""
    scope = _scope(user)
    total_claims = db.scalar(select(func.count(DenialClaim.id)).where(*scope)) or 0

    appeals = db.scalar(
        select(func.count(DenialClaim.id)).where(DenialClaim.appeal_generated == 1, *scope)
    ) or 0
    by_payer = get_denials_by_payer(db, user)

    payer_filter = payload.payer
    payer_stats = None
    payer_clause = []
    if payer_filter:
        # Letters spell payers in full ("UnitedHealthcare"), the picker uses "UHC".
        wanted = normalize_payer(payer_filter)
        names = [p["payer"] for p in by_payer if p["payer"] and normalize_payer(p["payer"]) == wanted]
        payer_clause = [DenialClaim.payer.in_(names)]
        count = db.scalar(
            select(func.count(DenialClaim.id)).where(*payer_clause, *scope)
        ) or 0
        avg_risk = db.scalar(
            select(func.avg(DenialClaim.risk_score)).where(*payer_clause, *scope)
        )
        payer_stats = {
            "payer": payer_filter,
            "total_denials": count,
            "avg_risk_score": round(float(avg_risk), 1) if avg_risk else None,
        }

    high_risk = db.scalars(
        select(DenialClaim).where(DenialClaim.risk_score >= 70, *payer_clause, *scope)
        .order_by(DenialClaim.risk_score.desc(), DenialClaim.id.desc()).limit(5)
    ).all()

    high_risk_context = [
        {
            "id": r.id, "payer": r.payer, "cpt_codes": r.cpt_codes,
            "classification": r.classification, "risk_score": r.risk_score,
            "denial_reason": r.denial_reason,
        }
        for r in high_risk
    ]

    db_context_str = json.dumps({
        "total_claims": total_claims,
        "appeals_generated": appeals,
        "denials_by_payer": by_payer[:15],
        "payer_stats": payer_stats,
        "highest_risk_claims": high_risk_context,
        "cpt_codes_of_interest": payload.cpt_codes,
    }, indent=2)

    prompt = f"""You answer questions about a medical practice's insurance denials.
The data below was just read from CLAIRO's database. Use only that data.

USER QUERY: {payload.query}

LIVE DATA:
{db_context_str}

Instructions:
- If the data does not contain the answer, say so instead of guessing
- Be specific: cite claim counts, risk scores, and payer names from the data
- If the data is sparse (few claims), say so and do not generalize from it
- End with one concrete action recommendation for the practice
- Write plainly, in under 300 words. Do not use em dashes

Return ONLY valid JSON:
{{
  "summary": "<2-3 sentence direct answer citing the data>",
  "key_findings": ["<finding 1>", "<finding 2>", "<finding 3>"],
  "recommendation": "<one concrete action>"
}}"""

    try:
        response = client.chat.completions.create(
            model=CHAT_MODEL,
            task="insforge_agent",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
        )
        raw = (response.choices[0].message.content or "").strip()
    except Exception as exc:
        logger.exception("agent synthesis failed")
        raise HTTPException(
            status_code=502, detail="The AI service is temporarily unavailable. Please try again."
        ) from exc

    agent_output = parse_json_object(raw) or {
        "summary": raw[:400].replace("\u2014", "-"), "key_findings": [], "recommendation": "",
    }
    findings = agent_output.get("key_findings") or []
    agent_output["key_findings"] = [str(f) for f in (findings if isinstance(findings, list) else [findings])]
    agent_output["data_source"] = DB_LABEL

    return {
        "query": payload.query,
        "insforge_context": {
            "total_claims": total_claims,
            "payer_stats": payer_stats,
            "high_risk_claims_sampled": len(high_risk_context),
        },
        "agent_response": agent_output,
    }
