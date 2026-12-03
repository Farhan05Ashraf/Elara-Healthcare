# Hospital Management & Patient Assistance System

Appointment booking, reminders, doctor–patient messaging, prescriptions, symptom lookup against a reference database, and an emergency/pregnancy override that hands the conversation to doctors and nurses. The AI retrieves and assists; doctors and nurses make the medical decisions.

Quickstart below. For full documentation — features, API reference, environment variables, deployment, and known fixes — see **[SETUP.md](./SETUP.md)**.

```bash
# Terminal 1 — backend
cd backend
python -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --reload

# Terminal 2 — frontend
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173**. Everything works immediately except the AI assistants, which need a free Groq API key — see [SETUP.md](./SETUP.md#3-setup--backend). To get started: **Sign in → Set up an admin account** (admin key is `ADMIN_KEY` in `backend/.env`), then create doctor and nurse logins from the admin dashboard. [SETUP.md](./SETUP.md#5-try-it-end-to-end) has a full walkthrough.
