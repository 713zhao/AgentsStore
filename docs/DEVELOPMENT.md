# Development Guide

## Quick Start

```bash
# 1. Clone the repository
git clone https://github.com/your-org/agents-manager.git
cd agents-manager

# 2. Create and activate virtual environment
python -m venv .venv
source .venv/bin/activate        # Unix/macOS
.\.venv\Scripts\Activate.ps1     # Windows PowerShell

# 3. Install backend dependencies
pip install -r backend/requirements.txt

# 4. Copy environment variables
cp .env.example .env
# Edit .env — set DATABASE_URL, JWT_SECRET_KEY, OPENAI_API_KEY at minimum

# 5. Start PostgreSQL (example via Docker)
docker run -d --name pg -e POSTGRES_USER=dev -e POSTGRES_PASSWORD=dev \
  -e POSTGRES_DB=agents_manager -p 5432:5432 postgres:15-alpine

# 6. Run database migrations
cd backend
alembic upgrade head
cd ..

# 7. Start the backend
uvicorn backend.src.main:app --reload --port 8000

# 8. Open the frontend
# Serve frontend/ with any static file server:
npx serve frontend -p 3000
# Or open frontend/pages/index.html directly in a browser
```

The interactive API docs are at <http://localhost:8000/docs>.

---

## Project Structure

```
agents_manager/
├── backend/
│   ├── src/
│   │   ├── api/
│   │   │   └── routes/         # FastAPI routers
│   │   ├── core/               # Config, security, database
│   │   ├── models/             # SQLAlchemy ORM models
│   │   └── services/           # Business logic
│   ├── tests/
│   │   ├── unit/               # Pure unit tests (no DB)
│   │   └── integration/        # HTTP integration tests
│   ├── alembic/                # DB migrations
│   └── requirements.txt
├── frontend/
│   ├── pages/                  # HTML pages
│   ├── components/             # Reusable HTML fragments
│   ├── js/                     # JavaScript modules
│   └── css/                    # Stylesheets
├── docs/                       # This documentation
├── .github/
│   └── workflows/              # CI/CD pipelines
└── docker-compose.yml
```

---

## Running Tests

```bash
# All tests
.venv\Scripts\python.exe -m pytest backend/tests/ --tb=short -q   # Windows
python -m pytest backend/tests/ --tb=short -q                      # Unix

# With coverage report
python -m pytest backend/tests/ --cov=backend/src --cov-report=term-missing

# Unit tests only
python -m pytest backend/tests/unit/ -q

# Integration tests only
python -m pytest backend/tests/integration/ -q

# Specific file
python -m pytest backend/tests/unit/test_versioning.py -v
```

Coverage must remain at or above **80%**; the CI pipeline enforces this with `--cov-fail-under=80`.

---

## Adding a New Endpoint

1. **Create tests first** in `backend/tests/integration/test_<feature>.py`.
2. **Add route** in an existing or new file under `backend/src/api/routes/`.
3. **Register** the router in `backend/src/api/routes/__init__.py`.
4. **Add service logic** in `backend/src/services/<service>.py`.
5. **Run tests** and iterate until they pass.

---

## Database Migrations

```bash
cd backend

# Create a new migration after editing models
alembic revision --autogenerate -m "add_table_xyz"

# Apply migrations
alembic upgrade head

# Downgrade one step
alembic downgrade -1
```

---

## Code Style

- **Python**: [PEP 8](https://peps.python.org/pep-0008/). Use type hints on all function signatures.
- **JavaScript**: No framework, vanilla ES2020+. Functions are prefixed with their module name (`LikeButton.init()`).
- **HTML**: Semantic tags, ARIA labels on interactive elements.

Run linting locally:

```bash
pip install flake8
flake8 backend/src/ --max-line-length=120
```

---

## Environment Variables Reference

See [DEPLOYMENT.md](DEPLOYMENT.md#environment-variables) for the full list.

For local development, the minimum required variables are:

| Variable         | Example value                                      |
|------------------|----------------------------------------------------|
| `DATABASE_URL`   | `postgresql+asyncpg://dev:dev@localhost/agents_manager` |
| `JWT_SECRET_KEY` | `<random 64-char hex>`                             |
| `OPENAI_API_KEY` | `sk-...`                                           |

---

## Contributing

1. Create a feature branch: `git checkout -b feature/my-change`
2. Follow the TDD workflow above.
3. Ensure all tests pass and coverage stays ≥ 80%.
4. Open a pull request against `main`. The CI pipeline will run tests automatically.
