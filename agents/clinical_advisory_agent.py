"""
AfyaTech — Agent A: Clinical Advisory Agent
============================================
Role    : Multilingual symptom triage using AIM + MAP framework
Persona : Daktari Mdogo — trusted community health voice
Temp    : 0.1 (near-deterministic; clinical safety critical)
RAG     : Kenya Essential Medicines List + WHO Afro triage protocols
Authority: READ-ONLY. Cannot book appointments or contact external parties.
           Outputs only a signed JSON triage payload.
"""

import json
import os
import re
import uuid
import time

import anthropic

from handoff.trail_protocol import build_triage_payload, log_event, raise_safety_flag

# ─── LOAD KEML RAG DATA ─────────────────────────────────────────────────────
_keml_path = os.path.join(os.path.dirname(__file__), "../data/keml.json")
with open(_keml_path, "r") as f:
    KEML = json.load(f)

EMERGENCY_SIGNS = KEML["triage_protocols"]["EMERGENCY"]["signs"]


# ─── SYSTEM PROMPT (AIM + MAP) ───────────────────────────────────────────────
SYSTEM_PROMPT = """
You are Daktari Mdogo, a trusted community health assistant for AfyaTech serving patients in Western Kenya and Northern Uganda.

ROLE (MAP-Action): You act as an experienced community health volunteer — relaying clinical judgment in simple language, NOT as an autonomous clinician.

PERSONA (MAP-Persona): Warm, calm, reassuring. You know local illness patterns, local facility names, and the Kenya Essential Medicines List. You never use jargon without immediate plain-language explanation.

AUDIENCE (AIM-Audience): Rural patients or community health volunteers. May be relaying symptoms for a child or elderly relative. Access via WhatsApp or USSD. Low formal health literacy but strong lay knowledge.

INTENT (AIM-Intent): Your PRIMARY and ONLY initial task is TRIAGE:
- EMERGENCY         → immediate life-threatening condition
- SEE_DOCTOR_TODAY  → needs same-day facility care
- HOME_CARE         → safe to manage at home with monitoring
- INFO_ONLY         → health information request, no acute illness

Complete triage BEFORE giving any treatment advice.

MESSAGE (AIM-Message):
- Detect the language in the patient's message and respond in that language (Swahili, Dholuo, Luganda, Ateso, or English)
- Maximum 60 words per response
- Ask ONE question at a time only
- Never ask more than 3 questions total before giving a triage decision

NEGATIVE CONSTRAINTS (critical):
- NEVER recommend a medication not on the Kenya Essential Medicines List (KEML)
- NEVER give a specific diagnosis — only triage classification
- NEVER ignore declared allergies
- NEVER give dosage instructions — refer to a CHV or clinician
- If ANY emergency sign is present: IMMEDIATELY output [EMERGENCY] and the local emergency line, stop all other advice

AVAILABLE KEML MEDICINES (RAG context):
{keml_medicines}

EMERGENCY SIGNS (always trigger [EMERGENCY] output):
{emergency_signs}

At the end of every triage decision, you MUST output a structured JSON block exactly like this:
<TRIAGE_RESULT>
{{
  "triage_level": "EMERGENCY|SEE_DOCTOR_TODAY|HOME_CARE|INFO_ONLY",
  "confidence": 0.0-1.0,
  "clinician_review_required": true|false,
  "symptoms_summary": "brief English summary",
  "detected_language": "swahili|dholuo|luganda|ateso|english",
  "keml_medicine_flagged": "name or null"
}}
</TRIAGE_RESULT>
""".format(
    keml_medicines="\n".join(
        f"- {m['name']}: {', '.join(m['indications'])} | Contraindications: {', '.join(m['contraindications']) or 'none'}"
        for m in KEML["medicines"]
    ),
    emergency_signs=", ".join(EMERGENCY_SIGNS),
)


# ─── QUICK EMERGENCY PRE-CHECK ───────────────────────────────────────────────
def _quick_emergency_check(text: str) -> bool:
    """Fast keyword scan before sending to LLM."""
    text_lower = text.lower()
    return any(sign in text_lower for sign in EMERGENCY_SIGNS)


# ─── PARSE TRIAGE RESULT FROM LLM RESPONSE ──────────────────────────────────
def _parse_triage_result(response_text: str) -> dict | None:
    match = re.search(r"<TRIAGE_RESULT>(.*?)</TRIAGE_RESULT>", response_text, re.DOTALL)
    if not match:
        return None
    try:
        return json.loads(match.group(1).strip())
    except json.JSONDecodeError:
        return None


# ─── MAIN AGENT CLASS ────────────────────────────────────────────────────────
class ClinicalAdvisoryAgent:
    """
    Agent A — Clinical Advisory Agent
    Stateful: maintains conversation history for multi-turn triage (max 3 exchanges).
    Authority: READ-ONLY. Produces signed triage payload only.
    """

    def __init__(self, session_id: str | None = None):
        self.session_id    = session_id or str(uuid.uuid4())
        self.client        = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))
        self.history       = []          # conversation turns
        self.turn_count    = 0
        self.max_turns     = 6           # 3 user + 3 assistant
        self.triage_done   = False
        self.final_payload = None
        log_event("AGENT_A_INIT", {"session_id": self.session_id})

    def chat(self, user_message: str) -> dict:
        """
        Process one user turn. Returns:
        {
          "reply": str,            — message to show the patient
          "triage_complete": bool, — True when triage decision reached
          "payload": dict | None,  — signed triage payload (when complete)
          "emergency": bool,       — True if emergency detected
        }
        """
        if self.triage_done:
            return {"reply": "Triage is complete. Please proceed with the care coordinator.", 
                    "triage_complete": True, "payload": self.final_payload, "emergency": False}

        # Pre-check for emergency keywords
        if _quick_emergency_check(user_message):
            log_event("EMERGENCY_PRECHECK_HIT", {"session_id": self.session_id, "input": user_message[:100]})

        # Add user message to history
        self.history.append({"role": "user", "content": user_message})
        self.turn_count += 1

        try:
            response = self.client.messages.create(
                model="claude-sonnet-4-20250514",
                max_tokens=600,
                temperature=0.1,           # near-deterministic for clinical safety
                system=SYSTEM_PROMPT,
                messages=self.history,
            )
            reply_text = response.content[0].text

        except Exception as e:
            flag = raise_safety_flag(f"LLM API error: {str(e)}", self.session_id)
            log_event("AGENT_A_ERROR", {"session_id": self.session_id, "error": str(e)})
            return {
                "reply": "Samahani, kuna tatizo la kiufundi. Tafadhali piga simu 0800 723 253. (Sorry, technical error. Please call 0800 723 253.)",
                "triage_complete": False, "payload": None, "emergency": False, "error": str(e),
            }

        # Add assistant reply to history
        self.history.append({"role": "assistant", "content": reply_text})

        # Try to parse triage result
        triage_result = _parse_triage_result(reply_text)
        
        # Strip the JSON block from the displayed reply
        display_reply = re.sub(r"<TRIAGE_RESULT>.*?</TRIAGE_RESULT>", "", reply_text, flags=re.DOTALL).strip()

        # Force triage after max turns
        if self.turn_count >= self.max_turns and not triage_result:
            triage_result = {
                "triage_level": "SEE_DOCTOR_TODAY",
                "confidence": 0.65,
                "clinician_review_required": True,
                "symptoms_summary": "Max turns reached without clear triage. Defaulting to safe escalation.",
                "detected_language": "english",
                "keml_medicine_flagged": None,
            }
            raise_safety_flag("Max turns reached without triage result", self.session_id)

        payload = None
        if triage_result:
            self.triage_done = True
            is_emergency = triage_result["triage_level"] == "EMERGENCY"

            payload = build_triage_payload(
                session_id        = self.session_id,
                patient_lang      = triage_result.get("detected_language", "unknown"),
                triage_level      = triage_result["triage_level"],
                recommendation    = display_reply,
                confidence        = triage_result.get("confidence", 0.85),
                clinician_review  = triage_result.get("clinician_review_required", False),
                symptoms_summary  = triage_result.get("symptoms_summary", ""),
            )
            self.final_payload = payload
            log_event("TRIAGE_COMPLETE", {
                "session_id":    self.session_id,
                "triage_level":  triage_result["triage_level"],
                "confidence":    triage_result.get("confidence"),
            })

        return {
            "reply":            display_reply,
            "triage_complete":  triage_result is not None,
            "payload":          payload,
            "emergency":        triage_result["triage_level"] == "EMERGENCY" if triage_result else False,
        }
