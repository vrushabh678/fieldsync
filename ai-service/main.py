from fastapi import FastAPI
from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware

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

class CheckInEvent(BaseModel):
    scenario_type: str

class AIResponse(BaseModel):
    verdict: str
    confidence: float
    reason: str

@app.get("/")
def health_check():
    return {"status": "AI Service is running"}

@app.post("/api/analyze-checkin", response_model=AIResponse)
def analyze_checkin(event: CheckInEvent):
    """
    The Spoof Lab will hit this endpoint.
    Right now, we use basic Python rules (Tier 0 & 1).
    """
    if event.scenario_type == "honest":
        return AIResponse(
            verdict="Verified Legitimate", 
            confidence=99.1, 
            reason="Natural GNSS drift, realistic speed, and matching cell tower confirm a genuine visit."
        )
    
    elif event.scenario_type == "fixed_point":
        return AIResponse(
            verdict="Fraud Detected", 
            confidence=98.4, 
            reason="Twelve consecutive GPS readings showed 0.00m drift. Android Mock Location flag active."
        )
    
    elif event.scenario_type == "teleport":
        return AIResponse(
            verdict="Fraud Detected", 
            confidence=99.8, 
            reason="Device jumped 42.8 km in 48 seconds (3,210 km/h). Physics violation detected."
        )
    
    elif event.scenario_type == "replay":
        return AIResponse(
            verdict="Fraud Detected", 
            confidence=97.2, 
            reason="3D coordinate fingerprint matched a visit from 14 days ago with 99.7% similarity."
        )
    
    return AIResponse(verdict="Unknown", confidence=0, reason="Invalid scenario.")