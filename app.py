"""
AfyaTech AI Prototype — Flask Application
Vercel-compatible: exports 'app' at module level
"""

import json
import os
import uuid
from flask import Flask, request, jsonify, render_template, send_from_directory
from dotenv import load_dotenv

load_dotenv()

from agents.clinical_advisory_agent import ClinicalAdvisoryAgent
from agents.care_coordination_agent import CareCoordinationAgent
from handoff.trail_protocol import get_audit_log, reset_system, is_system_halted

# ── Flask app ─────────────────────────────────────────────────────────────────
app = Flask(__name__, template_folder="templates", static_folder="static")
app.secret_key = os.environ.get("FLASK_SECRET", "afyatech-dev-secret")

# ── In-memory session store ───────────────────────────────────────────────────
_sessions: dict = {}


def _get_or_create_session(session_id: str) -> dict:
    if session_id not in _sessions:
        _sessions[session_id] = {
            "agent_a":             ClinicalAdvisoryAgent(session_id=session_id),
            "agent_b":             CareCoordinationAgent(session_id=session_id),
            "triage_payload":      None,
            "coordination_result": None,
            "messages":            [],
        }
    return _sessions[session_id]


# ── Routes ────────────────────────────────────────────────────────────────────

@app.route("/", methods=["GET"])
def index():
    return render_template("index.html")


@app.route("/api/session/new", methods=["POST"])
def new_session():
    session_id = str(uuid.uuid4())
    _get_or_create_session(session_id)
    return jsonify({"session_id": session_id, "status": "ready"})


@app.route("/api/chat", methods=["POST"])
def chat():
    data       = request.get_json(force=True)
    session_id = data.get("session_id")
    message    = data.get("message", "").strip()

    if not session_id or not message:
        return jsonify({"error": "session_id and message required"}), 400

    halted, halt_reason = is_system_halted()
    if halted:
        return jsonify({
            "reply":          f"System temporarily unavailable. Call 0800 723 253. ({halt_reason})",
            "triage_complete": False,
            "system_halted":  True,
        })

    sess    = _get_or_create_session(session_id)
    agent_a = sess["agent_a"]
    result  = agent_a.chat(message)

    sess["messages"].append({"role": "user",      "content": message})
    sess["messages"].append({"role": "assistant",  "content": result["reply"]})

    response = {
        "reply":           result["reply"],
        "triage_complete": result["triage_complete"],
        "emergency":       result.get("emergency", False),
        "session_id":      session_id,
        "agent":           "Daktari Mdogo (Clinical Advisory Agent)",
    }

    if result["triage_complete"] and result.get("payload"):
        sess["triage_payload"] = result["payload"]
        agent_b      = sess["agent_b"]
        coord_result = agent_b.receive_handoff(result["payload"])
        sess["coordination_result"]  = coord_result
        response["coordination"]     = coord_result
        response["handoff_complete"] = True
        response["triage_level"]     = result["payload"].get("triage_level")
        response["confidence"]       = result["payload"].get("confidence")

    return jsonify(response)


@app.route("/api/session/<session_id>/status", methods=["GET"])
def session_status(session_id):
    sess = _sessions.get(session_id)
    if not sess:
        return jsonify({"error": "Session not found"}), 404
    payload = sess.get("triage_payload")
    return jsonify({
        "session_id":        session_id,
        "triage_complete":   sess["agent_a"].triage_done,
        "triage_level":      payload.get("triage_level") if payload else None,
        "confidence":        payload.get("confidence")   if payload else None,
        "coordination_done": sess["coordination_result"] is not None,
        "coordination":      sess["coordination_result"],
        "turn_count":        sess["agent_a"].turn_count,
    })


@app.route("/api/audit", methods=["GET"])
def audit_log():
    log = get_audit_log()
    return jsonify({"audit_log": log, "count": len(log)})


@app.route("/api/system/status", methods=["GET"])
def system_status():
    halted, reason = is_system_halted()
    return jsonify({"system_halted": halted, "halt_reason": reason})


@app.route("/api/system/reset", methods=["POST"])
def system_reset():
    data   = request.get_json(force=True)
    token  = data.get("reauth_token", "")
    result = reset_system(token)
    return jsonify(result)


@app.route("/health", methods=["GET"])
def health():
    halted, _ = is_system_halted()
    return jsonify({
        "status":  "halted" if halted else "ok",
        "service": "AfyaTech AI Prototype",
        "version": "2.0.0",
    })


# ── Vercel needs the app object at module level ───────────────────────────────
# Do NOT put app.run() inside an if __name__ == "__main__" block alone —
# keep it guarded so Vercel imports this module without starting a server.

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
