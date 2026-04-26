# Design: VS Code Agent Manager Website

**Branch**: `agent-manager-website` | **Date**: 2026-04-25 | **Spec**: [agent-manager-website/requirements.md](requirements.md)

## Summary

A web-based platform for VS Code developers to discover, install, and manage agents. The system provides an authenticated directory of community-created agents with automatic LLM-based documentation generation. Supports both global and project-scoped installations with version tracking and sharing capabilities.

---

## Technical Context

**Language/Version**: Python 3.12 (backend), HTML5/CSS/JavaScript (frontend)  
**Backend Framework**: FastAPI (async Python web framework per project constitution)  
**Frontend Framework**: HTML5 + vanilla JavaScript + CSS (lightweight, no build step required)  
**Frontend Rationale**: Vanilla JS chosen over Flutter Web because: (1) spec designed for web, (2) <2s load time target easier without 5-10MB Flutter bundle, (3) native file upload/FormData APIs, (4) better SEO, (5) simpler REST integration, (6) easier testing with pytest backend  
**Database**: PostgreSQL 15+ (relational, per project constitution)  
**File Storage**: Server filesystem with database references (hybrid approach)  
**Authentication**: JWT tokens + email/password + optional OAuth2 GitHub  
**LLM Integration**: OpenAI GPT-4 API (GPT-3.5-turbo fallback) for agent analysis  
**Email Service**: SendGrid API for transactional emails  
**Rate Limiting**: Token bucket per user (sliding window implementation)  
**Testing**: pytest (Python backend), fetch/curl for integration tests, vanilla JS tests with Vitest or Jest  
**Target Platform**: Web (browser-based interface) + CLI integration  
**Performance Goals**: Home page load <2 seconds; agent installation <30 seconds  
**Constraints**: 5MB per file; 15MB per agent version; 100 install attempts/hour/user; 99.5% uptime  
**Scale/Scope**: ~20-30 API endpoints; ~10 UI pages; complex version/installation tracking

---

## Constitution Check

**✓ PASS**: Multi-layer testing discipline (unit, integration, feature tests included)
**✓ PASS**: Python backend with async patterns (FastAPI)
**✓ PASS**: Database-first design (PostgreSQL schema defined)
**✓ PASS**: Version management implemented (semantic versioning)
**✓ PASS**: Comprehensive test gates before deployment

---

## Architecture Overview

### High-Level System Design

```
┌─────────────────────────────────────────────────────────────────┐
│                     Client Layer (Browser)                       │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐          │
│  │ Login Page   │  │  Home Page   │  │ Agent Detail │          │
│  │              │  │ (Discovery)  │  │   Manager    │          │
│  └──────────────┘  └──────────────┘  └──────────────┘          │
└────────────────────────────▲────────────────────────────────────┘
                              │ REST API + HTML
┌────────────────────────────▼────────────────────────────────────┐
│               API Gateway Layer (FastAPI)                        │
└────────────────────────────▲───────────────────────────────────┘
           ┌────────┬────────┬────────┬────────┬────────┐
           │        │        │        │        │        │
    ┌──────▼──┐ ┌──▼────┐ ┌─▼─────┐┌──▼────┐┌──▼─────┐│
    │  Auth   │ │  Agent│ │ User  ││Install││ Version││
    │ Service │ │Service│ │Service││Service││Service ││
    └────┬────┘ └──┬────┘ └──┬────┘└──┬────┘└───┬────┘│
         │         │         │        │         │    │
    ┌────▼─────────▼─────────▼────────▼─────────▼───┐│
    │            Business Logic Layer                ││
    │ (LLM Analysis, Version Control, Permissions)   ││
    └────┬─────────────────────────────────────────┐ │
         │                                         │ │
    ┌────▼─────────────────────┐   ┌──────────────▼┐
    │   PostgreSQL Database    │   │  File Storage │
    │ (Metadata, User Data,    │   │  (Agent Files)
    │  Versions, Sessions)     │   │  (Server FS)
    └──────────────────────────┘   └──────────────┘
```

### System Components

| Component | Purpose | Technology |
|-----------|---------|-----------|
| **Auth Service** | JWT token generation, session management, password hashing | Python, bcrypt, JWT |
| **Agent Service** | CRUD operations for agents, LLM analysis, description/manual generation | FastAPI, OpenAI API |
| **User Service** | User profile, favorites, installation history | FastAPI, ORM (SQLAlchemy) |
| **Installation Service** | Platform-specific installation script execution, status tracking | FastAPI, subprocess |
| **Version Service** | Semantic versioning, rollback logic, version history | FastAPI, custom versioning logic |
| **File Storage Layer** | Upload/download agent files, organize by version | Server filesystem, path references |
| **LLM Analysis Engine** | Analyze uploaded agent files, auto-generate descriptions/manuals | OpenAI API (placeholder) |

---

## Database Schema Design

### Core Tables

```sql
-- Users table
CREATE TABLE users (
  id UUID PRIMARY KEY,
  email VARCHAR(255) UNIQUE NOT NULL,
  password_hash VARCHAR(255) NOT NULL,
  username VARCHAR(100),
  is_maintainer BOOLEAN DEFAULT FALSE,
  created_at TIMESTAMP,
  last_login TIMESTAMP,
  updated_at TIMESTAMP
);

-- Agents table
CREATE TABLE agents (
  id UUID PRIMARY KEY,
  name VARCHAR(255) NOT NULL,
  slug VARCHAR(255) UNIQUE NOT NULL,
  description TEXT,
  manual TEXT,
  author_id UUID NOT NULL REFERENCES users(id),
  category VARCHAR(100),
  created_at TIMESTAMP,
  updated_at TIMESTAMP,
  is_active BOOLEAN DEFAULT TRUE,
  like_count INTEGER DEFAULT 0
);

-- Agent Versions table
CREATE TABLE agent_versions (
  id UUID PRIMARY KEY,
  agent_id UUID NOT NULL REFERENCES agents(id),
  version_number VARCHAR(20) NOT NULL, -- Semantic version X.Y.Z
  agent_file_path VARCHAR(255),
  skills_file_path VARCHAR(255),
  tools_file_path VARCHAR(255),
  description TEXT,
  manual TEXT,
  created_at TIMESTAMP,
  is_active BOOLEAN DEFAULT TRUE,
  UNIQUE(agent_id, version_number)
);

-- User Agent Interactions table
CREATE TABLE user_agent_interactions (
  id UUID PRIMARY KEY,
  user_id UUID NOT NULL REFERENCES users(id),
  agent_id UUID NOT NULL REFERENCES agents(id),
  is_favorite BOOLEAN DEFAULT FALSE,
  installation_scope VARCHAR(50), -- 'global' or 'project'
  installed_at TIMESTAMP,
  UNIQUE(user_id, agent_id)
);

-- Installation History table
CREATE TABLE installation_history (
  id UUID PRIMARY KEY,
  user_id UUID NOT NULL REFERENCES users(id),
  agent_id UUID NOT NULL REFERENCES agents(id),
  version_number VARCHAR(20),
  scope VARCHAR(50), -- 'global' or 'project'
  status VARCHAR(50), -- 'success', 'failed', 'pending'
  error_message TEXT,
  installed_at TIMESTAMP
);

-- Sessions table
CREATE TABLE sessions (
  id UUID PRIMARY KEY,
  user_id UUID NOT NULL REFERENCES users(id),
  token VARCHAR(500) UNIQUE NOT NULL,
  expires_at TIMESTAMP,
  created_at TIMESTAMP
);
```

---

## API Contract Design

### Authentication Endpoints

| Method | Path | Purpose | Request | Response |
|--------|------|---------|---------|----------|
| POST | `/api/auth/register` | Register new user | `{email, password, username}` | `{user_id, token, expires_in}` |
| POST | `/api/auth/login` | Generate JWT token | `{email, password}` | `{token, expires_in, user_id}` |
| POST | `/api/auth/logout` | Invalidate session | `{token}` | `{success: true}` |
| POST | `/api/auth/refresh` | Refresh JWT token | `{refresh_token}` | `{token, expires_in}` |
| POST | `/api/auth/github` | OAuth2 GitHub callback | `{code}` | `{token, user_id}` |

### Agent Discovery Endpoints

| Method | Path | Purpose | Query Params | Response |
|--------|------|---------|--------------|----------|
| GET | `/api/agents` | List all agents with pagination | `page, limit, sort, search, category` | `{agents: [], total, page, limit}` |
| GET | `/api/agents/{agent_id}` | Get agent details + version history | - | `{agent, versions: [], author}` |
| GET | `/api/agents/{agent_id}/versions/{version}` | Get specific agent version | - | `{agent, version_detail}` |

### Agent Management Endpoints

| Method | Path | Purpose | Request | Response |
|--------|------|---------|---------|----------|
| POST | `/api/agents` | Create new agent (maintainers only) | `{files: [agent.md, skills.md, tools]}` | `{agent_id, version}` |
| PUT | `/api/agents/{agent_id}` | Update agent (re-upload files) | `{files: [...]}` | `{agent_id, version}` |
| DELETE | `/api/agents/{agent_id}` | Soft-delete agent | - | `{success: true}` |
| POST | `/api/agents/{agent_id}/version/{version}/rollback` | Rollback to version | - | `{agent_id, active_version}` |

### Installation Endpoints

| Method | Path | Purpose | Request | Response |
|--------|------|---------|---------|----------|
| POST | `/api/agents/{agent_id}/install` | Execute installation script | `{scope: 'global\|project'}` | `{installation_id, status: 'pending'}` |
| GET | `/api/agents/{agent_id}/install/{installation_id}` | Poll installation status | - | `{status, progress, error_message}` |

### User Interaction Endpoints

| Method | Path | Purpose | Request | Response |
|--------|------|---------|---------|----------|
| POST | `/api/agents/{agent_id}/like` | Add/remove favorite | `{action: 'like\|unlike'}` | `{is_favorite, like_count}` |
| GET | `/api/users/me/favorites` | Get user's favorite agents | - | `{agents: []}` |
| GET | `/api/users/me/installed` | Get user's installed agents | - | `{agents: []}` |
| POST | `/api/agents/{agent_id}/share` | Share agent via email | `{recipient_email, message}` | `{success: true}` |

---

## Frontend Pages & UI Components

### Pages

1. **Login Page** (`/login`)
   - Email/password form with "Remember Me" checkbox
   - OAuth2 GitHub login button
   - Registration link

2. **Home Page** (`/`)
   - Header with search bar and user menu
   - Agent grid/card list (name, description, author, like count, action buttons)
   - Filters (category dropdown, sort options)
   - Pagination controls

3. **Agent Detail Page** (`/agents/{agent_id}`)
   - Full agent description and manual
   - Author info and contact button
   - Version dropdown with rollback option
   - Install button (triggers install modal)
   - Like/favorite button
   - Share button

4. **Agent Manager Page** (`/manager`)
   - "Create New Agent" button with file upload form
   - List of user's agents (name, version, created date, status)
   - Edit/Delete/Share buttons per agent
   - Version history table for each agent

5. **Agent Edit Page** (`/manager/agents/{agent_id}/edit`)
   - File upload form (agent.md, skills.md, tools)
   - Auto-generated description and manual (AI-generated, editable)
   - Publish/Preview buttons
   - Version note input

---

## Frontend Architecture

### Vanilla JavaScript Decision Rationale

**Why Vanilla JavaScript over Flutter Web**:
1. **Performance**: Flutter Web bundles are 5-10MB; vanilla JS is <50KB → achieves <2s load target
2. **Web Native**: Direct access to fetch API, FormData, localStorage, DOM without abstraction layers
3. **SEO**: HTML-first approach better for agent directory discoverability
4. **Testing**: Integrates seamlessly with pytest backend; easy curl/fetch testing
5. **Deployment**: No build step required; files served directly by FastAPI
6. **Team Knowledge**: Web developers familiar with HTML/CSS/JS; Dart requires new language learning

### Frontend Structure

```
frontend/
├── index.html              # Entry point
├── pages/
│   ├── login.html          # Authentication page
│   ├── home.html           # Agent discovery (primary UI)
│   ├── agent-detail.html   # Agent information + versions
│   └── manager.html        # Agent creation/management
├── components/             # Reusable HTML modules
│   ├── nav.html            # Navigation bar
│   ├── install-modal.html  # Installation scope selector
│   ├── upload-form.html    # File upload interface
│   ├── edit-dialog.html    # LLM-generated content editor
│   └── share-dialog.html   # Email sharing compose
├── js/                     # JavaScript modules
│   ├── app.js              # Main app initialization
│   ├── api.js              # Fetch wrapper + API calls
│   ├── auth.js             # Login/logout/session management
│   ├── search.js           # Search with debounce
│   ├── filters.js          # Category/sort filtering
│   ├── agent-cards.js      # Agent card rendering
│   ├── pagination.js       # Paginated results
│   ├── agent-detail.js     # Agent detail page logic
│   ├── install.js          # Installation workflow
│   ├── upload.js           # File upload with validation
│   ├── like-button.js      # Favorite agent interaction
│   ├── share.js            # Email share workflow
│   ├── version-history.js  # Version display/rollback
│   └── utils.js            # Shared utilities (formatters, validators)
└── styles.css              # Global CSS (no framework)
```

### API Integration Pattern

```javascript
// api.js - Centralized API wrapper
class ApiClient {
  constructor() {
    this.baseURL = '/api';
    this.token = localStorage.getItem('auth_token');
  }

  async request(method, path, data = null) {
    const options = {
      method,
      headers: { 
        'Authorization': `Bearer ${this.token}`,
        'Content-Type': 'application/json'
      }
    };
    if (data) options.body = JSON.stringify(data);
    
    const response = await fetch(`${this.baseURL}${path}`, options);
    if (response.status === 429) {
      this.handleRateLimit(response.headers);
    }
    return response.json();
  }

  // Shorthand methods
  get(path) { return this.request('GET', path); }
  post(path, data) { return this.request('POST', path, data); }
  put(path, data) { return this.request('PUT', path, data); }
  delete(path) { return this.request('DELETE', path); }
}

// Usage in components
api.get('/agents').then(data => renderAgents(data.agents));
```

### State Management (Simple Approach)

No external library needed:
```javascript
// app.js - Global state
const state = {
  user: JSON.parse(sessionStorage.getItem('user')) || null,
  agents: [],
  favorites: [],
  filters: { category: 'all', sort: 'popular' }
};

// Update state and re-render
function setState(updates) {
  Object.assign(state, updates);
  renderPage(); // Re-render affected components
}
```

### Form Validation (Client-side)

```javascript
// utils.js
const validators = {
  email: (v) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v),
  password: (v) => v.length >= 8,
  fileSize: (file, maxMB) => file.size <= maxMB * 1024 * 1024,
  totalSize: (files, maxMB) => 
    files.reduce((sum, f) => sum + f.size, 0) <= maxMB * 1024 * 1024
};
```

---

## LLM Integration Strategy

### Agent Analysis Workflow

```
1. User uploads agent.md + skills.md + tools
   ↓
2. System extracts content from files (validate file sizes: 5MB each, 15MB total)
   ↓
3. Send to LLM (OpenAI GPT-4):
   Prompt: "Analyze these VS Code agent files and provide:
   (1) Short description (1-2 sentences, max 200 chars)
   (2) User manual (step-by-step how to use, markdown format)
   Format as JSON: {description, manual}"
   ↓
4. LLM returns generated content (3 retry attempts with exponential backoff)
   ↓
5. User reviews and accepts/edits generated description and manual
   ↓
6. Store in database under new version
   ↓
7. Agent published to home page
```

### LLM Provider Configuration

- **Primary**: OpenAI GPT-4 (gpt-4-turbo-preview or latest)
- **Fallback**: OpenAI GPT-3.5-turbo if GPT-4 unavailable
- **Timeout**: 30 seconds per request
- **Retry Logic**: 3 attempts with exponential backoff (1s, 2s, 4s)
- **Cost**: ~$0.03-0.05 per agent analysis at GPT-4 pricing
- **Error Handling**: If LLM fails after 3 retries, user prompted to use template or try again later
- **Rate Limit**: OpenAI API rate limits applied (typically 3500 requests/min for GPT-4)

---

## Email Service Integration

### Transactional Email Scenarios

| Scenario | Provider | Template | Priority |
|----------|----------|----------|----------|
| Email verification | SendGrid | verify.html | High |
| Password reset | SendGrid | password-reset.html | High |
| Agent share notification | SendGrid | agent-share.html | Medium |
| Moderation alert (agent flagged) | SendGrid | moderation-alert.html | Medium |
| Installation failure notification | SendGrid | install-error.html | Low |

### SendGrid Configuration

- **API Key**: Stored in environment variable `SENDGRID_API_KEY`
- **From Address**: noreply@agents-manager.dev
- **Rate Limit**: 100 emails per minute per account
- **Retry Policy**: 3 retries with exponential backoff
- **Bounce Handling**: Automatically pause delivery to bounced addresses
- **Tracking**: Enable open/click tracking for analytics

---

## Rate Limiting Strategy

### Token Bucket Implementation

```python
class RateLimiter:
    # Installation requests: 100 per hour per user
    INSTALL_LIMIT = 100
    INSTALL_WINDOW = 3600  # seconds
    
    # File uploads (agent creation): 20 per day per user
    UPLOAD_LIMIT = 20
    UPLOAD_WINDOW = 86400  # seconds
    
    # Search queries: 1000 per hour per user
    SEARCH_LIMIT = 1000
    SEARCH_WINDOW = 3600  # seconds
    
    # Login attempts: 5 per minute per IP address
    LOGIN_LIMIT = 5
    LOGIN_WINDOW = 60  # seconds
```

### Rate Limit Enforcement

- **Backend**: Implement token bucket algorithm in Redis for fast lookup
- **Response Headers**: Include `X-RateLimit-Limit`, `X-RateLimit-Remaining`, `X-RateLimit-Reset`
- **Exceeded**: Return HTTP 429 (Too Many Requests) with retry-after header
- **User Communication**: Show friendly message when rate limit reached; suggest retry time

---

## File Size Constraints & Validation

### Size Limits

- **Individual Files**: 5MB max (agent.md, skills.md, each tool script)
- **Total Per Version**: 15MB max (sum of all files)
- **Enforcement**: Client-side instant feedback + server-side security validation

### Validation Process

```
User uploads files
    ↓
Client-side validation (instant feedback)
    - Check file sizes < 5MB each
    - Check total < 15MB
    - Check file types (.md, .ps1, .sh, .py, etc.)
    ↓
Server-side validation (security)
    - Re-check all size limits
    - Scan for malicious patterns (shebang, binary headers)
    - Validate encoding (UTF-8 for text files)
    ↓
Store and proceed to LLM analysis
```

---

## Installation Script Architecture

### Platform-Specific Scripts

**Windows PowerShell** (`install-global.ps1` / `install-project.ps1`)
```powershell
# Global: Copy to $env:USERPROFILE\AppData\Roaming\Code\User\globalStorage\github.copilot-chat\agents\
# Project: Copy to .vscode/agents/ in project root
```

**Linux/macOS Bash** (`install-global.sh` / `install-project.sh`)
```bash
# Global: Copy to ~/.config/Code/User/globalStorage/github.copilot-chat/agents/
# Project: Copy to .vscode/agents/ in project root
```

### Installation Service Flow

```
1. User clicks Install, selects scope (global/project)
   ↓
2. System detects OS and generates platform-specific download URL
   ↓
3. Client downloads install script (`.ps1` or `.sh`)
   ↓
4. Client executes script (PowerShell or Bash)
   ↓
5. Script downloads agent files from server and copies to correct location
   ↓
6. Script reports success/failure to Installation Service API
   ↓
7. API updates installation_history and returns status
```

---

## Version Management Strategy

### Semantic Versioning

- **MAJOR.MINOR.PATCH** (e.g., 1.2.3)
- **Patch bump** (1.2.3 → 1.2.4): Bug fixes, minor updates
- **Minor bump** (1.2.3 → 1.3.0): New features, backward compatible
- **Major bump** (1.2.3 → 2.0.0): Breaking changes
- Auto-increment on each re-upload; user can optionally override

### Version History Storage

- Each version stored separately in `agent_versions` table
- File paths point to versioned directories: `/agents/{agent_id}/v{version}/`
- Rollback sets `is_active = TRUE` on target version, `is_active = FALSE` on current
- Users installing can choose specific version or default to active

---

## Security & Privacy Considerations

1. **Password Security**: bcrypt hashing with salt (cost factor 12+)
2. **CORS**: Restrict to trusted domains; CSRF tokens on form submissions
3. **Rate Limiting**: 5 login attempts per minute; 100 installations per hour per user
4. **SQL Injection**: Use parameterized queries (SQLAlchemy ORM)
5. **File Upload Safety**: Validate file types, scan for malicious scripts pre-publish
6. **Session Security**: 24-hour expiration, httpOnly cookies, secure flag on HTTPS
7. **Admin Moderation**: Flagged agents reviewed before enforcement

---

## Testing Strategy

### Unit Tests
- Password hashing and verification
- Semantic version comparisons
- LLM response parsing
- File path generation for each OS

### Integration Tests
- Auth flow: register → login → session creation → logout
- Agent discovery: create agent → appears in search → delete → disappears
- Installation: trigger global install → verify file placement → check status
- Version management: upload v1.0.0 → upload new files → v1.0.1 created → rollback → v1.0.0 active

### Feature Tests
- End-to-end user flow: login → search agent → install globally → verify in VS Code
- Maintainer flow: login → upload agent files → LLM generates content → publish → appears in home
- Version workflow: maintainer updates agent → new version created → user sees update notification

### HMI Tests
- Login page responsive on mobile/tablet/desktop
- Agent cards load and display correctly
- Search/filter interactions are smooth
- Install modal appears and disappears correctly
- File upload progress bar visible and accurate

---

## Deployment Architecture

### Production Environment

```
Load Balancer (nginx)
    ↓
FastAPI Server (3+ instances, auto-scaling)
    ↓
PostgreSQL (Primary + Replica for read scaling)
    ↓
File Storage (NFS or S3-like)
    ↓
Backup (Daily snapshots)
```

### CI/CD Pipeline

1. Push to branch → Run tests
2. All tests pass → Build Docker image
3. Deploy to staging → Run smoke tests
4. User approval → Deploy to production
5. Monitor for errors → Rollback if needed

---

## Success Criteria Verification

| Criterion | Verification Method |
|-----------|-------------------|
| Home page loads <2 seconds | Load testing with 1000 agents |
| Installation completes <30 seconds | Log installation times for 100 users |
| 99.5% uptime | Uptime monitoring service (Uptime Robot) |
| 10k concurrent users supported | Load test with 10k simultaneous connections |
| AI descriptions sufficient | User survey: 80%+ satisfaction on quality |

---

**Status**: Design Complete | **Next Phase**: Task Generation