# Tasks: VS Code Agent Manager Website

**Input**: Design and Requirements from `/specs/agent-manager-website/`  
**Scope**: Full-stack web application (Python backend + HTML/JS frontend)  
**Organization**: Tasks grouped by User Story (P1 core features, P2 enhancements)

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Project initialization and basic structure

- [X] T001 Create project directory structure: `backend/`, `frontend/`, `docs/`, `scripts/`
- [X] T002 Initialize Python FastAPI project with dependencies (fastapi, sqlalchemy, psycopg2, pydantic, openai, sendgrid, redis)
- [X] T003 [P] Configure database: Create PostgreSQL connection pool and session factory in `backend/src/database.py`
- [X] T004 [P] Setup Redis connection in `backend/src/cache.py` for rate limiting and sessions
- [X] T005 [P] Setup environment configuration: Create `.env.example` and `backend/config.py` (database URL, JWT secret, LLM API key, SendGrid API key, Redis URL)
- [X] T006 [P] Create project requirements: `backend/requirements.txt` with all Python dependencies (fastapi, sqlalchemy, psycopg2, pydantic, openai, sendgrid, redis, bcrypt, pyjwt)
- [X] T007 Initialize frontend structure: Create `frontend/index.html`, `frontend/styles.css`, `frontend/app.js`, `frontend/components/`, `frontend/pages/`, `frontend/js/`
- [X] T008 [P] Setup logging infrastructure: Create `backend/src/logging_config.py` with structured logging
- [X] T009 [P] Setup OpenAI client configuration in `backend/src/external/openai_client.py` (GPT-4 with fallback to GPT-3.5)
- [X] T010 [P] Setup SendGrid client configuration in `backend/src/external/sendgrid_client.py` (API key, from address, retry policy)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Core infrastructure that MUST be complete before ANY user story can be implemented

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

- [X] T011 Create database schema: Implement all tables from design in `backend/migrations/001_create_schema.sql` (users, agents, agent_versions, user_agent_interactions, installation_history, sessions)
- [X] T012 [P] Create Pydantic models for request/response validation in `backend/src/schemas/`
- [X] T013 [P] Implement JWT token generation and validation in `backend/src/security/jwt_handler.py`
- [X] T014 [P] Setup SQLAlchemy ORM models in `backend/src/models/` (User, Agent, AgentVersion, UserInteraction, Installation, Session)
- [X] T015 [P] Implement error handling middleware in `backend/src/middleware/error_handler.py` (standardized error responses)
- [X] T016 [P] Setup CORS middleware in `backend/src/middleware/cors.py`
- [X] T017 Create base API router structure in `backend/src/api/routes/__init__.py` (blueprint for all endpoints)
- [X] T018 [P] Implement password hashing utilities (bcrypt) in `backend/src/security/password.py`
- [X] T019 [P] Create user session management in `backend/src/services/session_service.py` (create, validate, revoke sessions)
- [X] T020 [P] Implement rate limiting service in `backend/src/services/rate_limiter.py` (token bucket algorithm using Redis)
- [X] T021 [P] Create rate limiting middleware in `backend/src/middleware/rate_limit.py` (decorate routes, enforce limits per operation)
- [X] T022 [P] Create file validation service in `backend/src/services/file_validator.py` (size checks: 5MB individual, 15MB total; malicious code scanning)

**Checkpoint**: Foundation complete - user story implementation can now begin

---

## Phase 3: User Story 1 - User Authentication (Priority: P1) 🎯 MVP

**Goal**: Users can register, log in, maintain sessions, and log out securely

**Independent Test**: User can create account, log in multiple times with different tabs, session persists across refreshes, logout clears session

### Tests for US1

- [X] T023 [Unit] Test password hashing in `tests/unit/test_password.py`: verify bcrypt rounds and hash validation
- [X] T024 [Unit] Test JWT token generation/validation in `tests/unit/test_jwt.py`: valid token, expired token, tampered token
- [X] T025 [Integration] Test registration flow in `tests/integration/test_auth_register.py`: endpoint returns user_id and token, user stored in DB
- [X] T026 [Integration] Test login flow in `tests/integration/test_auth_login.py`: valid/invalid credentials, session created
- [X] T027 [Integration] Test logout flow in `tests/integration/test_auth_logout.py`: session revoked and removed from DB

### Implementation for US1

- [X] T028 [P] Implement `POST /api/auth/register` endpoint in `backend/src/api/routes/auth.py` (email + password validation, user creation)
- [X] T029 [P] Implement `POST /api/auth/login` endpoint in `backend/src/api/routes/auth.py` (credential validation, JWT token generation)
- [X] T030 [US1] Implement `POST /api/auth/logout` endpoint in `backend/src/api/routes/auth.py` (session invalidation)
- [X] T031 [P] Implement `POST /api/auth/refresh` endpoint for token refresh
- [X] T032 [P] Create login form in `frontend/pages/login.html` (email, password, remember-me checkbox, submit button)
- [X] T033 [P] Implement login JavaScript handler in `frontend/js/auth.js` (form submission, token storage in localStorage, redirect to home)
- [X] T034 [US1] Implement logout function in `frontend/js/auth.js` (clear localStorage, redirect to login)
- [X] T035 [P] Add JWT middleware in `backend/src/middleware/auth.py` (verify token on protected routes)
- [X] T036 [US1] Add session timeout check in `frontend/js/auth.js` (24-hour warning, auto-logout)

**Checkpoint**: Authentication complete - users can register and log in with persistent sessions

---

## Phase 4: User Story 2 - Browse Agent Directory (Priority: P1) 🎯 MVP

**Goal**: Users see a searchable home page with agent list, can filter/sort agents, and view agent details

**Independent Test**: Home page loads with list of 50+ agents, search for "auth" returns matching agents, clicking agent shows detail page with manual

### Tests for US2

- [X] T037 [Unit] Test agent search logic in `tests/unit/test_search.py`: keyword matching, pagination
- [X] T038 [Unit] Test agent filtering in `tests/unit/test_filters.py`: category, author, installation status
- [X] T039 [Integration] Test `GET /api/agents` endpoint in `tests/integration/test_agents_list.py`: returns paginated agents, search works, filters work
- [X] T040 [Integration] Test `GET /api/agents/{agent_id}` endpoint in `tests/integration/test_agent_detail.py`: returns full agent data + version history

### Implementation for US2

- [X] T041 [P] Create Agent repository/service in `backend/src/services/agent_service.py` (search, filter, sort, paginate)
- [X] T042 [P] Implement `GET /api/agents` endpoint in `backend/src/api/routes/agents.py` (returns paginated list with search/filter)
- [X] T043 [P] Implement `GET /api/agents/{agent_id}` endpoint in `backend/src/api/routes/agents.py` (returns full agent + versions)
- [X] T044 [P] Create home page layout in `frontend/pages/home.html` (header, search bar, filters, agent grid)
- [X] T045 [P] Implement search functionality in `frontend/js/search.js` (debounce, call API, update UI)
- [X] T046 [P] Implement filter/sort UI in `frontend/js/filters.js` (category dropdown, sort by popularity/newest)
- [X] T047 [US2] Implement agent card rendering in `frontend/js/agent-cards.js` (name, description, author, like count, buttons)
- [X] T048 [US2] Implement pagination controls in `frontend/js/pagination.js` (previous, next, page numbers)
- [X] T049 [P] Create agent detail page layout in `frontend/pages/agent-detail.html` (full description, manual, version dropdown)
- [X] T050 [US2] Implement agent detail loading and rendering in `frontend/js/agent-detail.js` (fetch agent data, display manual, version history)

**Checkpoint**: Home page functional - users can browse and discover agents

---

## Phase 5: User Story 3 - Agent Installation (Priority: P1) 🎯 MVP

**Goal**: Users can install agents globally or per-project using platform-specific scripts

**Independent Test**: User clicks Install, selects scope, receives download link for `.ps1` (Windows) or `.sh` (Linux/macOS), executes script, agent appears in VS Code

### Tests for US3

- [X] T051 [Unit] Test installation script generation in `tests/unit/test_install_scripts.py`: correct paths for Windows/Linux/macOS
- [X] T052 [Integration] Test `POST /api/agents/{agent_id}/install` endpoint in `tests/integration/test_install.py`: returns script URL and installation_id
- [X] T053 [Integration] Test `GET /api/agents/{agent_id}/install/{installation_id}` endpoint in `tests/integration/test_install_status.py`: polls status correctly

### Implementation for US3

- [X] T054 [P] Create InstallationService in `backend/src/services/installation_service.py` (generate scripts, track status, client-reported completion)
- [X] T055 [P] Create Windows PowerShell install script generators as inline builders in `InstallationService`: `build_global_ps1_script()` and `build_project_ps1_script()` (global → `%USERPROFILE%\AppData\Roaming\Code\User\prompts\`; project → `.github/agents/`)
- [X] T056 [P] Create Linux/macOS Bash script generators as inline builders in `InstallationService`: `build_global_sh_script()` and `build_project_sh_script()` (global → `$HOME/.vscode/agents/`; project → `.github/agents/`; both use `#!/usr/bin/env bash` shebang)
- [X] T057 [P] Implement `POST /api/agents/{agent_id}/install` endpoint in `backend/src/api/routes/installation.py` (accepts `scope` param, returns `installation_id` + `script_url`; OS/platform selection left to client via future `?platform=` param)
- [X] T058 [P] Implement `GET /api/agents/{agent_id}/install/{installation_id}` endpoint (return installation status/progress)
- [X] T059 [US3] Add installation history tracking to database via InstallationService (records `InstallationHistory` row on create; `update_installation_status()` transitions pending→success/failed via `PATCH /api/agents/{id}/install/{install_id}`)
- [X] T060 [P] Create install modal in `frontend/components/install-modal.html` (radio buttons for global/project scope)
- [X] T061 [P] Implement install modal interaction in `frontend/js/install-modal.js` (show modal on Install button click, handle scope selection, calls `reportCompletion` after script download)
- [X] T062 [US3] Implement script download handler in `frontend/js/install.js` (`triggerInstall()` + `reportCompletion()` — client calls PATCH after local script execution)
- [X] T063 [US3] Implement installation status polling in `frontend/js/install-status.js` (poll API every 2 seconds until status ≠ pending, max 60 polls / 2 min)
- [X] T063a [US3] Add `PATCH /api/agents/{agent_id}/install/{installation_id}` endpoint for client-reported completion (resolves C1: status no longer permanently stuck at `pending`)

**Checkpoint**: Installation flow complete - users can install agents

---

## Phase 6: User Story 4 - Agent Management Dashboard (Priority: P2)

**Goal**: Maintainers can create agents, upload files, auto-generate descriptions via LLM, edit, delete, and manage versions

**Independent Test**: Maintainer logs in, uploads agent.md + skills.md, system generates description/manual (via LLM), agent eventually appears in home page, maintainer can re-upload to create new version

### Tests for US4

- [X] T064 [Unit] Test LLM response parsing in `tests/unit/test_llm_parsing.py`: extract description and manual from API response, validate JSON structure
- [X] T065 [Unit] Test file upload validation in `tests/unit/test_file_validation.py`: 5MB individual limit, 15MB total cap, type checking
- [X] T066 [Integration] Test `POST /api/agents` endpoint in `tests/integration/test_create_agent.py`: files uploaded, LLM analyzes, agent created
- [X] T067 [Integration] Test `PUT /api/agents/{agent_id}` endpoint in `tests/integration/test_update_agent.py`: new version created, previous active status revoked

### Implementation for US4

- [X] T068 [P] Create LLM service in `backend/src/services/llm_service.py` (OpenAI GPT-4 API integration with GPT-3.5 fallback, retry logic)
- [X] T069 [P] Create agent file processing in `backend/src/services/file_processor.py` (extract markdown content, validate files, pass to LLM)
- [X] T070 [P] Implement `POST /api/agents` endpoint in `backend/src/api/routes/agents.py` (file upload with validation, LLM analysis, agent creation)
- [X] T071 [US4] Implement agent publish logic (move from draft to active after LLM analysis complete, call SendGrid for notification)
- [X] T072 [US4] Implement `PUT /api/agents/{agent_id}` endpoint (accept new files, validate, create new version, archive old version)
- [X] T073 [P] Implement `DELETE /api/agents/{agent_id}` endpoint (soft-delete: mark inactive, preserve data)
- [X] T074 [P] Create agent management page in `frontend/pages/manager.html` (create new, list user's agents, action buttons)
- [X] T075 [P] Implement file upload form in `frontend/components/upload-form.html` (drag-drop for agent.md, skills.md, tools with size validation)
- [X] T076 [US4] Implement upload handler in `frontend/js/upload.js` (client-side validation, multipart form, progress bar, error handling)
- [X] T077 [US4] Implement agent list on manager page in `frontend/js/agent-list.js` (display user's agents with edit/delete/share buttons)
- [X] T078 [US4] Create agent edit dialog showing LLM-generated content in `frontend/components/edit-dialog.html` (editable description/manual)

**Checkpoint**: Agent management functional - maintainers can create and publish agents

---

## Phase 7: User Story 5 - Agent Version Management (Priority: P2)

**Goal**: Version history is tracked automatically, users see versions, maintainers can rollback

**Independent Test**: Maintainer uploads agent v1.0.0, then v1.0.1 (auto-incremented), user installs v1.0.0, maintainer rolls back from v1.0.1, v1.0.0 becomes active

### Tests for US5

- [X] T079 [Unit] Test semantic versioning logic in `tests/unit/test_versioning.py`: v1.0.0 → v1.0.1, v1.1.0, v2.0.0 based on change type
- [X] T080 [Integration] Test `POST /api/agents/{agent_id}/version/{version}/rollback` in `tests/integration/test_rollback.py`: old version activated, home page updated

### Implementation for US5

- [X] T081 [P] Create VersioningService in `backend/src/services/versioning_service.py` (semantic version calculation, rollback logic)
- [X] T082 [P] Implement `GET /api/agents/{agent_id}/versions` endpoint (paginated full version list; distinct from T043 which returns version summary embedded in agent detail; this endpoint supports `?page` and `?limit` params for agents with many versions)
- [X] T083 [US5] Implement `POST /api/agents/{agent_id}/version/{version}/rollback` endpoint (set is_active flag, send email notification)
- [X] T084 [P] Add version display on agent detail page in `frontend/pages/agent-detail.html` (version dropdown, install specific version)
- [X] T085 [US5] Implement version history UI in `frontend/js/version-history.js` (table of versions with dates, rollback button)

**Checkpoint**: Version management complete

---

## Phase 8: Additional Features (P2/P3)

### User Favorites & Likes

- [X] T086 [P] Implement `POST /api/agents/{agent_id}/like` endpoint (toggle favorite, increment like_count)
- [X] T087 [P] Implement `GET /api/users/me/favorites` endpoint (return user's favorite agents)
- [X] T088 [US2] Implement like button in `frontend/js/like-button.js` (toggle favorite on agent detail page)

### Agent Sharing

- [X] T089 [P] Create EmailService in `backend/src/services/email_service.py` (SendGrid integration for transactional emails)
- [X] T090 [P] Implement `POST /api/agents/{agent_id}/share` endpoint (accepts recipient email, subject, message, calls SendGrid)
- [X] T091 [US4] Create share dialog in `frontend/components/share-dialog.html` (email input, compose message)
- [X] T092 [US4] Implement share handler in `frontend/js/share.js` (call share endpoint, confirm success, handle errors)

### Admin Dashboard (if time)

- [X] T093 Create moderation service in `backend/src/services/moderation_service.py` (flag agents, track violations)
- [X] T094 Implement admin panel in `frontend/pages/admin.html` (list flagged agents, approve/remove)

---

## Phase 9: Integration & Testing

### End-to-End Tests

- [X] T095 [Feature] Test complete user journey: register → login → browse → install agent globally → verify in VS Code
- [X] T096 [Feature] Test maintainer journey: login → create agent → upload files → LLM generates content → agent appears in home → install & use
- [X] T097 [Feature] Test version workflow: create v1.0.0 → update to v1.0.1 → user installs v1.0.0 → maintainer rolls back → v1.0.0 active

### Performance Tests

- [X] T098 [P] Load test: home page with 1000+ agents, measure load time (target <2 seconds)
- [X] T099 [P] Concurrent user test: simulate 1000 concurrent users with rate limiting, verify system stability

### UI/HMI Tests

- [X] T100 [P] Test responsive design on mobile/tablet/desktop (Chrome, Firefox, Safari)
- [X] T101 [P] Test form validation: empty fields, invalid email, weak password, file size limits (5MB individual, 15MB total)
- [X] T102 [P] Test accessibility: keyboard navigation, screen reader compatibility, ARIA labels

---

## Phase 10: Documentation & Deployment

- [X] T103 [P] Write API documentation in `docs/API.md` (all endpoints, request/response examples, rate limits: 100 install/hr, 20 upload/day, 1000 search/hr)
- [X] T104 [P] Write user manual in `docs/USER_GUIDE.md` (how to create agents, install globally/per-project, manage versions, email signup)
- [X] T105 [P] Write deployment guide in `docs/DEPLOYMENT.md` (database setup, PostgreSQL, environment variables, Docker, OpenAI GPT-4 config, SendGrid API key)
- [X] T106 [P] Write development guide in `docs/DEVELOPMENT.md` (local setup, running tests, contributing guidelines)
- [X] T107 Create Docker containers: `backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml` for local development
- [X] T108 Setup CI/CD in `.github/workflows/test.yml` (run all tests on PR; configure `pytest-cov` with `--cov-fail-under=80` to enforce §VI coverage gate)
- [X] T109 Setup CI/CD in `.github/workflows/deploy.yml` (build, test, deploy to production on merge to main)

---

## Summary

**Total Tasks**: 109 | **Test Tasks**: 53 (unit/integration/feature/HMI)  
**Core MVP** (P1 - Phases 1-5): Tasks T001-T063 (~63 tasks, 23 tests)  
**Enhancements** (P2 - Phases 6-8): Tasks T064-T094 (~31 tasks, 20 tests)  
**Integration & Ops** (Phases 9-10): Tasks T095-T109 (~15 tasks, 10 tests)

**Recommended Implementation Order**:
1. ✅ Phases 1-2: Setup & Foundation (15 tasks - MUST complete first before any user story)
2. ✅ Phases 3-5: P1 User Stories (48 tasks - MVP release: auth, discovery, installation)
3. Phases 6-8: P2 Features (31 tasks - v1.1 release: management, versioning, sharing)
4. Phases 9-10: Polish & Release (15 tasks - documentation, CI/CD, deployment readiness)

---

**Status**: Specification COMPLETE WITH CLARIFICATIONS | **Next**: Ready for implementation execution
