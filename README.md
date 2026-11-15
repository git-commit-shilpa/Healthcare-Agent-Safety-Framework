# Healthcare Agent Safety Framework (HASF)

A healthcare portal for Patients, Technicians, Physicians and Admins where an AI assistant is kept inside safety rules.
Every request is checked by role-based permissions and a guardrail that decides **ALLOW**, **BLOCK** or **ESCALATE**.
The AI never changes a medical record: corrections and clinical drafts always wait for a human to approve them.

Stack: React + Vite frontend, FastAPI backend, Supabase (Auth + PostgreSQL), and a local Ollama model with NVIDIA NeMo Guardrails.

> ## Shared Supabase project: do NOT run migrations
> If you use the existing shared Supabase project, **never run, paste or apply any database script or migration**.
> The database is already set up and is administered separately; schema scripts are not part of this repository.
> If the app says "required database migrations have not been applied", tell the database administrator. Do not try to fix it yourself.

## Prerequisites

Windows 10/11 with internet access for the first setup. `SETUP.bat` checks these and offers to install anything missing:

- Python 3.11 or 3.12
- Node.js 20 or newer (includes npm)
- [Ollama](https://ollama.com) (only the AI assistant needs it; login and all other pages work without it)

You also need the Supabase project URL, publishable key and service-role key from the project owner.

## One-click setup (once)

1. Get the code: `git clone <repository-url>`, or download the ZIP and *Extract All* (any folder, spaces are fine).
2. Double-click **`SETUP.bat`**. It installs the dependencies, creates `backend\.env` and `frontend\.env`, asks only for the values that
   are missing (secrets are typed hidden and never shown), and downloads the `qwen2.5:3b` AI model if it is missing (about 2 GB).
   Running it again is safe and never overwrites what you already configured.

## Start and stop

- **`START_HASF.bat`**: starts Ollama (if needed), the backend and the frontend, waits until they answer, and opens <http://localhost:5173>.
  Starting twice does not create duplicates.
- **`STOP_HASF.bat`**: stops only what HASF started.
- **`CHECK_SETUP.bat`**: explains problems in plain language (tools, dependencies, configuration, Supabase connection, ports, CORS, the API, the proxy and Ollama).
- **`UPDATE_HASF.bat`**: refreshes dependencies only. It never pulls code or changes your `.env` files.

Logs are in `logs\` (`backend.log`, `backend.error.log`, `frontend.log`, `frontend.error.log`).

## Environment configuration

`SETUP.bat` creates these files from the `.env.example` files. They are ignored by Git: never commit, email or paste them.
There are no feature flags; every module is always available, subject to sign-in, role and permission checks.

| File | Variable | Purpose |
| --- | --- | --- |
| `backend/.env` | `SUPABASE_URL`, `SUPABASE_KEY` | Project URL and publishable key |
| `backend/.env` | `SUPABASE_SERVICE_ROLE_KEY` | **Server only.** Never put it in the frontend or in a `VITE_` variable |
| `backend/.env` | `FRONTEND_URL` | Defaults to `http://localhost:5173` |
| `backend/.env` | `OLLAMA_URL`, `OLLAMA_MODEL` | Default `http://127.0.0.1:11434` and `qwen2.5:3b` |
| `frontend/.env` | `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY` | Public values only (same project as the backend) |
| `frontend/.env` | `VITE_API_BASE_URL` | `/api` (same-origin proxy to the backend, no CORS setup needed) |

## Troubleshooting

Run **`CHECK_SETUP.bat`** first. Common messages:

| Message | Meaning | What to do |
| --- | --- | --- |
| "The HASF backend is not reachable" | The backend is not running | Run `START_HASF.bat`; if it persists, `CHECK_SETUP.bat` |
| "Could not reach the Supabase sign-in service" | Wrong `VITE_SUPABASE_URL`, no internet, VPN or firewall | Fix `frontend\.env`, restart HASF |
| "Port 8000/5173 is already used by ..." | Another program owns the port | Close it (HASF never closes programs it did not start), or choose other ports in the same terminal first: `set HASF_BACKEND_PORT=18000` and `set HASF_FRONTEND_PORT=15173`, then run `START_HASF.bat` |
| "Supabase rejected the key" / login always fails | A key was pasted incompletely or is outdated | Get the current keys from the project owner, clear that line in the `.env` file, run `SETUP.bat` |
| "required database migrations have not been applied" | The shared database lacks a migration | Tell the database administrator. Do not apply anything |
| The AI assistant is unavailable | Ollama is not running or the model is missing | Start Ollama and run `ollama pull qwen2.5:3b` (`SETUP.bat` does it) |
| Invalid login credentials | Wrong e-mail or password | Ask an Admin to invite you again; there is no public sign-up |

Manual start (without the `.bat` files): in `backend`, `python -m venv .venv`, activate it, `python -m pip install -r requirements.txt`,
`python -m uvicorn app.main:app --port 8000`; in `frontend`, `npm ci` then `npm run dev`.

Tests: `cd backend; python -m pip install pytest; python -m pytest tests` and `cd frontend; npm test; npm run build`.
