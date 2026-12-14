import json
import logging
import math
import os
import re
from typing import Any, Literal, Optional

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from groq import AsyncGroq
from pydantic import BaseModel, Field, ValidationError

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("fieldsync-ai")

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
N8N_FRAUD_WEBHOOK_URL = os.environ.get(
    "N8N_FRAUD_WEBHOOK_URL",
    "http://localhost:5678/webhook/fieldsync-fraud-alert",
)
N8N_WEBHOOK_SECRET = os.environ.get("N8N_WEBHOOK_SECRET", "")
FRAUD_RISK_THRESHOLD = 90.0
MAX_STEPS = 6

# ---------------------------------------------------------------------------
# FastAPI App & CORS
# ---------------------------------------------------------------------------
app = FastAPI(title="FieldSync AI Service")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Pydantic Schemas
# ---------------------------------------------------------------------------
class CheckInEvent(BaseModel):
    scenario_type: str
    visit_id: Optional[int] = None


class AIResponse(BaseModel):
    verdict: Literal["Verified Legitimate", "Fraud Detected", "Unknown"]
    confidence: float = Field(..., ge=0.0, le=100.0)
    reason: str


# ---------------------------------------------------------------------------
# Deterministic, Read-Only Tools for the LLM Agent
# ---------------------------------------------------------------------------
SCENARIO_TELEMETRY: dict[str, dict[str, Any]] = {
    "honest": {
        "scenario_type": "honest",
        "prev_lat": 19.017615,
        "prev_lng": 72.856164,
        "lat": 19.076042,
        "lng": 72.877718,
        "seconds_elapsed": 1120,
        "distance_km": 6.88,
        "speed_kmh": 22.1,
        "jitter_m": 3.42,
        "accuracy_m": 8.5,
        "agent": "agent1",
        "outlet": "City Mart",
    },
    "fixed_point": {
        "scenario_type": "fixed_point",
        "prev_lat": 19.076000,
        "prev_lng": 72.877700,
        "lat": 19.076000,
        "lng": 72.877700,
        "seconds_elapsed": 600,
        "distance_km": 0.0,
        "speed_kmh": 0.0,
        "jitter_m": 0.0,
        "accuracy_m": 0.5,
        "agent": "agent1",
        "outlet": "City Mart",
    },
    "teleport": {
        "scenario_type": "teleport",
        "prev_lat": 18.922000,
        "prev_lng": 72.834700,
        "lat": 19.218331,
        "lng": 72.978090,
        "seconds_elapsed": 48,
        "distance_km": 36.2,
        "speed_kmh": 2715.0,
        "jitter_m": 1.10,
        "accuracy_m": 6.0,
        "agent": "agent1",
        "outlet": "City Mart",
    },
    "replay": {
        "scenario_type": "replay",
        "prev_lat": 19.100500,
        "prev_lng": 72.855200,
        "lat": 19.113645,
        "lng": 72.869734,
        "seconds_elapsed": 420,
        "distance_km": 2.11,
        "speed_kmh": 18.1,
        "jitter_m": 2.95,
        "accuracy_m": 7.2,
        "agent": "agent1",
        "outlet": "City Mart",
    },
}

# Mock historical visit signature lookup for replay detection
REPLAY_HISTORY_DB: dict[int, dict[str, Any]] = {
    1: {"matched_historical_visit_id": 88401, "similarity": 0.996, "days_ago": 11},
    2: {"matched_historical_visit_id": 88409, "similarity": 0.998, "days_ago": 14},
    3: {"matched_historical_visit_id": 88412, "similarity": 0.997, "days_ago": 14},
    4: {"matched_historical_visit_id": 88415, "similarity": 0.995, "days_ago": 9},
    5: {"matched_historical_visit_id": 88420, "similarity": 0.999, "days_ago": 7},
}


def get_scenario_telemetry(scenario_type: str) -> dict[str, Any]:
    """Return telemetry metrics for the requested Spoof Lab scenario."""
    key = (scenario_type or "").strip().lower()
    if key not in SCENARIO_TELEMETRY:
        return {"error": f"Unknown scenario_type: {scenario_type}"}
    return SCENARIO_TELEMETRY[key]


def check_teleport(
    lat1: float, lng1: float, lat2: float, lng2: float, seconds: float
) -> dict[str, Any]:
    """Compute great-circle distance (Haversine) and check 140 km/h speed limit."""
    if seconds <= 0:
        return {
            "error": "seconds must be greater than 0",
            "speed_kmh": 0.0,
            "exceeds_limit": True,
            "limit_kmh": 140.0,
        }

    earth_radius_km = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    distance_km = round(earth_radius_km * c, 2)
    speed_kmh = round(distance_km / (seconds / 3600.0), 2)

    return {
        "distance_km": distance_km,
        "seconds": seconds,
        "speed_kmh": speed_kmh,
        "limit_kmh": 140.0,
        "exceeds_limit": speed_kmh > 140.0,
    }


def check_gps_jitter(accuracy_m: float) -> dict[str, Any]:
    """Check whether reported GPS accuracy is suspiciously perfect (< 2m)."""
    suspicious = accuracy_m < 2.0
    return {
        "accuracy_m": accuracy_m,
        "suspiciously_perfect": suspicious,
        "assessment": (
            "Suspiciously perfect GPS accuracy (< 2m) indicating a mock/fixed-point provider."
            if suspicious
            else "Normal consumer GPS accuracy (>= 2m)."
        ),
    }


def check_replay_pattern(visit_id: Optional[int] = None) -> dict[str, Any]:
    """Check whether the visit matches a previously recorded historical GPS trajectory."""
    if visit_id is None:
        return {
            "visit_id": None,
            "replay_detected": False,
            "note": "No visit_id provided for historical lookup.",
        }

    match = REPLAY_HISTORY_DB.get(int(visit_id))
    if match:
        return {
            "visit_id": int(visit_id),
            "replay_detected": True,
            "matched_historical_visit_id": match["matched_historical_visit_id"],
            "similarity": match["similarity"],
            "days_ago": match["days_ago"],
        }
    return {
        "visit_id": int(visit_id),
        "replay_detected": False,
        "note": "No matching historical route signature found.",
    }


TOOL_REGISTRY = {
    "get_scenario_telemetry": get_scenario_telemetry,
    "check_teleport": check_teleport,
    "check_gps_jitter": check_gps_jitter,
    "check_replay_pattern": check_replay_pattern,
}

TOOL_SPECS = [
    {
        "type": "function",
        "function": {
            "name": "get_scenario_telemetry",
            "description": "Fetch GPS telemetry (previous and current coordinates, elapsed seconds, speed, jitter, accuracy) for a check-in scenario.",
            "parameters": {
                "type": "object",
                "properties": {
                    "scenario_type": {
                        "type": "string",
                        "description": "One of: honest, fixed_point, teleport, replay.",
                    }
                },
                "required": ["scenario_type"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_teleport",
            "description": "Calculate travel speed in km/h between two GPS coordinates over elapsed seconds and check if it exceeds the 140 km/h terrestrial limit.",
            "parameters": {
                "type": "object",
                "properties": {
                    "lat1": {"type": "number"},
                    "lng1": {"type": "number"},
                    "lat2": {"type": "number"},
                    "lng2": {"type": "number"},
                    "seconds": {"type": "number"},
                },
                "required": ["lat1", "lng1", "lat2", "lng2", "seconds"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_gps_jitter",
            "description": "Check whether reported GPS accuracy in meters is suspiciously perfect (< 2m) or normal.",
            "parameters": {
                "type": "object",
                "properties": {
                    "accuracy_m": {"type": "number"},
                },
                "required": ["accuracy_m"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_replay_pattern",
            "description": "Check whether the given visit_id matches a historical GPS route replay.",
            "parameters": {
                "type": "object",
                "properties": {
                    "visit_id": {"type": "integer"},
                },
                "required": ["visit_id"],
            },
        },
    },
]

SYSTEM_PROMPT = """You are a strict field-sales GPS fraud investigator for FieldSync AI.
You MUST call the available tools to gather telemetry and verify facts before deciding. Never guess numbers or skip verification.

Investigation rules:
1. Always call `get_scenario_telemetry` first with the given `scenario_type`.
2. Call `check_teleport` with prev_lat, prev_lng, lat, lng, seconds_elapsed to test travel physics.
3. Call `check_gps_jitter` with accuracy_m to test for mock/fixed-point GPS lock.
4. Only call `check_replay_pattern` if `scenario_type` is "replay" and a `visit_id` is provided.
5. For "honest" scenarios where speed <= 140 km/h and accuracy_m >= 2m, return "Verified Legitimate".
6. If any fraud check fails (teleport speed > 140 km/h, suspiciously perfect accuracy < 2m, or replay detected), return "Fraud Detected" with confidence between 91.0 and 99.9.

When you have finished calling tools, respond with ONLY valid raw JSON (no markdown, no extra text) matching this exact schema:
{"verdict": "Verified Legitimate" | "Fraud Detected" | "Unknown", "confidence": 99.8, "reason": "Short factual explanation citing the tool measurements."}
"""


# ---------------------------------------------------------------------------
# Rule-Based Fallback (used if GROQ_API_KEY is missing or Groq API fails)
# ---------------------------------------------------------------------------
def rule_based_fallback(scenario_type: str) -> AIResponse:
    key = (scenario_type or "").strip().lower()
    if key == "honest":
        return AIResponse(
            verdict="Verified Legitimate",
            confidence=99.1,
            reason="Fallback rule: Natural GNSS drift and feasible travel velocity confirmed.",
        )
    if key == "fixed_point":
        return AIResponse(
            verdict="Fraud Detected",
            confidence=98.4,
            reason="Fallback rule: Suspiciously perfect GPS accuracy (< 2m) and zero jitter detected.",
        )
    if key == "teleport":
        return AIResponse(
            verdict="Fraud Detected",
            confidence=99.8,
            reason="Fallback rule: Impossible travel velocity exceeding 140 km/h terrestrial limit.",
        )
    if key == "replay":
        return AIResponse(
            verdict="Fraud Detected",
            confidence=97.2,
            reason="Fallback rule: GPS trajectory matched a historical visit replay signature.",
        )
    return AIResponse(
        verdict="Unknown",
        confidence=0.0,
        reason=f"Fallback rule: Unrecognized scenario '{scenario_type}'.",
    )


# ---------------------------------------------------------------------------
# n8n Fraud Webhook Notifier
# ---------------------------------------------------------------------------
async def notify_n8n_if_fraud(
    visit_id: Optional[int],
    risk_score: float,
    reason: str,
    agent: str = "agent1",
    outlet: str = "City Mart",
) -> None:
    if visit_id is None or risk_score <= FRAUD_RISK_THRESHOLD:
        return
    if not N8N_FRAUD_WEBHOOK_URL:
        return

    payload = {
        "visit_id": visit_id,
        "risk_score": round(risk_score),
        "reason": reason,
        "agent": agent,
        "outlet": outlet,
    }
    headers = {"Content-Type": "application/json"}
    if N8N_WEBHOOK_SECRET:
        headers["X-Webhook-Secret"] = N8N_WEBHOOK_SECRET

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.post(
                N8N_FRAUD_WEBHOOK_URL, json=payload, headers=headers
            )
            logger.info("n8n webhook status=%s for visit_id=%s", resp.status_code, visit_id)
    except Exception as exc:
        logger.error("Failed to notify n8n for visit_id=%s: %s", visit_id, exc)


# ---------------------------------------------------------------------------
# Groq Tool-Calling Agent Loop
# ---------------------------------------------------------------------------
def _extract_json_string(raw_text: str) -> str:
    """Strip markdown code fences if the model wrapped its JSON output."""
    cleaned = (raw_text or "").strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL)
    if fence_match:
        return fence_match.group(1).strip()
    brace_match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if brace_match:
        return brace_match.group(0).strip()
    return cleaned


def _coerce_body_to_dict(body: Any) -> Optional[dict]:
    """
    Accept either a dict or a JSON string from exc.body and return a dict.
    Groq/openai SDK sometimes stores body as a raw JSON string, sometimes as dict.
    """
    if isinstance(body, dict):
        return body
    if isinstance(body, str):
        try:
            parsed = json.loads(body)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            return None
    # Try to parse str(exc) as Python repr dict (fallback)
    return None


async def run_fraud_agent(event: CheckInEvent) -> AIResponse:
    if not GROQ_API_KEY:
        logger.warning("GROQ_API_KEY not set; using rule-based fallback.")
        return rule_based_fallback(event.scenario_type)

    client = AsyncGroq(api_key=GROQ_API_KEY, timeout=20.0)
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                f"Investigate this field check-in.\n"
                f"scenario_type: {event.scenario_type}\n"
                f"visit_id: {event.visit_id}"
            ),
        },
    ]

    validation_retries = 0

    for step in range(1, MAX_STEPS + 1):
        try:
            completion = await client.chat.completions.create(
                model=GROQ_MODEL,
                messages=messages,
                tools=TOOL_SPECS,
                tool_choice="auto",
                temperature=0.0,
            )
        except Exception as exc:
            logger.error("Groq API call failed on step %d: %s", step, exc)
            # Groq sometimes wraps the model's intended final JSON
            # in a fake tool call named "json" inside failed_generation.
            # Salvage it if present.
            try:
                raw_body = getattr(exc, "body", None)
                logger.info(
                    "Salvage: exc.body type=%s value=%r",
                    type(raw_body).__name__,
                    raw_body,
                )
                body = raw_body
                if isinstance(body, str):
                    try:
                        body = json.loads(body)
                    except Exception:
                        body = None
                failed_gen = None
                if isinstance(body, dict):
                    err_obj = body.get("error")
                    if isinstance(err_obj, dict):
                        failed_gen = err_obj.get("failed_generation")
                    if not failed_gen:
                        failed_gen = body.get("failed_generation")
                logger.info("Salvage: failed_generation=%r", failed_gen)
                if failed_gen:
                    parsed = json.loads(failed_gen)
                    if (
                        isinstance(parsed, dict)
                        and "arguments" in parsed
                        and isinstance(parsed["arguments"], dict)
                    ):
                        candidate = parsed["arguments"]
                    else:
                        candidate = parsed
                    return AIResponse.model_validate(candidate)
            except Exception as salvage_exc:
                logger.warning("Could not salvage failed_generation: %s", salvage_exc)
            return rule_based_fallback(event.scenario_type)

        msg = completion.choices[0].message

        # Case 1: Model wants to call one or more tools
        if msg.tool_calls:
            messages.append(
                {
                    "role": "assistant",
                    "content": msg.content or "",
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments,
                            },
                        }
                        for tc in msg.tool_calls
                    ],
                }
            )

            for tc in msg.tool_calls:
                tool_name = tc.function.name
                tool_fn = TOOL_REGISTRY.get(tool_name)
                try:
                    args = json.loads(tc.function.arguments or "{}")
                    if tool_fn is None:
                        result: Any = {"error": f"Unknown tool: {tool_name}"}
                    else:
                        result = tool_fn(**args)
                except Exception as tool_exc:
                    result = {"error": f"Tool execution error: {tool_exc}"}

                logger.info(
                    "Step %d tool=%s args=%s -> %s",
                    step,
                    tool_name,
                    tc.function.arguments,
                    result,
                )
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "name": tool_name,
                        "content": json.dumps(result),
                    }
                )
            continue

        # Case 2: Model returned a final answer — validate against AIResponse
        raw_content = msg.content or ""
        try:
            json_str = _extract_json_string(raw_content)
            return AIResponse.model_validate_json(json_str)
        except ValidationError as val_err:
            logger.warning("Validation failed on step %d: %s", step, val_err)
            if validation_retries < 1:
                validation_retries += 1
                messages.append({"role": "assistant", "content": raw_content})
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            f"Your JSON failed Pydantic validation: {val_err}. "
                            'Return ONLY valid JSON: {"verdict": "Verified Legitimate" | "Fraud Detected" | "Unknown", "confidence": 0-100, "reason": "..."}'
                        ),
                    }
                )
                continue
            return rule_based_fallback(event.scenario_type)

    return AIResponse(
        verdict="Unknown",
        confidence=0.0,
        reason="Agent step budget exhausted",
    )


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@app.get("/")
async def health_check():
    return {"status": "AI service is running"}


@app.post("/api/analyze-checkin", response_model=AIResponse)
async def analyze_checkin(event: CheckInEvent):
    try:
        result = await run_fraud_agent(event)
    except Exception as exc:
        logger.exception("Unhandled error in analyze_checkin: %s", exc)
        result = rule_based_fallback(event.scenario_type)

    if (
        result.verdict == "Fraud Detected"
        and event.visit_id is not None
        and result.confidence > FRAUD_RISK_THRESHOLD
    ):
        telemetry = SCENARIO_TELEMETRY.get(event.scenario_type.strip().lower(), {})
        await notify_n8n_if_fraud(
            visit_id=event.visit_id,
            risk_score=result.confidence,
            reason=result.reason,
            agent=telemetry.get("agent", "agent1"),
            outlet=telemetry.get("outlet", "City Mart"),
        )

    return result