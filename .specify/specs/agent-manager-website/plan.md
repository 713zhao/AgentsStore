# Implementation Plan: VS Code Agent Manager Website

**Branch**: `001-agent-manager-website` | **Date**: 2026-04-25  
**Spec**: [requirements.md](requirements.md) | **Design**: [design.md](design.md) | **Tasks**: [tasks.md](tasks.md)

---

## Summary

Full-stack web application enabling VS Code developers to discover, install, and manage community-created agents. Python FastAPI backend with PostgreSQL database, vanilla JavaScript frontend (no build step), LLM-powered auto-documentation, semantic versioning, and multi-platform installation support.

**MVP Scope**: Authentication, agent discovery, installation, basic management (P1 = 63 tasks)  
**Timeline**: 4-6 weeks for MVP, 2-3 weeks for P2 enhancements  
**Team Size**: 2-3 developers (1 backend, 1 frontend, 1 QA/shared)

---

## Technical Context

**Language/Version**: Python 3.12 (backend), vanilla JavaScript (frontend)  
**Backend Framework**: FastAPI (async, modern, performant)  
**Frontend**: HTML5 + vanilla JS + CSS (no npm/build step required for MVP)  
**Database**: PostgreSQL 15+ (relational, migrations via Alembic)  
**File Storage**: Server filesystem (images/agent-files/) with database references  
**Authentication**: JWT tokens + email/password + optional OAuth2 GitHub  
**External APIs**: OpenAI GPT-4 (agent analysis), SendGrid (email), Redis (rate limiting)  
**Testing**: pytest (backend unit/integration), curl/fetch (API tests), vanilla JS tests (Vitest later)  
**Target Platform**: Web (browser) + CLI integration  
**Performance Budget**: <2s home page load, <30s installations, 99.5% uptime  

---

## Constitution Check

**✓ PASS**: Multi-layer testing discipline (unit, integration, feature tests)  
**✓ PASS**: Python backend with async patterns (FastAPI/asyncio)  
**✓ PASS**: Database-first design (PostgreSQL schema, migrations)  
**✓ PASS**: Version management (semantic versioning 1.0.0 format)  
**✓ PASS**: Comprehensive test gates before deployment  

---

## Project Structure

### Backend Structure

```
backend/
├── src/
│   ├── __init__.py
│   ├── main.py                  # FastAPI app entry point
│   ├── config.py                # Environment configuration
│   ├── database.py              # PostgreSQL connection + ORM setup
│   ├── cache.py                 # Redis connection for rate limiting
│   │
│   ├── models/                  # SQLAlchemy ORM models
│   │   ├── __init__.py
│   │   ├── user.py
│   │   ├── agent.py
│   │   ├── agent_version.py
│   │   └── installation.py
│   │
│   ├── schemas/                 # Pydantic request/response models
│   │   ├── __init__.py
│   │   ├── auth.py
│   │   ├── agent.py
│   │   └── user.py
│   │
│   ├── api/                     # API route handlers
│   │   ├── __init__.py
│   │   ├── routes/
│   │   │   ├── __init__.py
│   │   │   ├── auth.py          # /api/auth/* endpoints
│   │   │   ├── agents.py        # /api/agents/* endpoints
│   │   │   ├── installation.py  # /api/install/* endpoints
│   │   │   └── users.py         # /api/users/* endpoints
│   │   └── dependencies.py      # Shared dependencies (auth middleware, etc.)
│   │
│   ├── services/                # Business logic layer
│   │   ├── __init__.py
│   │   ├── auth_service.py      # Authentication logic
│   │   ├── agent_service.py     # Agent CRUD + search/filter
│   │   ├── installation_service.py
│   │   ├── versioning_service.py
│   │   ├── llm_service.py       # OpenAI GPT-4 integration
│   │   ├── email_service.py     # SendGrid integration
│   │   ├── rate_limiter.py      # Token bucket via Redis
│   │   └── file_processor.py    # File upload/validation
│   │
│   ├── middleware/              # FastAPI middleware
│   │   ├── __init__.py
│   │   ├── auth.py              # JWT verification
│   │   ├── rate_limit.py        # Rate limiting enforcement
│   │   ├── error_handler.py     # Global error handling
│   │   └── cors.py
│   │
│   ├── security/                # Security utilities
│   │   ├── __init__.py
│   │   ├── password.py          # bcrypt hashing
│   │   └── jwt_handler.py       # JWT token generation/validation
│   │
│   ├── external/                # External service clients
│   │   ├── __init__.py
│   │   ├── openai_client.py
│   │   └── sendgrid_client.py
│   │
│   ├── logging_config.py        # Structured logging
│   └── utils.py                 # Shared utilities
│
├── migrations/                  # Alembic database migrations
│   ├── versions/
│   │   └── 001_create_schema.sql
│   └── env.py
│
├── scripts/                     # Installation templates
│   ├── install-global.ps1       # Windows PowerShell (global)
│   ├── install-project.ps1      # Windows PowerShell (project)
│   ├── install-global.sh        # Linux/macOS Bash (global)
│   └── install-project.sh       # Linux/macOS Bash (project)
│
├── tests/
│   ├── unit/
│   │   ├── test_password.py
│   │   ├── test_jwt.py
│   │   ├── test_versioning.py
│   │   └── test_llm_parsing.py
│   ├── integration/
│   │   ├── test_auth.py
│   │   ├── test_agents.py
│   │   └── test_installation.py
│   └── conftest.py              # pytest fixtures
│
├── requirements.txt             # Python dependencies
├── .env.example                 # Environment variables template
└── Dockerfile                   # Docker container
```

### Frontend Structure

```
frontend/
├── index.html                   # Entry point (redirects to /home)
├── pages/
│   ├── login.html               # Authentication page
│   ├── home.html                # Agent discovery (main UI)
│   ├── agent-detail.html        # Agent information + versions
│   └── manager.html             # Maintainer dashboard
├── components/
│   ├── nav.html                 # Navigation bar
│   ├── install-modal.html       # Installation scope selector
│   ├── upload-form.html         # File upload interface
│   ├── edit-dialog.html         # LLM content editor
│   └── share-dialog.html        # Email compose
├── js/
│   ├── app.js                   # Main initialization
│   ├── api.js                   # Fetch wrapper
│   ├── auth.js                  # Session management
│   ├── search.js                # Search with debounce
│   ├── filters.js               # Category/sort filters
│   ├── agent-cards.js           # Card rendering
│   ├── pagination.js            # Pagination controls
│   ├── agent-detail.js          # Detail page logic
│   ├── install.js               # Installation workflow
│   ├── upload.js                # File upload handler
│   ├── like-button.js           # Favorites interaction
│   ├── share.js                 # Email share workflow
│   ├── version-history.js       # Version display
│   └── utils.js                 # Shared utilities
└── styles.css                   # Global styles
```

---

## Execution Guide: Phases & Task Breakdown

### Quick Reference

| Phase | Tasks | Duration | Story | Status |
|-------|-------|----------|-------|--------|
| **Research** | T-R01 to T-R04 | 1 day | Setup | Foundation |
| **Phase 1** | T001-T010 | 1 day | Setup | Infrastructure |
| **Phase 2** | T011-T022 | 2 days | Foundation | Blocking (MVP prep) |
| **Phase 3** | T023-T036 | 2 days | US1: Auth | P1 MVP |
| **Phase 4** | T037-T050 | 3 days | US2: Browse | P1 MVP |
| **Phase 5** | T051-T063 | 2 days | US3: Install | P1 MVP ✅ **Go-live** |
| **Phase 6** | T064-T078 | 4 days | US4: Management | P2 Enhancement |
| **Phase 7** | T079-T085 | 2 days | US5: Versioning | P2 Enhancement |
| **Phase 8** | T086-T094 | 2 days | Features | P2 Stretch |
| **Phase 9** | T095-T102 | 3 days | Testing | Quality Gate |
| **Phase 10** | T103-T109 | 2 days | Ops | Release prep |
| **TOTAL** | 109 tasks | 24 days | All | Complete |

**MVP Exit Point**: After Phase 5 (61 task implementations)  
**Estimated Delivery**: 13 days for MVP on 2-dev team

---

## Phase 0: Environment Setup (Day 1)

### Tasks: T-R01 to T-R04

Research tasks establish constraints and decisions:

```
T-R01: Research OpenAI GPT-4 API rate limits and cost structure
       → Determines LLM cost budgeting (~$50-100/month)
       
T-R02: Research SendGrid's free tier limits and bounce handling
       → Confirms 100 emails/day limit acceptable
       
T-R03: Research Redis token bucket algorithm best practices
       → Lock-free implementations for high concurrency
       
T-R04: Research PostgreSQL UUID generation
       → Native UUID vs application-generated comparison
```

**Outcomes**:
- Decision on exact LLM cost budgeting
- Email service SLA documentation
- Rate limiting algorithm finalized
- Database generation strategy documented

---

## Phase 1: Foundation & Infrastructure (Days 2-4)

**Goal**: Complete setup so all user stories can be worked independently  
**Duration**: 3 days  
**Tasks**: T001-T010 (10 infrastructure tasks)
**Deliverables**: Runnable backend + database + frontend skeleton

### Task Checklist

**Backend Setup**:
```
- [ ] T001 Create project directory structure: backend/, frontend/, docs/, scripts/
- [ ] T002 Initialize Python FastAPI + dependencies (fastapi, sqlalchemy, psycopg2, pydantic)
- [ ] T003 [P] Configure PostgreSQL connection + session factory
- [ ] T004 [P] Setup Redis connection for rate limiting/sessions
- [ ] T005 [P] Setup environment config: .env.example, backend/config.py
- [ ] T006 [P] Create requirements.txt with all Python dependencies
- [ ] T008 [P] Setup logging infrastructure (structured logging)
- [ ] T009 [P] Setup OpenAI client (GPT-4 + GPT-3.5 fallback)
- [ ] T010 [P] Setup SendGrid client (API key, retry policy)
```

**Frontend Setup**:
```
- [ ] T007 Initialize frontend: index.html, styles.css, app.js, components/pages/js/ folders
```

**Definition of Done**:
✅ `python -m pytest tests/` runs (no tests yet, just infra)  
✅ `python -m uvicorn src.main:app --reload` starts on localhost:8000  
✅ PostgreSQL schema ready for migrations  
✅ Frontend loads at http://localhost:8000

---

## Phase 2: Foundation & Core Infrastructure (Days 4-5)

**Goal**: Complete setup so all user stories can be worked independently  
**Duration**: 2 days  
**Tasks**: T011-T022 (12 tasks: foundational prerequisites)
**Deliverables**: Database schema + ORM models + middleware + file validation ready

### Task Checklist

**Database Setup** (3 tasks):
```
- [ ] T011 [P] Create database schema in migrations/001_create_schema.sql (users, agents, versions, interactions, installations, sessions)
- [ ] T012 [P] Create Pydantic models in backend/src/schemas/ (request/response validation)
- [ ] T014 [P] Setup SQLAlchemy ORM models in backend/src/models/ (User, Agent, Version, Interaction, Installation)
```

**Security & Middleware** (5 tasks):
```
- [ ] T013 [P] JWT token generation/validation in backend/src/security/jwt_handler.py
- [ ] T015 [P] Error handling middleware in backend/src/middleware/error_handler.py
- [ ] T016 [P] CORS middleware in backend/src/middleware/cors.py
- [ ] T018 [P] Password hashing (bcrypt) in backend/src/security/password.py
- [ ] T035 [P] JWT verification middleware in backend/src/middleware/auth.py
```

**Core Services** (4 tasks):
```
- [ ] T017 [P] Base API router structure in backend/src/api/routes/__init__.py
- [ ] T019 [P] Session management in backend/src/services/session_service.py
- [ ] T020 [P] Rate limiting service (token bucket) in backend/src/services/rate_limiter.py
- [ ] T021 [P] Rate limit middleware in backend/src/middleware/rate_limit.py
- [ ] T022 [P] File validation service (5MB/15MB limits) in backend/src/services/file_validator.py
```

**Definition of Done**:
✅ All core services can be imported without errors  
✅ Rate limiter initializes Redis connection  
✅ JWT tokens generate and validate  
✅ Database schema ready for migrations  
✅ Middleware chain working (error handling, CORS, auth, rate limit)  
✅ File validator enforces size limits

**Checkpoint**: CRITICAL FOUNDATION - No user story work can begin until Phase 2 is 100% complete

---

## Phase 3: User Story 1 - Authentication (Days 6-7)

**Goal**: Users can register, login, maintain sessions, logout  
**Duration**: 2 days  
**Tasks**: T023-T036 (14 tasks)
**Frontend**: Login page works  
**Backend**: Auth endpoints complete

### Task Checklist

**Tests** (5 tasks):
```
- [ ] T023 [Unit] Test password hashing in tests/unit/test_password.py
- [ ] T024 [Unit] Test JWT token generation/validation in tests/unit/test_jwt.py
- [ ] T025 [Integration] Test registration flow in tests/integration/test_auth_register.py
- [ ] T026 [Integration] Test login flow in tests/integration/test_auth_login.py
- [ ] T027 [Integration] Test logout flow in tests/integration/test_auth_logout.py
```

**Backend Implementation** (4 tasks):
```
- [ ] T028 [P] Implement POST /api/auth/register endpoint
- [ ] T029 [P] Implement POST /api/auth/login endpoint  
- [ ] T030 [US1] Implement POST /api/auth/logout endpoint
- [ ] T031 [P] Implement POST /api/auth/refresh endpoint (token refresh)
- [ ] T035 [P] Add JWT middleware for protected routes
```

**Frontend Implementation** (5 tasks):
```
- [ ] T032 [P] Create login.html form (email, password, remember-me)
- [ ] T033 [P] Implement auth.js handler (form submission, token storage)
- [ ] T034 [US1] Implement logout function (clear session, redirect)
- [ ] T036 [US1] Add session timeout check (24-hour warning, auto-logout)
```

**Definition of Done**:
✅ POST /api/auth/register returns JWT token  
✅ POST /api/auth/login validates credentials  
✅ Auth middleware protects endpoints  
✅ User enters email/password → redirected to home  
✅ Token persists across page refresh

---

## Phase 4: User Story 2 - Agent Discovery (Days 8-10)

**Goal**: Users can browse, search, filter, paginate agents  
**Duration**: 3 days  
**Tasks**: T037-T050 (14 tasks: 4 tests + 10 implementation)
**Frontend**: Home page shows agent grid  
**Backend**: Agent endpoints functional

### Task Checklist

**Tests** (4 tasks):
```
- [ ] T037 [Unit] Test agent search logic (keyword matching, pagination)
- [ ] T038 [Unit] Test agent filtering (category, author, status)
- [ ] T039 [Integration] Test GET /api/agents endpoint (pagination + search/filters)
- [ ] T040 [Integration] Test GET /api/agents/{agent_id} endpoint (full data + versions)
```

**Backend Implementation** (3 tasks):
```
- [ ] T041 [P] Create Agent service (search, filter, sort, paginate)
- [ ] T042 [P] Implement GET /api/agents endpoint (paginated list with search/filter)
- [ ] T043 [P] Implement GET /api/agents/{agent_id} endpoint (full agent + versions)
```

**Frontend Implementation** (7 tasks):
```
- [ ] T044 [P] Create home.html layout (header, search bar, filters, grid)
- [ ] T045 [P] Implement search functionality (debounce, API call, UI update)
- [ ] T046 [P] Implement filter/sort UI (category dropdown, sort options)
- [ ] T047 [US2] Implement agent card rendering (name, desc, author, likes)
- [ ] T048 [US2] Implement pagination controls (prev, next, page numbers)
- [ ] T049 [P] Create agent-detail.html layout (description, manual, versions)
- [ ] T050 [US2] Implement agent detail loading (fetch data, display manual, history)
```

**Definition of Done**:
✅ Home page loads with agent grid  
✅ Search for "auth" returns matching agents  
✅ Category filter works  
✅ Sort by popularity/newest works  
✅ Clicking agent shows detail page with manual

```
Task Sequence:
1. Create agent-detail.html (T043, T049)
2. Implement detail page logic (T050)
3. Display version history
```

**Definition of Done**:
- Clicking agent card opens detail page
- Full description and manual displayed
- Version dropdown shows all versions

**Checkpoint**: Users can discover and view agents

---

## Phase 5: User Story 3 - Installation (Days 11-12)

**Goal**: Users can install agents globally or per-project  
**Duration**: 2 days (Tasks T051-T063)  
**Frontend**: Install modal + script download  
**Backend**: Installation endpoints

### Task Checklist

**Tests** (3 tasks):
```
- [ ] T051 [Unit] Script generation (Win/Linux/macOS)
- [ ] T052 [Integration] POST /api/agents/{id}/install
- [ ] T053 [Integration] GET /api/agents/{id}/install/{id}
```

**Backend** (6 tasks):
```
- [ ] T054 [P] InstallationService
- [ ] T055 [P] Windows PowerShell templates
- [ ] T056 [P] Bash templates
- [ ] T057 [P] POST install endpoint
- [ ] T058 [P] GET status endpoint
- [ ] T059 [US3] History tracking
```

**Frontend** (4 tasks):
```
- [ ] T060 [P] Install modal
- [ ] T061 [P] Modal interaction
- [ ] T062 [US3] Download
- [ ] T063 [US3] Polling
```

**Definition of Done**:
- POST /api/agents/{id}/install returns .ps1 or .sh script URL
- Script contains agent download logic
- Installation history recorded in DB

### Day 2: Frontend Installation

```
Task Sequence:
1. Create install-modal.html (T060)
2. Implement modal handler (T061)
3. Implement script download (T062)
4. Implement status polling (T063)
```

**Definition of Done**:
✅ Modal appears on Install click  
✅ User selects scope  
✅ Script downloads with instructions  
✅ Status polls every 2 seconds

**Checkpoint**: MVP COMPLETE

---

## Phase 6: User Story 4 - Agent Management (Days 13-16)

**Goal**: Maintainers can create/edit/delete agents with LLM auto-docs  
**Duration**: 4 days  
**Tasks**: T064-T078 (15 tasks: 2 tests + 13 implementation)  
**Frontend**: Manager dashboard + upload form  
**Backend**: Agent CRUD + LLM

### Task Checklist

**Tests** (2 tasks):
```
- [ ] T064 [Unit] LLM response parsing (description/manual)
- [ ] T065 [Unit] File validation (5MB/15MB limits)
```

**Backend** (8 tasks):
```
- [ ] T066 [Integration] POST /api/agents (files + LLM)
- [ ] T067 [Integration] PUT /api/agents/{id} (new version)
- [ ] T068 [P] LLM service (GPT-4 + fallback + retry)
- [ ] T069 [P] File processor (extract markdown, validate)
- [ ] T070 [P] POST /api/agents endpoint (upload, validate, analyze)
- [ ] T071 [US4] Publish logic (draft→active, SendGrid email)
- [ ] T072 [US4] PUT /api/agents/{id} endpoint (new files, version)
- [ ] T073 [P] DELETE /api/agents/{id} endpoint (soft-delete)
```

**Frontend** (6 tasks):
```
- [ ] T074 [P] Manager.html (create new, list agents, actions)
- [ ] T075 [P] Upload form (drag-drop agent.md, skills.md, tools)
- [ ] T076 [US4] Upload handler (validation, multipart, progress)
- [ ] T077 [US4] Agent list (display with edit/delete/share)
- [ ] T078 [US4] Edit dialog (preview LLM content, edit/approve)
```

**Definition of Done**:
✅ Upload files → LLM analyzes → auto-description  
✅ Auto-publish to home page  
✅ Version tracking works  
✅ Manager page shows user's agents  
✅ Drag-drop upload with instant validation

**Checkpoint**: Agents can be created and managed

---

## Phase 7: User Story 5 - Version Management (Days 17-18)

**Goal**: Track versions, enable rollback  
**Duration**: 2 days  
**Tasks**: T079-T085 (7 tasks: 2 tests + 5 implementation)  
**Frontend**: Version UI  
**Backend**: Versioning logic

### Task Checklist

**Tests** (2 tasks):
```
- [ ] T079 [Unit] Semantic versioning (v1.0.0 → v1.0.1, v1.1.0, v2.0.0)
- [ ] T080 [Integration] Rollback flow (old version activated)
```

**Backend** (3 tasks):
```
- [ ] T081 [P] VersioningService (version calc, rollback)
- [ ] T082 [P] GET /api/agents/{id}/versions (all versions)
- [ ] T083 [US5] POST /api/agents/{id}/version/{v}/rollback (activate old)
```

**Frontend** (2 tasks):
```
- [ ] T084 [P] Version dropdown on detail page (select version)
- [ ] T085 [US5] Version history table (dates, rollback button)
```

**Definition of Done**:
✅ New uploads auto-increment version  
✅ Version history queryable  
✅ Rollback sets previous as active

---

## Phase 8: Additional Features (Days 19-20)

**Goal**: Favorites and sharing  
**Duration**: 2 days  
**Tasks**: T086-T094 (9 tasks)

### Task Checklist

**Favorites** (3 tasks):
```
- [ ] T086 [P] Implement POST /api/agents/{id}/like endpoint (toggle)
- [ ] T087 [P] GET /api/users/me/favorites endpoint (user's favorites)
- [ ] T088 [US2] Like button in agent-detail.js (toggle favorite)
```

**Email Sharing** (3 tasks):
```
- [ ] T089 [P] EmailService (SendGrid integration)
- [ ] T090 [P] POST /api/agents/{id}/share endpoint (send email)
- [ ] T091 [US4] Share dialog.html (email input, message)
```

**Additional** (3 tasks):
```
- [ ] T092 [US4] Share handler in share.js (call endpoint)
- [ ] T093 Moderation service (flag agents)
- [ ] T094 Admin panel (approve/remove flagged)
```

**Definition of Done**:
✅ Heart button toggles favorite  
✅ Like count increments  
✅ Share dialog sends email

---

## Phase 9: Testing & Quality Assurance (Days 21-23)

**Duration**: 3 days  
**Tasks**: T095-T102 (8 tasks)

### Task Checklist

**E2E Tests** (3 tasks):
```
- [ ] T095 [Feature] User journey (register → browse → install)
- [ ] T096 [Feature] Maintainer (login → create → upload → publish)
- [ ] T097 [Feature] Version workflow (v1.0.0 → v1.0.1 → rollback)
```

**Performance Tests** (2 tasks):
```
- [ ] T098 [P] Load test (1000+ agents, target <2s)
- [ ] T099 [P] Concurrent test (1000 concurrent users)
```

**UI/UX Tests** (3 tasks):
```
- [ ] T100 [P] Responsive design (mobile/tablet/desktop)
- [ ] T101 [P] Form validation (empty, invalid email, weak password)
- [ ] T102 [P] Accessibility (keyboard nav, screen reader, ARIA)
```

**Definition of Done**:
✅ 80%+ code coverage  
✅ Home page <2s load  
✅ All flows work E2E

---

## Phase 10: Documentation & Deployment (Days 24-25)

**Duration**: 2 days  
**Tasks**: T103-T109 (7 tasks)

### Task Checklist

**Documentation** (4 tasks):
```
- [ ] T103 [P] API documentation (all endpoints + examples)
- [ ] T104 [P] User guide (create agents, install, manage)
- [ ] T105 [P] Deployment guide (DB, env vars, Docker)
- [ ] T106 [P] Development guide (setup, tests, contributing)
```

**Deployment** (3 tasks):
```
- [ ] T107 Docker containers (backend, frontend, docker-compose)
- [ ] T108 CI/CD GitHub Actions (test on PR)
- [ ] T109 Deployment workflow (build, test, deploy to prod)
```

**Definition of Done**:
✅ API docs complete  
✅ Deployment guide ready  
✅ CI/CD pipeline working

---

## Risk Assessment & Mitigation

### High Risk

| Risk | Probability | Impact | Mitigation |
|------|-------------|--------|-----------|
| OpenAI API rate limits | Medium | High | Implement queue + retry; budget testing |
| PostgreSQL migration failures | Low | High | Test migrations in staging first |
| Vanilla JS state management complexity | Medium | Medium | Keep state simple; use module pattern |
| File upload security | Medium | High | Validate server-side; scan for malicious content |

### Mitigation Strategy

1. **Budget $100 for LLM testing** before full rollout
2. **Use Docker locally** to match production DB
3. **Keep frontend state simple** (avoid Redux-like complexity)
4. **Scan uploaded files** for shell scripts/binaries

---

## Success Criteria

### MVP Release (Phase 1-5)

✅ Users can register and log in  
✅ Home page loads in <2 seconds  
✅ Agent installation script works on Windows/Linux/macOS  
✅ Maintainers can create agents with LLM auto-description  
✅ All tests pass (80%+ coverage)  
✅ Deployable to production  

### Post-MVP Enhancements (Phase 6-7)

✅ Version management with rollback  
✅ Agent sharing via email  
✅ Favorite agents storage  
✅ Moderation dashboard  

---

## Resource Requirements

### Team

- **1 Backend Developer** (Python/FastAPI) - Full time
- **1 Frontend Developer** (Vanilla JS) - Full time
- **1 DevOps/QA** (Testing, Docker, CI/CD) - Shared (50%)

### Infrastructure

- PostgreSQL 15+ (local or managed)
- Redis (local or managed)
- OpenAI API account ($50-100 monthly for testing)
- SendGrid account (free tier: 100 emails/day)
- GitHub for CI/CD

### External Services (Monthly Cost)

| Service | Tier | Cost | Notes |
|---------|------|------|-------|
| OpenAI GPT-4 | Usage-based | ~$50-100 | ~1000-2000 agent analyses |
| SendGrid | Free | $0 | 100 emails/day included |
| Database | Managed | $10-50 | PostgreSQL on Heroku/Railway/DigitalOcean |
| Redis | Managed | $5-15 | Rate limiting + sessions |
| **Total** | | **$65-165** | Scales with usage |

---

## Deployment Architecture

```
┌─────────────┐
│   GitHub    │ (Source code + CI/CD)
└──────┬──────┘
       │
       ▼
┌─────────────────────────┐
│  GitHub Actions CI/CD   │ (Test, build, deploy)
└──────┬──────────────────┘
       │
       ▼
┌──────────────────────────────────────┐
│    Production Environment            │
├──────────────────────────────────────┤
│  ┌────────────────────────────────┐  │
│  │  FastAPI Backend (Uvicorn)     │  │
│  │  - 2-3 replicas (auto-scale)   │  │
│  │  - Nginx reverse proxy         │  │
│  └────────────────────────────────┘  │
│           ▼                           │
│  ┌────────────────────────────────┐  │
│  │   PostgreSQL Database          │  │
│  │   - Primary + failover replica │  │
│  │   - Daily automated backups    │  │
│  └────────────────────────────────┘  │
│           ▼                           │
│  ┌────────────────────────────────┐  │
│  │   Redis Cache                  │  │
│  │   - Rate limiting              │  │
│  │   - Session storage            │  │
│  └────────────────────────────────┘  │
│           ▼                           │
│  ┌────────────────────────────────┐  │
│  │   File Storage (Server FS)     │  │
│  │   - /data/agent-files/         │  │
│  │   - Daily backups to S3        │  │
│  └────────────────────────────────┘  │
└──────────────────────────────────────┘
       │
       ├─► OpenAI API (external)
       ├─► SendGrid API (external)
       └─► Monitoring (DataDog/NewRelic)
```

---

## Next Steps

1. **Approve implementation plan**
2. **Set up local development environment** (Python venv, PostgreSQL, Redis)
3. **Begin Phase 1 tasks** (T001-T022)
4. **Daily standups** to track progress
5. **Weekly demo** to stakeholders

---

**Status**: Implementation Plan Complete | Ready for execution  
**Estimated Duration**: 24 days for MVP + P2 enhancements  
**Go/No-Go Decision**: Proceed with Phase 1