# Agents Store — Backend

FastAPI backend for the VS Code Agents Store platform.

---

## Requirements

| Requirement | Version |
|---|---|
| **Python** | **3.13.x** (tested on 3.13.5) |
| Redis | optional (rate limiting/caching; app works without it) |
| PostgreSQL | required for production; mock data used in dev mode |

> ⚠️ **Python 3.13 is required.** Earlier versions (3.11, 3.10, 3.9) will work but are not officially supported. All dependencies are pinned to wheels available for Python 3.13.

---

## Quick Start (Development)

### 1. Install dependencies

```powershell
# Using the Python 3.13 executable directly
C:\Users\<you>\AppData\Local\Programs\Python\Python313\python.exe -m pip install -r requirements.txt
```

### 2. Start the server

```powershell
cd backend
C:\Users\<you>\AppData\Local\Programs\Python\Python313\python.exe -m uvicorn src.main:app --reload --host 0.0.0.0 --port 8000
```

The API will be available at:
- **API base:** http://localhost:8000/api
- **Interactive docs:** http://localhost:8000/docs
- **ReDoc:** http://localhost:8000/redoc

---

## Project Structure

```
backend/
├── config/
│   └── config.yaml          # VIO API credentials & model config
├── requirements.txt
├── src/
│   ├── main.py              # FastAPI app entry point
│   ├── config.py            # App settings (pydantic-settings)
│   ├── database.py          # SQLAlchemy async engine
│   ├── cache.py             # Redis client
│   ├── logging_config.py    # Structured logging (structlog)
│   ├── api/
│   │   └── routes/
│   │       ├── agents.py    # GET/POST/PUT/DELETE /api/agents
│   │       ├── auth.py      # POST /api/auth/login|register
│   │       ├── installation.py
│   │       ├── interactions.py
│   │       └── users.py
│   ├── external/
│   │   ├── openai_client.py
│   │   ├── sendgrid_client.py
│   │   └── vio_client.py    # VIO API (OpenAI-compatible)
│   ├── middleware/
│   │   ├── auth.py          # JWT auth middleware
│   │   ├── cors.py          # CORS setup
│   │   ├── error_handler.py
│   │   └── rate_limit.py
│   ├── models/              # SQLAlchemy ORM models
│   ├── schemas/             # Pydantic request/response schemas
│   ├── security/
│   │   ├── jwt_handler.py
│   │   └── password.py
│   └── services/
│       ├── agent_service.py
│       ├── llm_service.py   # VIO LLM integration
│       ├── mock_data_service.py  # Dev-mode sample data
│       └── ...
└── tests/
```

---

## LLM Integration (VIO API)

The backend uses your **VIO API** (OpenAI-compatible) instead of OpenAI directly.

Configuration is in `config/config.yaml`:

```yaml
vio:
  base_url: https://vio.automotive-wan.com:446
  api_token: <your-token>
  headers:
    useLegacyCompletionsEndpoint: 'false'
    X-Tenant-ID: default_tenant
  primary_model: Claude 4.5 Sonnet
  fallback_model: Claude 3.5 Sonnet
```

The service automatically falls back to `fallback_model` on rate limit errors.

---

## Environment Variables

Create a `.env` file in the `backend/` directory (optional for dev):

```env
DATABASE_URL=postgresql+asyncpg://user:password@localhost:5432/agents_manager
REDIS_URL=redis://localhost:6379
JWT_SECRET_KEY=your-secret-key-change-in-production
DEBUG=true
```

### Git-backed catalog storage

Agents, skills, scripts, MCP servers, and hooks are synchronized from the `main` branch of the configured catalog repository. Defaults point to:

```env
GIT_CATALOG_REPO_URL=https://github-ix.int.automotive-wan.com/uidc1098/ai4dev.git
GIT_CATALOG_REPO_PATH=./backend/data/ai4dev
GIT_CATALOG_MAIN_BRANCH=main
GIT_CATALOG_ROOT=.github
GIT_CATALOG_BRANCH_PREFIX=psersonal
GIT_CATALOG_SYNC_INTERVAL_HOURS=24
```

The backend mirrors `.github/agents`, `.github/skills`, `.github/scripts`, `.github/mcp-servers`, and `.github/hooks` into the local database on startup and every 24 hours. Website uploads are committed and pushed to `psersonal/<username>` branches while preserving the same folder structure.

> In **debug mode** (`DEBUG=true`), the app serves mock agent data when the database is unavailable.

---

## Key Dependencies

| Package | Purpose |
|---|---|
| `fastapi` | Web framework |
| `uvicorn` | ASGI server |
| `sqlalchemy` | ORM (async) |
| `asyncpg` | PostgreSQL async driver |
| `pydantic` / `pydantic-settings` | Validation & config |
| `openai` | VIO API client (OpenAI-compatible) |
| `pyyaml` | VIO config file parsing |
| `numpy` | Embedding similarity calculations |
| `bcrypt` | Password hashing |
| `PyJWT` | JWT token handling |
| `structlog` | Structured logging |
| `redis` | Caching & rate limiting |

---

## Running Tests

```powershell
C:\Users\<you>\AppData\Local\Programs\Python\Python313\python.exe -m pytest tests/ -v
```
