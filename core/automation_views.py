from __future__ import annotations

import hmac
import json
from datetime import date, timedelta
from functools import wraps

from django.conf import settings
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from .models import Visit

STATUS_PLANNED = "planned"
STATUS_COMPLETED = "completed"
STATUS_REJECTED = "rejected"

PLANNED_FOR = "planned_date"
CHECKED_IN_AT = "checked_in_at"

REVIEW_NONE = "none"
REVIEW_PENDING = "pending_review"
REVIEW_APPROVED = "approved"
REVIEW_REJECTED = "rejected"
DECISIONS = {"approve": REVIEW_APPROVED, "reject": REVIEW_REJECTED}


def agent_name(visit) -> str:
    return visit.agent.get_full_name() or visit.agent.get_username()


def shop_name(visit) -> str:
    return visit.outlet.name


def for_manager(qs, manager_id):
    return qs


def fraud_threshold() -> int:
    return int(getattr(settings, "FRAUD_RISK_THRESHOLD", 90))


def service_key_required(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        expected = getattr(settings, "AUTOMATION_SERVICE_KEY", "") or ""
        if not expected:
            return JsonResponse({"error": "automation_key_not_configured"}, status=503)
        provided = request.headers.get("X-Service-Key", "")
        if not hmac.compare_digest(provided.encode(), expected.encode()):
            return JsonResponse({"error": "unauthorized"}, status=401)
        return view(request, *args, **kwargs)

    return wrapper


def _json_body(request) -> dict:
    try:
        data = json.loads(request.body or b"{}")
    except ValueError as exc:
        raise ValueError("body must be valid JSON") from exc
    if not isinstance(data, dict):
        raise ValueError("body must be a JSON object")
    return data


def _local_iso(dt):
    return timezone.localtime(dt).isoformat(timespec="minutes") if dt else None


def _visit_json(v) -> dict:
    return {
        "id": v.pk,
        "agent": agent_name(v),
        "shop": shop_name(v),
        "status": v.status,
        "review_status": v.review_status,
        "fraud_risk": v.fraud_risk,
        "fraud_reason": v.fraud_reason,
        "reviewed_by": v.reviewed_by,
        "reviewed_at": _local_iso(v.reviewed_at),
    }


def _is_flagged(v) -> bool:
    return v.review_status != REVIEW_NONE or (v.fraud_risk or 0) > fraud_threshold()


def _day_stats(day: date, manager_id) -> dict:
    visits = list(
        for_manager(Visit.objects.filter(**{PLANNED_FOR: day}), manager_id).select_related("agent", "outlet")
    )
    by_agent: dict[str, dict] = {}
    totals = {"planned": 0, "completed": 0, "rejected": 0, "awaiting_review": 0, "missed": 0, "flagged": 0}
    for v in visits:
        row = by_agent.setdefault(agent_name(v), {"agent": agent_name(v), "planned": 0, "completed": 0, "flagged": 0})
        row["planned"] += 1
        totals["planned"] += 1
        if v.review_status == REVIEW_PENDING:
            totals["awaiting_review"] += 1
        elif v.status == STATUS_COMPLETED:
            totals["completed"] += 1
            row["completed"] += 1
        elif v.status == STATUS_REJECTED:
            totals["rejected"] += 1
        elif v.status == STATUS_PLANNED:
            totals["missed"] += 1
        if _is_flagged(v):
            totals["flagged"] += 1
            row["flagged"] += 1
    rate = round(100 * totals["completed"] / totals["planned"], 1) if totals["planned"] else None
    return {
        "date": day.isoformat(),
        **totals,
        "completion_rate": rate,
        "by_agent": sorted(by_agent.values(), key=lambda r: r["agent"].lower()),
        "visits": visits,
    }


@require_GET
@service_key_required
def daily_report(request):
    raw = request.GET.get("date")
    try:
        today = date.fromisoformat(raw) if raw else timezone.localdate()
    except ValueError:
        return JsonResponse({"error": "date must be YYYY-MM-DD"}, status=400)
    manager_id = request.GET.get("manager_id") or None

    plan = _day_stats(today, manager_id)
    results = _day_stats(today - timedelta(days=1), manager_id)

    flagged = [v for v in results.pop("visits") if _is_flagged(v)]
    flagged.sort(key=lambda v: v.fraud_risk or 0, reverse=True)
    fraud_items = [
        {
            "visit_id": v.pk,
            "agent": agent_name(v),
            "shop": shop_name(v),
            "risk_score": v.fraud_risk,
            "reason": v.fraud_reason,
            "review_status": v.review_status,
            "checked_in_at": _local_iso(getattr(v, CHECKED_IN_AT, None)),
            "reviewed_by": v.reviewed_by,
        }
        for v in flagged
    ]
    plan.pop("visits")
    pending_total = for_manager(Visit.objects.filter(review_status=REVIEW_PENDING), manager_id).count()

    return JsonResponse(
        {
            "generated_at": timezone.now().isoformat(timespec="seconds"),
            "timezone": settings.TIME_ZONE,
            "plan": plan,
            "results": results,
            "fraud": {"count": len(fraud_items), "items": fraud_items},
            "pending_reviews_total": pending_total,
        }
    )


@csrf_exempt
@require_POST
@service_key_required
def flag_visit(request, pk):
    try:
        body = _json_body(request)
        risk = int(round(float(body["risk_score"])))
    except (ValueError, KeyError, TypeError) as exc:
        return JsonResponse({"error": "invalid_body", "detail": str(exc)}, status=400)
    if not 0 <= risk <= 100:
        return JsonResponse({"error": "risk_score must be 0-100"}, status=400)
    reason = str(body.get("reason", ""))[:1000]

    with transaction.atomic():
        visit = Visit.objects.select_for_update().filter(pk=pk).first()
        if visit is None:
            return JsonResponse({"error": "visit_not_found"}, status=404)
        newly_flagged = visit.review_status == REVIEW_NONE
        if newly_flagged:
            visit.review_status = REVIEW_PENDING
            visit.fraud_risk = risk
            visit.fraud_reason = reason
            visit.save(update_fields=["review_status", "fraud_risk", "fraud_reason"])
    return JsonResponse({"newly_flagged": newly_flagged, "visit": _visit_json(visit)})


@csrf_exempt
@require_POST
@service_key_required
def decide_visit(request, pk):
    try:
        body = _json_body(request)
        decision = body["decision"]
        target = DECISIONS[decision]
    except (ValueError, KeyError, TypeError):
        return JsonResponse({"error": "invalid_body", "detail": "decision must be 'approve' or 'reject'"}, status=400)
    reviewer = str(body.get("reviewer", "unknown"))[:100]

    with transaction.atomic():
        visit = Visit.objects.select_for_update().filter(pk=pk).first()
        if visit is None:
            return JsonResponse({"error": "visit_not_found"}, status=404)

        if visit.review_status == REVIEW_NONE:
            return JsonResponse({"error": "not_pending_review", "visit": _visit_json(visit)}, status=409)

        if visit.review_status in (REVIEW_APPROVED, REVIEW_REJECTED):
            same = visit.review_status == target
            payload = {"ok": same, "already_decided": True, "visit": _visit_json(visit)}
            if not same:
                payload["error"] = "already_decided_differently"
            return JsonResponse(payload, status=200 if same else 409)

        visit.review_status = target
        visit.status = STATUS_COMPLETED if target == REVIEW_APPROVED else STATUS_REJECTED
        visit.reviewed_by = reviewer
        visit.reviewed_at = timezone.now()
        visit.save(update_fields=["review_status", "status", "reviewed_by", "reviewed_at"])
    return JsonResponse({"ok": True, "already_decided": False, "visit": _visit_json(visit)})