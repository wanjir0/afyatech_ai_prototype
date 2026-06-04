# 🏥 AfyaTech — Daktari Mdogo AI Prototype

> Multilingual AI health triage system for rural East Africa.  
> Built on the AfyaTech Strategic AI Blueprint — Chief AI Officer Capstone Project.

[![Deploy with Vercel](https://vercel.com/button)](https://vercel.com/new/clone?repository-url=https://github.com/YOUR_USERNAME/afyatech-ai-prototype)

---

## What This Does

A two-agent AI system that triages patient symptoms and coordinates care:

| Agent | Role | Authority |
|-------|------|-----------|
| **Agent A — Daktari Mdogo** | Multilingual clinical triage (AIM + MAP framework) | READ-ONLY. Produces signed triage payload only. |
| **Agent B — Care Coordinator** | Books CHV visits, facility appointments, emergency alerts | Hard authority ceilings per RANK framework |

**Languages supported:** Swahili · Dholuo · Luganda · Ateso · English

**RAG Knowledge Base:** Kenya Essential Medicines List (KEML) 2023 + WHO Afro Triage Protocols

**Frameworks implemented:** AIM · MAP · 4D · TRACK · RANK · TRAIL

---

## Frameworks in the Code

| Framework | Where |
|-----------|-------|
| **AIM** (Audience, Intent, Message) | `agents/clinical_advisory_agent.py` — SYSTEM_PROMPT |
| **MAP** (Mode, Action, Persona) | `agents/clinical_advisory_agent.py` — SYSTEM_PROMPT |
| **4D** (Delegation, Description, Discernment, Diligence) | `agents/clinical_advisory_agent.py` — authority constraints |
| **TRACK** (Temperature 0.1, RAG, negative prompt) | `agents/clinical_advisory_agent.py` |
| **RANK** (Role, Authority, Notification, Kill-switch) | `handoff/trail_protocol.py` |
| **TRAIL** (Trigger, Rules, Authority, Interruption, Logging) | `handoff/trail_protocol.py` — `execute_handoff()` |

---

## Project Structure

```
afyatech-ai-prototype/
├── app.py                          ← Flask app + API routes
├── requirements.txt
├── vercel.json                     ← Vercel deployment config
├── .env.example                    ← Copy to .env and add your API key
├── .gitignore
│
├── agents/
│   ├── clinical_advisory_agent.py  ← Agent A: Daktari Mdogo (triage)
│   └── care_coordination_agent.py  ← Agent B: Care Coordinator
│
├── handoff/
│   └── trail_protocol.py           ← TRAIL handoff + RANK kill-switch
│
├── data/
│   └── keml.json                   ← Kenya Essential Medicines List (RAG)
│
└── templates/
    └── index.html                  ← Chat UI
```

---

## Local Setup (5 minutes)

### 1. Clone the repo
```bash
git clone https://github.com/YOUR_USERNAME/afyatech-ai-prototype.git
cd afyatech-ai-prototype
```

### 2. Create a virtual environment
```bash
python -m venv venv
source venv/bin/activate        # Mac/Linux
venv\Scripts\activate           # Windows
```

### 3. Install dependencies
```bash
pip install -r requirements.txt
```

### 4. Set up your API key
```bash
cp .env.example .env
# Edit .env and add your ANTHROPIC_API_KEY
# Get it from: https://console.anthropic.com
```

### 5. Run locally
```bash
python app.py
# Open http://localhost:5000
```

---

## Deploy to Vercel (Free)

### Step 1 — Push to GitHub
```bash
git init
git add .
git commit -m "Initial AfyaTech prototype"
git remote add origin https://github.com/YOUR_USERNAME/afyatech-ai-prototype.git
git push -u origin main
```

### Step 2 — Connect to Vercel
1. Go to **vercel.com** → Log in with GitHub
2. Click **"Add New Project"**
3. Select your `afyatech-ai-prototype` repository
4. Click **"Deploy"**

### Step 3 — Add your API key in Vercel
1. In your Vercel project → **Settings → Environment Variables**
2. Add:
   - `ANTHROPIC_API_KEY` = `sk-ant-your-key-here`
   - `FLASK_SECRET` = any long random string
3. Click **"Redeploy"**

Your app is now live at `https://afyatech-ai-prototype.vercel.app` 🎉

---

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/api/session/new` | Start a new triage session |
| `POST` | `/api/chat` | Send a patient message to Agent A |
| `GET`  | `/api/session/:id/status` | Get session triage status |
| `GET`  | `/api/audit` | TRAIL audit log (ODPC-accessible) |
| `GET`  | `/api/system/status` | Kill-switch status |
| `POST` | `/api/system/reset` | Three-key reauthorisation |
| `GET`  | `/health` | Health check |

---

## Safety Features

- **Temperature 0.1** — near-deterministic clinical responses
- **KEML RAG** — all medicine recommendations grounded in Kenya Essential Medicines List
- **Negative prompt** — blocks off-formulary drug recommendations
- **Kill-switch** — auto-halts after 3 safety flags in 60 minutes
- **Three-key reauth** — Medical Director + CTO + DPO co-signature to resume
- **Immutable audit log** — every agent action logged (ODPC-accessible)
- **Payload TTL** — payloads expire after 2 hours
- **Confidence threshold** — handoff blocked if confidence < 80%

---

## Ethics & Compliance

- **Kenya Data Protection Act 2019** — patient data stays in session memory only; no persistence without consent
- **Uganda Data Protection and Privacy Act 2019** — cross-border data transfer restrictions respected
- **Mental health data** — not stored, not logged beyond session
- **No PII in audit logs** — patient identifiers are hashed

---

## Disclaimer

This is a prototype for educational purposes. It is **not a certified medical device** and must not be used as a substitute for professional clinical judgment.

---

*AfyaTech · Chief AI Officer Capstone · East Africa · 2025*
