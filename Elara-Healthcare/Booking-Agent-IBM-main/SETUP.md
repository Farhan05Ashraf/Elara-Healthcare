# Hospital Management & Patient Assistance System — Setup & Documentation

An AI-assisted hospital front desk: a FastAPI backend with two Groq-powered assistants (one for patients, one for doctors/nurses/admins) and a React 19 frontend with a portal for each role.

```
booking-project/
├── backend/     FastAPI + SQLite API, AI assistants, reminders
├── frontend/    React 19 + Vite UI (public site + patient / doctor / nurse / admin portals)
└── SETUP.md     ← you are here
```

**The central idea:** the AI handles routine administration and *retrieval*; doctors and nurses keep every medical decision. The AI never diagnoses, never prescribes, never changes a dose, and stops completely when a message looks like an emergency or involves pregnancy.

---

## 1. What it does

### Appointment management
- Book with a specific **doctor**. Each doctor has working days/hours; the booking form shows their free 30-minute slots, and the chat checks the same rules.
- **Cancel or reschedule** — from the patient portal, from the chat, or (anonymously) with the booking ID + the email it was made with.
- **Check availability** — "when is Dr Sharma free on Monday?"
- No double-booking (enforced per doctor, including under simultaneous requests), no booking in the past, no booking outside working hours.

### Automatic reminders
A background job emails **both the patient and the doctor** (date, time, doctor, reason) about every *confirmed* appointment starting within the next 24 hours — once each. Staff can also click **Send due reminders** to run it immediately. Needs SMTP configured; see §3. On hosts that put the service to sleep when idle (e.g. Render free tier) reminders only go out while it is awake.

### Doctor ↔ patient interaction
- Patients message **their own doctors** (those they have an appointment or prescription with) and doctors reply, in the *Messages* tab. It's human-to-human: the AI is not in that thread.
- The AI assists each side with information retrieval only (below).

### Symptom-based disease identification
Patients and staff describe symptoms; the assistant matches them against the **predefined disease database** and returns the conditions that list those symptoms (ranked, with which symptoms matched, the suggested specialty, and a care note). It is reference/decision support, never a diagnosis, and says so.

### Medicine & prescription assistance
- **Doctors** write prescriptions (diagnosis + medicines with dosage, timing, duration, instructions). That text is the only prescription data the system holds.
- **Patients** ask "what did my doctor prescribe / when do I take it / what was my diagnosis?" The assistant calls a database lookup, and the backend attaches the doctor's **exact wording as a card under the reply** — the model is told not to retype doses, because language models paraphrase.
- **Doctors/nurses** can ask the staff assistant "which medicines are listed for influenza?" or "what was prescribed to a@b.com?". Those answers are written by the backend from stored data, not by the model.

### Emergency & pregnancy override
- Every patient message is checked by **plain code (regex), before any AI call**. If it mentions something like chest pain, trouble breathing, unconsciousness, severe bleeding, self-harm… or anything about pregnancy, the AI is **not called at all**. The patient sees an explanation and the emergency number, a case opens in the **Emergency queue**, and doctors/nurses are emailed.
- The conversation switches to a live thread where **only doctors and nurses** reply. The chat stays locked even if the patient's next message looks harmless.
- A symptom lookup that strongly matches an emergency condition also forces the override, replacing whatever the model was about to say.
- It deliberately over-triggers (a false alarm costs a nurse seconds; a miss costs more). A negation directly next to the phrase ("no chest pain", "I'm not pregnant") is ignored.

### Roles

| Role | Can do |
|---|---|
| **Visitor** (no account) | Chat to book/cancel/reschedule, manual form, look up a booking by ID. Emergency hand-off works without an account. |
| **Patient** | Everything above, plus: portal with appointments, prescriptions, messages to their doctors, assistant that knows who they are. Register themselves. |
| **Doctor** | See/accept/reject **their own** appointments, patient list, write prescriptions, message patients, Emergency queue, staff assistant. |
| **Nurse** | See and manage all appointments (accept / reject / cancel / reschedule), view patients and their prescriptions (read-only), Emergency queue, staff assistant. |
| **Admin** | All appointments (and delete), add/remove doctors, create doctor/nurse/admin logins, send reminders, staff assistant. |

The older `staff` role is kept so existing accounts still load, but it has no screens — create a nurse or admin login instead.

---

## 2. Tech stack

| Layer | Tech |
|---|---|
| Backend | FastAPI, SQLAlchemy (async), SQLite, JWT auth (`python-jose`), `bcrypt` |
| AI | Groq (`openai/gpt-oss-120b` by default) — tool-calling for the patient chat, intent classification for the staff assistant |
| Frontend | React 19, Vite, `framer-motion`, `lucide-react` |
| Email | SMTP: booking created/accepted/rejected/cancelled/rescheduled, reminders, emergency alerts |

No database server to install — SQLite is a single file (`backend/bookings.db`), created automatically. New columns are added to an existing file automatically on startup, so upgrading doesn't lose data.

---

## 3. Setup — Backend

```bash
cd backend
python -m venv venv
source venv/bin/activate        # Windows (PowerShell): venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --reload
```

Runs at **http://localhost:8000**. Interactive API docs at **http://localhost:8000/docs**.

On first run it loads the reference **disease/medicine database** and four **sample doctors** (set `SEED_SAMPLE_DATA=false` once you've added your own).

### Getting the AI assistants working (Groq API key)

1. Go to **[console.groq.com/keys](https://console.groq.com/keys)**, sign up or log in.
2. Click **Create API Key**, copy the key (starts with `gsk_...`).
3. Put it in `backend/.env` as `GROQ_API_KEY=gsk_...` and restart the backend.

Without it, everything else works; the chat replies "having trouble connecting". Never commit `.env` — it is git-ignored.

### Environment variables (`backend/.env`)

| Variable | Purpose | Default / required |
|---|---|---|
| `BUSINESS_NAME` | Shown in emails and the assistant's greeting | `Elara Healthcare` |
| `ADMIN_KEY` | Secret that lets you create the **first** admin account (and still works as an admin header). Keep it secret. | `changeme123` — **change it** |
| `JWT_SECRET_KEY` | Signs login tokens | placeholder — **change before deploying** |
| `JWT_ALGORITHM` / `JWT_EXPIRE_MINUTES` | Token config | `HS256` / `1440` |
| `DATABASE_URL` | SQLAlchemy URL | `sqlite+aiosqlite:///./bookings.db` |
| `CLINIC_TZ` | Timezone for working hours and "today" | `Asia/Kolkata` |
| `SMTP_HOST` / `SMTP_PORT` / `SMTP_USER` / `SMTP_PASSWORD` | Email (Gmail: use an *App Password*) | placeholders — email silently fails until set |
| `REMINDER_HOURS_BEFORE` | How far ahead a confirmed appointment is reminded | `24` |
| `REMINDER_INTERVAL_SECONDS` | How often the reminder job runs | `300` |
| `SEED_SAMPLE_DATA` | Insert 4 sample doctors whenever there are none (so deleting them all brings them back on restart unless this is `false`) | `true` |
| `EMERGENCY_NUMBER_TEXT` | Shown when the override fires | `112 (or 108 for an ambulance in India)` |
| `GROQ_API_KEY` / `GROQ_MODEL` | AI assistants | empty / `openai/gpt-oss-120b` |
| `CORS_ORIGINS` | Comma-separated browser origins allowed to call the API | `*` (set your real frontend domain in production) |

---

## 4. Setup — Frontend

```bash
cd frontend
npm install
npm run dev
```

Runs at **http://localhost:5173**. Variables in `frontend/.env`:

| Variable | Purpose | Default |
|---|---|---|
| `VITE_API_URL` | Backend base URL, no trailing slash. **Must point at the backend you're running** — a deployed URL here is why local chat fails with CORS errors. | `http://localhost:8000` |
| `VITE_BUSINESS_NAME` | Header/footer name | `Elara Healthcare` |
| `VITE_CLINIC_TZ` | Timezone all times are displayed in (match `CLINIC_TZ`) | `Asia/Kolkata` |
| `VITE_EMERGENCY_NUMBER` | Footer emergency notice | `112 (108 for an ambulance)` |

Vite reads `.env` only at startup — restart `npm run dev` after changing it.

---

## 5. Try it end to end

1. Open **http://localhost:5173**. As a visitor, chat: *"I'd like to see Dr Sharma tomorrow at 11"* → it checks her availability, asks for your name/email/reason, confirms, books.
2. Click **Sign in → Set up an admin account**, use the `ADMIN_KEY` from `backend/.env`, then sign in.
3. **Doctors & staff** tab → for a sample doctor click **Create login** (or add a new doctor with a password). Also create a **nurse** login there.
4. Sign out. **Sign in → New patient? Create an account.** Book from the **Book** tab (pick a doctor, pick a slot), see it under **Appointments**, try Reschedule and Cancel.
5. Sign in as the **doctor**: accept the appointment, open **Patients**, write a prescription, then **Message** the patient.
6. Back as the **patient**: **Prescriptions** shows it, **Messages** shows the doctor's note, and in **Assistant** ask *"what did my doctor prescribe?"* — the exact card appears under the reply.
7. As a visitor type *"I have chest pain"*: the AI stops, and the case appears under the nurse/doctor's **Emergency queue** with a red badge. Reply from there and watch it appear in the visitor's chat. Resolve it.
8. As the doctor, click the sparkle button (staff assistant): *"fever, dry cough, body ache and chills — which conditions match?"* then *"medicines for influenza"*.

---

## 6. How the AI is kept in its lane

| Risk | Control (in code, not just prompt) |
|---|---|
| Emergency / pregnancy answered by AI | `safety.py` regex runs *before* any model call; conversation stays locked; case handed to staff |
| Model invents medical facts | Symptom/disease/medicine text comes only from database tool results; staff-assistant replies are written by the backend |
| Model misquotes a dose | Backend attaches the doctor's exact prescription as a card; prompt tells the model not to retype it |
| Model books something unconfirmed | `book_appointment` is refused unless `check_availability` ran for that exact doctor/time in the same request |
| Past times, closed hours, double-booking | `scheduling.validate_slot` + a booking lock, used by both REST routes and AI tools |
| Client rewrites the assistant's rules | Chat accepts only `user`/`assistant` turns, max 40 messages × 2000 chars |
| Anyone cancelling someone's booking | Needs the owner's login, or booking ID + matching email (wrong email looks like "not found") |
| Reading someone's prescriptions | Patient tools are scoped to the signed-in patient; anonymous chats get no prescription tools |

### Limits you should know about
- The **disease/medicine data is generic demo reference material** with no dosages. A clinician must review or replace it before real use (`backend/knowledge.py`).
- Doctors and nurses can look up any patient's prescriptions by email (continuity of care). Tighten `GET /prescriptions` if you need per-doctor privacy.
- Patient self-registration has **no email verification** and the public chat has **no rate limiting** — add both before exposing it widely (the chat spends Groq quota).
- Emergency detection is keyword-based; it will miss unusual phrasing. It is a safety net, not a triage system.
- Not a medical device. Don't use it to make clinical decisions.

---

## 7. API reference

Interactive docs at `/docs`. "JWT" = `Authorization: Bearer <token>`. Admin routes also accept the legacy `X-Admin-Key` header.

| Method | Path | Who | Purpose |
|---|---|---|---|
| GET | `/health` | none | Liveness check |
| POST | `/auth/register` | none | Patient self-registration |
| POST | `/auth/signup` | admin | Create an admin or nurse login |
| POST | `/auth/login` | none | Get a JWT |
| GET | `/auth/me` | JWT | Current user |
| GET | `/doctors` | none | List doctors |
| GET | `/doctors/{id}/availability?date=` | none | Free 30-min slots for a clinic-local date |
| GET | `/admin/doctors` | admin | Doctors incl. email / login status |
| POST | `/doctors` | admin | Add a doctor (optionally with a login) |
| POST | `/doctors/{id}/account` | admin | Give a doctor a login |
| DELETE | `/doctors/{id}` | admin | Remove (blocked if upcoming appointments) |
| POST | `/bookings` | none (patient JWT links it) | Book |
| GET | `/bookings/mine` | patient | My bookings |
| GET | `/bookings` | admin, nurse, doctor | List (doctor sees only their own) |
| GET | `/bookings/{id}` | none | Status lookup by ID |
| PATCH | `/bookings/{id}/status` | admin, nurse, doctor (own) | Accept / reject / cancel |
| POST | `/bookings/{id}/cancel` | owner JWT, or ID + email | Cancel |
| POST | `/bookings/{id}/reschedule` | owner JWT, or ID + email | Move to a free slot |
| DELETE | `/bookings/{id}` | admin | Delete |
| POST | `/reminders/run` | admin, nurse, doctor | Send due reminders now |
| POST | `/prescriptions` | doctor | Write a prescription |
| GET | `/prescriptions?patient_email=` | admin, nurse, doctor | A patient's prescriptions |
| GET | `/prescriptions/mine` | patient | My prescriptions |
| GET | `/patients` | admin, nurse, doctor | Patients seen (doctor: own) |
| GET | `/my/doctors` | patient | Doctors I can message |
| GET | `/messages/threads` · `/messages/with/{user_id}` | doctor, patient | Conversations |
| POST | `/messages` | doctor, patient | Send (only between assigned doctor/patient) |
| GET | `/escalations?status=` | doctor, nurse | Emergency / pregnancy queue |
| GET·POST | `/escalations/{id}/messages` | doctor, nurse | Read / reply to a case |
| POST | `/escalations/{id}/resolve` | doctor, nurse | Close a case |
| GET·POST | `/public/escalations/{id}[/messages]` | case ID | Patient side of a hand-off |
| POST | `/public/chat` | none (patient JWT personalises it) | Patient assistant |
| POST | `/agent/query` | admin, nurse, doctor | Staff assistant |

---

## 8. Deployment

**Backend** → any Python host (Render, Railway, Fly.io…).
- Set `CORS_ORIGINS` to your real frontend domain (not `*`), a real `JWT_SECRET_KEY` and `ADMIN_KEY`, `GROQ_API_KEY`, and SMTP settings. After changing env vars on Render, **redeploy** — a running service doesn't pick them up.
- **Persistence:** SQLite lives on the host's disk. On Render's free tier that disk is wiped whenever the service restarts, which deletes every account, appointment and prescription (the reference data and sample doctors are re-created on boot). For anything beyond a demo, attach a persistent disk or move to Postgres (`DATABASE_URL` + `asyncpg`; the code is dialect-neutral but only SQLite has been tested).

**Frontend** → Vercel (Vite is auto-detected). Set `VITE_API_URL` to the deployed backend URL under Project Settings → Environment Variables, and redeploy.

---

## 9. Bugs found & fixed along the way

1. **Password hashing crashed on signup** — `passlib` 1.7.4 breaks against `bcrypt>=4.1`. Fixed by calling `bcrypt` directly.
2. **Booking times shifted by hours** — SQLite drops timezone info, so times came back untagged and browsers read them as local. Fixed by tagging as UTC on the way out; incoming times are now converted to UTC too. The UI shows clinic time (`VITE_CLINIC_TZ` / `CLINIC_TZ`).
3. **`.env` corruption** — two settings were merged onto one line / had a stray character. Fixed.
4. **Deprecated AI model** — `llama-3.3-70b-versatile` was retired; default is now `openai/gpt-oss-120b`.
5. **Missing `greenlet`** — SQLAlchemy's async engine needs it; now in `requirements.txt`.
6. **Past times were bookable** — now rejected in code for every entry point.
7. **Admin view reset on refresh** — the signed-in area and tab now survive a page refresh.
8. **Model paraphrased prescriptions** — now shown as an exact backend-attached card (§1).

---

## 10. Troubleshooting

- **"Couldn't reach the booking service" / CORS error locally** → `frontend/.env` `VITE_API_URL` points at a deployed backend, or the backend isn't running. Fix it and restart `npm run dev`.
- **CORS error on the live site** → the backend's `CORS_ORIGINS` doesn't include your frontend domain, or you changed it but didn't redeploy.
- **Chat says "having trouble connecting"** → `GROQ_API_KEY` missing/invalid, or `GROQ_MODEL` is a retired model name.
- **Signup says "Invalid admin key"** → `ADMIN_KEY` in `backend/.env` doesn't match what you typed.
- **"Not a valid email address"** → reserved domains such as `.test` are rejected; use a real-looking domain like `example.com`.
- **Everything vanished after a deploy/restart** → the database file was on an ephemeral disk (§8).
- **No reminder emails** → SMTP isn't configured (check backend logs), the appointment isn't *confirmed* yet, or it isn't within 24 hours.
- **`source: command not found` on Windows** → use `venv\Scripts\Activate.ps1` in PowerShell.
