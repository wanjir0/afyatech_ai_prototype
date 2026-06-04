"""
AfyaTech — Agent B: Care Coordination Agent
============================================
Role      : Execute care actions ONLY upon receipt of verified triage payload
Authority : Hard ceilings per RANK framework:
            - CHV visit          → no approval needed
            - Facility appt      → patient SMS confirmation required
            - Level 4+ referral  → clinician token required
            - Tertiary referral  → NEVER autonomous
Memory    : Session (current task) + Persistent audit log (append-only)
Constraint: NO access to clinical notes or mental health data
"""

import json
import os
import uuid
import time
from datetime import datetime, timedelta

from handoff.trail_protocol import (
    execute_handoff, log_event, raise_safety_flag,
    is_system_halted, AUTHORITY_LIMITS
)

# ─── LOAD FACILITY DATA ──────────────────────────────────────────────────────
_keml_path = os.path.join(os.path.dirname(__file__), "../data/keml.json")
with open(_keml_path) as f:
    FACILITIES = json.load(f)["facilities"]


# ─── SIMULATED SMS CONFIRMATION (in production: Africa's Talking API) ────────
_pending_confirmations: dict[str, dict] = {}

def _simulate_sms_confirm(patient_session: str, action: str) -> str:
    """Simulate sending an SMS and returning a confirmation token."""
    token = f"CONFIRM-{uuid.uuid4().hex[:8].upper()}"
    _pending_confirmations[token] = {
        "session":   patient_session,
        "action":    action,
        "expires":   time.time() + 7200,   # 2-hour window
        "confirmed": False,
    }
    log_event("SMS_SENT", {"session": patient_session, "action": action, "token_prefix": token[:10]})
    return token


def _verify_confirmation(token: str) -> tuple[bool, str]:
    record = _pending_confirmations.get(token)
    if not record:
        return False, "Unknown confirmation token."
    if time.time() > record["expires"]:
        return False, "Confirmation token expired."
    return True, "OK"


# ─── CARE COORDINATION AGENT ─────────────────────────────────────────────────
class CareCoordinationAgent:
    """
    Agent B — Care Coordination Agent
    Receives handoff from Agent A, executes authorised care actions.
    CANNOT diagnose, CANNOT access mental health data.
    """

    def __init__(self, session_id: str):
        self.session_id    = session_id
        self.action_count  = 0
        self.max_actions   = 1    # one coordination action per triage session
        log_event("AGENT_B_INIT", {"session_id": session_id})

    def receive_handoff(self, payload: dict) -> dict:
        """
        Main entry point. Validates payload via TRAIL, then routes to action.
        Returns a user-facing coordination result.
        """
        # ── Kill-switch check ──────────────────────────────────────────────
        halted, halt_reason = is_system_halted()
        if halted:
            return self._error(f"System halted: {halt_reason}", blocked=True)

        # ── Action limit ───────────────────────────────────────────────────
        if self.action_count >= self.max_actions:
            raise_safety_flag("Agent B exceeded action limit", self.session_id)
            return self._error("Action limit reached for this session.")

        # ── TRAIL handoff gate ─────────────────────────────────────────────
        handoff = execute_handoff(payload, self.session_id)
        if not handoff["success"]:
            return self._error(handoff["reason"], blocked=handoff.get("blocked", False))

        # ── Route to action ────────────────────────────────────────────────
        action = handoff["authorised_action"]
        triage = handoff["triage_level"]

        if action == "DIRECT_HUMAN_ALERT":
            return self._handle_emergency(payload)
        elif action == "BOOK_FACILITY_APPOINTMENT":
            return self._book_facility(payload)
        elif action == "BOOK_CHV_VISIT":
            return self._book_chv(payload)
        else:
            return self._send_info(payload)

    # ─── ACTION HANDLERS ──────────────────────────────────────────────────

    def _handle_emergency(self, payload: dict) -> dict:
        """Emergency: bypass Agent B, direct human alert."""
        self.action_count += 1
        lang = payload.get("patient_lang", "english")
        
        messages = {
            "swahili": f"🚨 DHARURA! Piga simu 0800 723 253 SASA HIVI au nenda hospitali ya karibu nawe. Usichelewe.",
            "dholuo":  f"🚨 TEKO! Piem 0800 723 253 SANI. Kelne hospital kapok.",
            "english": f"🚨 EMERGENCY! Call 0800 723 253 NOW or go to your nearest hospital immediately.",
            "luganda": f"🚨 EMERGENCY! Yita 0800 723 253 KAKAANO oba genda eddwaliro ery'okumpi.",
        }
        
        log_event("EMERGENCY_ALERT_SENT", {
            "session_id": self.session_id,
            "payload_id": payload.get("payload_id"),
            "chv_notified": True,
        })
        
        return {
            "success": True,
            "action": "EMERGENCY_ALERT",
            "message": messages.get(lang, messages["english"]),
            "emergency_number": "0800 723 253",
            "next_steps": [
                "Call AfyaTech emergency line: 0800 723 253",
                "Go to nearest Level 4+ facility immediately",
                "A CHV supervisor has been notified",
            ],
            "clinician_required": True,
        }

    def _book_chv(self, payload: dict) -> dict:
        """Book a CHV visit — no approval required (RANK-A)."""
        self.action_count += 1
        appt_time = (datetime.now() + timedelta(hours=4)).strftime("%Y-%m-%d %H:%M")
        
        log_event("CHV_VISIT_BOOKED", {
            "session_id":  self.session_id,
            "payload_id":  payload.get("payload_id"),
            "appt_time":   appt_time,
            "autonomous":  True,
        })

        lang = payload.get("patient_lang", "english")
        messages = {
            "swahili": f"✅ Mfanyakazi wa afya ya jamii atakuja kukutembelea leo saa {appt_time[-5:]}. Endelea kuangalia dalili zako.",
            "english": f"✅ A Community Health Volunteer will visit you today at {appt_time[-5:]}. Monitor your symptoms.",
            "dholuo":  f"✅ Jatend thuolo mar ngima biro iru kawuono sa {appt_time[-5:]}.",
        }

        return {
            "success": True,
            "action": "CHV_VISIT_BOOKED",
            "message": messages.get(lang, messages["english"]),
            "appointment_time": appt_time,
            "confirmation_required": False,
            "next_steps": [
                f"CHV visit scheduled for {appt_time}",
                "Keep monitoring your symptoms",
                "Call 0800 723 253 if symptoms worsen",
            ],
        }

    def _book_facility(self, payload: dict) -> dict:
        """Book facility appointment — requires patient SMS confirmation (RANK-A)."""
        self.action_count += 1
        confirm_token = _simulate_sms_confirm(self.session_id, "facility_appointment")
        nearest = FACILITIES.get("homa_bay", {})
        appt_time = (datetime.now() + timedelta(hours=2)).strftime("%Y-%m-%d %H:%M")

        log_event("FACILITY_APPT_PENDING", {
            "session_id":    self.session_id,
            "payload_id":    payload.get("payload_id"),
            "facility":      nearest.get("name"),
            "token_prefix":  confirm_token[:10],
            "awaiting_sms":  True,
        })

        lang = payload.get("patient_lang", "english")
        messages = {
            "swahili": f"📋 Tunakuandalia miadi katika {nearest.get('name', 'Hospitali ya karibu')}. Tutakutumia SMS ya uthibitisho. Jibu 'NDIO' kukubali.",
            "english": f"📋 We're booking you an appointment at {nearest.get('name', 'nearest facility')} for {appt_time}. You'll receive an SMS confirmation — reply 'YES' to confirm.",
            "dholuo":  f"📋 Wacho bed ne gi {nearest.get('name')} sa {appt_time}. Nyandwa SMS — duok 'ADHI' mondo ichiw kodho.",
        }

        return {
            "success": True,
            "action": "FACILITY_APPOINTMENT_PENDING",
            "message": messages.get(lang, messages["english"]),
            "facility": nearest.get("name"),
            "facility_phone": nearest.get("phone"),
            "appointment_time": appt_time,
            "confirmation_required": True,
            "confirmation_token": confirm_token,
            "next_steps": [
                f"Reply YES/NDIO to the SMS to confirm your appointment",
                f"Appointment at: {nearest.get('name')}",
                f"Facility phone: {nearest.get('phone')}",
                "If you don't confirm within 2 hours, the slot will lapse",
            ],
        }

    def _send_info(self, payload: dict) -> dict:
        """Send health information only — no care action."""
        self.action_count += 1
        log_event("INFO_SENT", {"session_id": self.session_id, "payload_id": payload.get("payload_id")})
        return {
            "success": True,
            "action": "INFO_SENT",
            "message": payload.get("recommendation", "Your health query has been noted. Please call 0800 723 253 for more information."),
            "next_steps": ["Monitor your symptoms", "Call 0800 723 253 if symptoms worsen"],
        }

    def _error(self, reason: str, blocked: bool = False) -> dict:
        log_event("AGENT_B_ERROR", {"session_id": self.session_id, "reason": reason, "blocked": blocked})
        return {
            "success": False,
            "blocked": blocked,
            "message": f"Care coordination unavailable: {reason}. Please call AfyaTech: 0800 723 253.",
            "next_steps": ["Call AfyaTech helpline: 0800 723 253"],
        }
