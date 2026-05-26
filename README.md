# UX Agents Store

A full-stack web application for discovering, publishing, and managing VS Code agents within your organization.

## Overview

UX Agents Store provides a centralized marketplace where developers can:
- **Discover** community-built VS Code agents with search and filtering
- **Install** agents directly via one-click PowerShell commands or ZIP download
- **Publish** their own agents with multi-file upload support
- **Manage** personal agent collections and track installation history
- **Like and share** agents with team members

## Tech Stack

| Layer | Technology |
|---|---|
| Frontend | Vanilla JS, HTML5, CSS3 (no build step) |
| Backend | Python 3.11+, FastAPI, SQLAlchemy (async) |
| Database | SQLite (dev) / PostgreSQL (production) |
| Cache | Redis (optional) |
| Auth | JWT (bcrypt password hashing) |
| LLM | OpenAI GPT-4 / VIO integration |
| Email | SendGrid |
| Container | Docker / Docker Compose |

## Project Structure

```
AgentsStore/
├── backend/
│   ├── src/
│   │   ├── api/routes/       # Auth, agents, users, installation endpoints
│   │   ├── models/           # SQLAlchemy ORM models
│   │   ├── schemas/          # Pydantic request/response schemas
│   │   ├── services/         # Business logic (agent, LLM, email, etc.)
│   │   ├── security/         # JWT handling, password hashing
│   │   ├── middleware/        # CORS, auth, rate limiting, error handling
│   │   └── main.py           # FastAPI app entry point
│   ├── data/                 # SQLite database & mock seed data
│   ├── migrations/           # SQL migration scripts
│   └── requirements.txt
├── frontend/
│   ├── index.html            # Single-page app shell
│   ├── styles.css
│   ├── js/                   # App, auth, agent list/detail, install, upload, etc.
│   ├── components/           # Reusable HTML components (modals, dialogs)
│   ├── pages/                # Home, agent detail, manager, admin, login
│   └── serve.py              # Development HTTP server
├── docs/                     # API, deployment, development, user guides
├── docker-compose.yml
└── start-servers.ps1
```

## Quick Start (Local Development)

### Prerequisites
- Python 3.11+
- Node.js not required (no build step)

### 1. Create a virtual environment

```powershell
cd C:\Projects\AgentsStore
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt
```

### 2. Start the servers

```powershell
.\start-servers.ps1
```

Or manually in two terminals:

```powershell
# Terminal 1 — Backend
.venv\Scripts\python -m uvicorn backend.src.main:app --host 0.0.0.0 --port 8001

# Terminal 2 — Frontend
cd frontend
..\\.venv\Scripts\python serve.py 3000
```

### 3. Open the app

| Service | URL |
|---|---|
| Frontend | http://localhost:3000 |
| Backend API | http://localhost:8001 |
| API Docs (Swagger) | http://localhost:8001/docs |

### Default credentials

| Username | Password |
|---|---|
| `jianbo.zhao` | `password123` |

## Configuration

The backend is configured via environment variables or a `.env` file in the project root.

| Variable | Default | Description |
|---|---|---|
| `STORAGE_BACKEND` | `sqlite` | `json` / `sqlite` / `postgresql` |
| `SQLITE_PATH` | `./backend/data/agents.db` | Path to SQLite database |
| `DATABASE_URL` | — | PostgreSQL connection string (production) |
| `REDIS_URL` | `redis://localhost:6379` | Redis URL (optional, used for caching) |
| `JWT_SECRET_KEY` | `your-secret-key-change-in-production` | **Change this in production** |
| `OPENAI_API_KEY` | — | OpenAI key for LLM features |
| `SENDGRID_API_KEY` | — | SendGrid key for email notifications |

## Running with Docker

```bash
# Copy and edit the example config
cp reference/config/config.yaml.example reference/config/config.yaml

# Start all services (PostgreSQL, Redis, backend, frontend)
docker compose up --build
```

The `docker-compose.override.yml` file can be used for local overrides.

## API Overview

All endpoints are prefixed with `/api`. Protected endpoints require a `Bearer` JWT token.

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/auth/register` | Register a new user |
| `POST` | `/api/auth/login` | Login and receive a JWT |
| `GET` | `/api/agents` | List/search agents |
| `GET` | `/api/agents/{id}` | Get agent details |
| `POST` | `/api/agents` | Publish a new agent |
| `GET` | `/api/agents/{id}/install-script` | Get PowerShell install script |
| `GET` | `/api/agents/{id}/download` | Download agent as ZIP |
| `POST` | `/api/agents/{id}/like` | Like an agent |
| `GET` | `/api/users/me` | Get current user profile |

See [docs/API.md](docs/API.md) for the full reference.

## Agent Installation Methods

### Method 1: PowerShell one-liner (recommended)

```powershell
irm 'http://localhost:8001/api/agents/{agentId}/install-script' | iex
```

### Method 2: ZIP download

Download the agent ZIP from the Install modal and extract it to your VS Code user data folder.

See [INSTALLATION_METHODS.md](INSTALLATION_METHODS.md) for detailed instructions.

## Rate Limits

| Endpoint group | Limit |
|---|---|
| Search / browse | 1,000 requests / hour |
| Install | 100 installs / hour |
| Upload / create | 20 uploads / day |

## Running Tests

```powershell
.venv\Scripts\python -m pytest backend/tests/ -v
```

## Documentation

- [docs/API.md](docs/API.md) — Full API reference
- [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) — Development guide
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) — Production deployment
- [docs/USER_GUIDE.md](docs/USER_GUIDE.md) — End-user guide
- [STARTUP.md](STARTUP.md) — Quick startup & troubleshooting

## License

Internal use only — UX Agents Team, Aumovio.
