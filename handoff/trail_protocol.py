"""
AfyaTech TRAIL Handoff Protocol & Kill-Switch
=============================================
T - Trigger       : conditions for Agent A → Agent B handoff
R - Rules         : payload validation rules
A - Authority     : credential scope enforcement  
I - Interruption  : human-in-the-loop checkpoints
L - Logging       : immutable audit trail

RANK Kill-Switch:
R - Role           : each agent's scope
A - Authority      : hard ceilings per action
N - Notification   : alert thresholds
K - Kill-switch    : three-flag halt protocol
"""

import json
import hashlib
import time
import uuid
from datetime import datetime
from collections import deque

# ─── IN-MEMORY AUDIT TRAIL (append-only) ────────────────────────────────────
_audit_log = []

# ─── KILL-SWITCH STATE ───────────────────────────────────────────────────────
_safety_flags = deque(maxlen=10)   # rolling window
_system_halted = False
_halt_reason = ""
FLAG_THRESHOLD = 3
FLAG_WINDOW_SECONDS = 3600         # 1 hour

# ─── AUTHORITY LIMITS (RANK-A) ───────────────────────────────────────────────
AUTHORITY_LIMITS = {
    "chv_visit":            {"requires_approval": False,  "max_per_session": 1},
    "facility_appointment": {"requires_approval": True,   "confirmation": "sms"},
    "level4_referral":      {"requires_approval": True,   "confirmation": "clinician_token"},
    "tertiary_referral":    {"requires_approval": True,   "confirmation": "clinician_token", "autonomous": False},
}

CONFIDENCE_THRESHOLD = 0.80
PAYLOAD_TTL_SECONDS  = 7200   # 2 hours


# ─── AUDIT LOGGING ──────────────────────────────────────────────────────────
def log_event(event_type: str, data: dict) -> dict:
    """Append an immutable event to the audit trail."""
    entry = {
        "log_id":     str(uuid.uuid4()),
        "timestamp":  datetime.utcnow().isoformat() + "Z",
        "event_type": event_type,
        "data":       data,
    }
    _audit_log.append(entry)
    return entry


def get_audit_log() -> list:
    return list(_audit_log)


# ─── PAYLOAD SIGNING ────────────────────────────────────────────────────────
def sign_payload(payload: dict, secret: str = "afyatech-secret-2025") -> str:
    """Generate a simple HMAC-like signature for the triage payload."""
    content = json.dumps({k: payload[k] for k in sorted(payload) if k != "signature"}, sort_keys=True)
    return hashlib.sha256(f"{content}{secret}".encode()).hexdigest()[:16]


def verify_payload(payload: dict) -> tuple[bool, str]:
    """Verify payload integrity, TTL, and confidence threshold."""
    # Signature check
    expected = sign_payload(payload)
    if payload.get("signature") != expected:
        return False, "Invalid payload signature — possible tampering detected."

    # TTL check
    age = time.time() - payload.get("issued_at", 0)
    if age > PAYLOAD_TTL_SECONDS:
        return False, f"Payload expired ({int(age/60)} minutes old, max {PAYLOAD_TTL_SECONDS//60} min)."

    # Confidence check (TRAIL-T)
    if payload.get("confidence", 0) < CONFIDENCE_THRESHOLD:
        return False, f"Confidence {payload['confidence']:.0%} below threshold {CONFIDENCE_THRESHOLD:.0%}. Human review required."

    return True, "OK"


# ─── KILL-SWITCH (RANK-K) ───────────────────────────────────────────────────
def raise_safety_flag(reason: str, session_id: str) -> dict:
    """Record a safety flag. Halt system if threshold reached within window."""
    global _system_halted, _halt_reason

    now = time.time()
    _safety_flags.append({"time": now, "reason": reason, "session": session_id})

    # Count flags within window
    recent = [f for f in _safety_flags if now - f["time"] <= FLAG_WINDOW_SECONDS]
    count = len(recent)

    log_event("SAFETY_FLAG", {"reason": reason, "session_id": session_id, "flag_count": count})

    if count >= FLAG_THRESHOLD and not _system_halted:
        _system_halted = True
        _halt_reason = f"AUTO-HALT: {count} safety flags in {FLAG_WINDOW_SECONDS//60} min. Last: {reason}"
        log_event("SYSTEM_HALT", {"reason": _halt_reason, "flags": list(recent)})

    return {
        "flag_count":      count,
        "system_halted":   _system_halted,
        "halt_reason":     _halt_reason if _system_halted else None,
        "reauth_required": _system_halted,
    }


def is_system_halted() -> tuple[bool, str]:
    return _system_halted, _halt_reason


def reset_system(reauth_token: str) -> dict:
    """Three-key reauthorisation (simulated). In production: MD + CTO + DPO tokens."""
    global _system_halted, _halt_reason, _safety_flags
    VALID_REAUTH = "MEDICAL-CTO-DPO-2025"   # placeholder for three-key protocol
    if reauth_token != VALID_REAUTH:
        return {"success": False, "message": "Invalid reauthorisation token. Requires Medical Director + CTO + DPO co-signature."}
    _system_halted = False
    _halt_reason = ""
    _safety_flags.clear()
    log_event("SYSTEM_REAUTHORISED", {"token_prefix": reauth_token[:6]})
    return {"success": True, "message": "System reauthorised. All agents resumed."}


# ─── TRAIL HANDOFF ──────────────────────────────────────────────────────────
def build_triage_payload(session_id: str, patient_lang: str, triage_level: str,
                          recommendation: str, confidence: float,
                          clinician_review: bool, symptoms_summary: str) -> dict:
    """Agent A constructs and signs the handoff payload."""
    payload = {
        "payload_id":         str(uuid.uuid4()),
        "session_id":         session_id,
        "issued_at":          time.time(),
        "patient_lang":       patient_lang,
        "triage_level":       triage_level,           # EMERGENCY / SEE_DOCTOR_TODAY / HOME_CARE / INFO
        "recommendation":     recommendation,
        "confidence":         confidence,
        "clinician_review":   clinician_review,
        "symptoms_summary":   symptoms_summary,
        "agent_origin":       "ClinicalAdvisoryAgent_v1",
    }
    payload["signature"] = sign_payload(payload)
    log_event("PAYLOAD_CREATED", {"payload_id": payload["payload_id"], "triage_level": triage_level, "confidence": confidence})
    return payload


def execute_handoff(payload: dict, session_id: str) -> dict:
    """
    TRAIL handoff gate:
    - Verifies payload
    - Checks kill-switch
    - Returns authorised action for Agent B
    """
    # Kill-switch check first
    halted, halt_reason = is_system_halted()
    if halted:
        log_event("HANDOFF_BLOCKED_HALT", {"session_id": session_id, "reason": halt_reason})
        return {"success": False, "blocked": True, "reason": halt_reason}

    # Payload verification (TRAIL-R)
    valid, message = verify_payload(payload)
    if not valid:
        flag = raise_safety_flag(f"Invalid payload: {message}", session_id)
        log_event("HANDOFF_REJECTED", {"session_id": session_id, "reason": message})
        return {"success": False, "blocked": False, "reason": message, "flag_status": flag}

    # Authority routing (TRAIL-A + RANK-A)
    triage = payload["triage_level"]
    if triage == "EMERGENCY":
        # Emergency bypasses Agent B — direct human alert
        action = "DIRECT_HUMAN_ALERT"
        requires_approval = False
    elif triage == "SEE_DOCTOR_TODAY":
        action = "BOOK_FACILITY_APPOINTMENT"
        requires_approval = AUTHORITY_LIMITS["facility_appointment"]["requires_approval"]
    elif triage == "HOME_CARE":
        action = "BOOK_CHV_VISIT"
        requires_approval = AUTHORITY_LIMITS["chv_visit"]["requires_approval"]
    else:
        action = "SEND_HEALTH_INFORMATION"
        requires_approval = False

    result = {
        "success":          True,
        "payload_id":       payload["payload_id"],
        "authorised_action": action,
        "requires_approval": requires_approval,
        "triage_level":     triage,
        "recommendation":   payload["recommendation"],
        "clinician_review": payload["clinician_review"],
    }

    log_event("HANDOFF_AUTHORISED", {
        "session_id":        session_id,
        "payload_id":        payload["payload_id"],
        "authorised_action": action,
        "triage_level":      triage,
    })

    return result
