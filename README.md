# Job Application Agent

Local-only web app for fetching internship listings, extracting a profile from a resume, and filling Greenhouse applications for human review. The app never clicks submit.

## Guardrails

- Runs on localhost for a single user.
- Opens Playwright headful so you can watch and submit manually.
- Does not bypass CAPTCHAs, bot detection, or login walls. Those jobs are marked skipped.
- Ollama answers are drafts. Review them before submitting.
- Only Greenhouse applications are fillable right now; Ashby and Lever are structured for later adapters.

## Requirements

- Windows with Python 3.11+ available as `py`
- Node.js and npm
- Ollama

Install and prepare Ollama:

```powershell
ollama pull llama3.2
```

## Backend Setup

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -r requirements.txt
py -m playwright install chromium
```

Run the FastAPI backend:

```powershell
py -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

Open the API docs:

```text
http://127.0.0.1:8000/docs
```

Useful smoke checks:

```powershell
curl http://127.0.0.1:8000/api/health
curl http://127.0.0.1:8000/api/profile
curl http://127.0.0.1:8000/api/jobs
```

## Frontend Setup

```powershell
cd frontend
npm install
npm run dev
```

Open:

```text
http://localhost:5173
```

By default the frontend calls `http://localhost:8000/api`. Override it with `VITE_API_BASE_URL` when the backend is on a different host or port.

## Tests

```powershell
py -m pytest
npm run build
```

## Workflow

1. Start Ollama.
2. Start the backend.
3. Start the frontend.
4. Upload a PDF resume in Upload & Profile. The backend extracts PDF text with `pdfplumber`, asks Ollama to structure it into the profile schema, stores the raw resume text and structured profile in SQLite, and returns the profile for review.
5. Edit and save the profile.
6. Fetch jobs from the Jobs dashboard.
7. Select Greenhouse jobs and click Apply to selected.
8. Watch the headful browser. The backend fills standard fields, uploads the resume, drafts free-text answers with Ollama, fills those drafts, and leaves the page open for review and manual submit.
9. Use the Review queue to inspect status, filled fields, and saved draft answers.

## Data

Runtime data is stored under `data/`:

- `data/app.db`: SQLite database for profile, jobs, applications, drafts, and settings.
- `data/uploads/resume.pdf`: latest uploaded resume.

Existing CLI scripts are kept at the project root:

- `fetch_jobs.py`: source listing fetch/filter/classification logic.
- `profile.py`: profile schema template.
- `apply_greenhouse.py`: Playwright Greenhouse field matching helpers.
