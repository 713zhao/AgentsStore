# Deployment Guide

## Prerequisites

| Tool        | Version   |
|-------------|-----------|
| Python      | 3.12+     |
| PostgreSQL  | 15+       |
| Redis       | 7+ (optional, rate limiting) |
| Docker      | 24+ (optional) |

---

## Environment Variables

Create a `.env` file in the project root (copy from `.env.example`):

```env
# Database
DATABASE_URL=postgresql+asyncpg://user:password@localhost:5432/agents_manager

# JWT
JWT_SECRET_KEY=<generate a 64-char random hex string>
JWT_ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=60

# Redis (optional — rate limiting)
REDIS_URL=redis://localhost:6379/0

# OpenAI (required for LLM file analysis)
OPENAI_API_KEY=sk-...

# SendGrid (optional — share / notify emails)
SENDGRID_API_KEY=SG....
FROM_EMAIL=noreply@yourdomain.com
APP_BASE_URL=https://yourdomain.com

# File storage
AGENT_FILES_DIR=/var/agent_files
```

---

## Database Setup

```bash
# Create the database
psql -U postgres -c "CREATE DATABASE agents_manager;"

# Run Alembic migrations
cd backend
alembic upgrade head
```

---

## Local Development (without Docker)

```bash
# 1. Create and activate virtual environment
python -m venv .venv
source .venv/bin/activate        # Unix/macOS
.\.venv\Scripts\Activate.ps1     # Windows PowerShell

# 2. Install dependencies
pip install -r backend/requirements.txt

# 3. Copy and fill in environment variables
cp .env.example .env
# Edit .env with your values

# 4. Start the backend
uvicorn backend.src.main:app --reload --port 8000

# 5. Serve the frontend (any static server)
npx serve frontend -p 3000
```

---

## Docker (Local Development)

```bash
# Build and start all services
docker-compose up --build

# Services will be available at:
# - Backend API: http://localhost:8000
# - Frontend:    http://localhost:3000
# - PostgreSQL:  localhost:5432
# - Redis:       localhost:6379
```

See [docker-compose.yml](../docker-compose.yml) for full configuration.

---

## Production Deployment

### 1. Build Docker images

```bash
docker build -t agents-manager-backend:latest ./backend
docker build -t agents-manager-frontend:latest ./frontend
```

### 2. Push to registry

```bash
docker tag agents-manager-backend:latest registry.example.com/agents-manager-backend:latest
docker push registry.example.com/agents-manager-backend:latest
```

### 3. Deploy

Use your platform's standard container deployment (AWS ECS, GCP Cloud Run, Kubernetes, etc.).

**Minimum resources**:
- Backend: 512 MB RAM, 0.5 vCPU (scale horizontally)
- PostgreSQL: 1 GB RAM, 10 GB disk
- Redis: 256 MB RAM

### 4. Run migrations in production

```bash
docker run --env-file .env agents-manager-backend:latest alembic upgrade head
```

---

## Health Check

```
GET /api/health
```

Returns `200 OK` with `{ "status": "healthy" }` when the service is up.

---

## Backups

- PostgreSQL: enable automated daily backups. Keep 30-day retention.
- Agent files (`AGENT_FILES_DIR`): mount a persistent volume and snapshot regularly.
