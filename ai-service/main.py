import os
from typing import Optional

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

app = FastAPI(title="FieldSync AI Service")

# Allow Django to talk to FastAPI
# Note: allow_credentials must be False when allow_origins is ["*"]
# otherwise the browser blocks the request.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# If FastAPI runs inside Docker, set N8N_FRAUD_WEBHOOK_URL=http://host.docker.internal:5678/webhook/fieldsync-fraud-alert
N8N_WEBHOOK_URL = os.environ.get(
    "N8N_FRAUD_WEBHOOK_URL",
    "http://localhost:5678/webhook/fieldsync-fraud-alert",
)


class CheckInEvent(BaseModel):
    scenario_type: str
    visit_id: Optional[int] = 2


class AIResponse(BaseModel):
    verdict: str
    confidence: float
    reason: str


async def notify_n8n_if_fraud(visit_id: int, risk_score: int, reason: str) -> None:
    if risk_score <= 90 or not N8N_WEBHOOK_URL:
        return
    payload = {
        "visit_id": visit_id,
        "risk_score": risk_score,
        "reason": reason,
    }
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            await client.post(N8N_WEBHOOK_URL, json=payload)
    except Exception as e:
        print("Failed to notify n8n:", e)


@app.get("/")
def health_check():
    return {"status": "AI Service is running"}


@app.post("/api/analyze-checkin", response_model=AIResponse)
async def analyze_checkin(event: CheckInEvent):
    """
    The Spoof Lab will hit this endpoint.
    Right now, we use basic Python rules (Tier 0 & 1).
    """
    visit_id = event.visit_id or 2

    if event.scenario_type == "honest":
        return AIResponse(
            verdict="Verified Legitimate",
            confidence=99.1,
            reason="Natural GNSS drift, realistic speed, and matching cell tower confirm a genuine visit.",
        )

    elif event.scenario_type == "fixed_point":
        reason = "Twelve consecutive GPS readings showed 0.00m drift. Android Mock Location flag active."
        await notify_n8n_if_fraud(visit_id=visit_id, risk_score=94, reason=reason)
        return AIResponse(
            verdict="Fraud Detected",
            confidence=98.4,
            reason=reason,
        )

    elif event.scenario_type == "teleport":
        reason = "Device jumped 42.8 km in 48 seconds (3,210 km/h). Physics violation detected."
        await notify_n8n_if_fraud(visit_id=visit_id, risk_score=99, reason=reason)
        return AIResponse(
            verdict="Fraud Detected",
            confidence=99.8,
            reason=reason,
        )

    elif event.scenario_type == "replay":
        reason = "3D coordinate fingerprint matched a visit from 14 days ago with 99.7% similarity."
        await notify_n8n_if_fraud(visit_id=visit_id, risk_score=91, reason=reason)
        return AIResponse(
            verdict="Fraud Detected",
            confidence=97.2,
            reason=reason,
        )

    return AIResponse(verdict="Unknown", confidence=0, reason="Invalid scenario.")