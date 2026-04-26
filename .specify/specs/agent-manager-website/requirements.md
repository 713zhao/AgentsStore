# Feature Specification: VS Code Agent Manager Website

**Feature Branch**: `agent-manager-website`  
**Created**: 2026-04-25  
**Status**: Requirements Phase  
**Input**: User description: Website to manage VS Code agents with login, agent discovery, installation, management, versioning, and sharing

## User Scenarios & Testing

### User Story 1 - User Authentication (Priority: P1)

Users need to securely access the agent manager with persistent sessions. This is the foundation for all personalized features like favorites and installation history.

**Why this priority**: Authentication is a prerequisite for all other features. Without it, the system cannot track user preferences, installation history, or provide personalized recommendations.

**Independent Test**: A user can log in with credentials, see a personalized dashboard, log out, and be redirected to login. Session persists across page refreshes but is cleared after logout.

**Acceptance Scenarios**:

1. **Given** user is on login page, **When** user enters valid credentials and clicks login, **Then** user is authenticated and redirected to home page
2. **Given** user is authenticated, **When** user clicks logout, **Then** user session is cleared and redirected to login page
3. **Given** user is authenticated, **When** user session expires after 24 hours of inactivity, **Then** user is logged out and prompted to re-login
4. **Given** user enters invalid credentials, **When** user clicks login, **Then** user sees clear error message and remains on login page

---

### User Story 2 - Browse Agent Directory (Priority: P1)

Users need to discover available agents on the home page through an organized, searchable list. This is the core value of the platform - helping users find the right agents for their workflows.

**Why this priority**: This is the primary use case. Users must be able to browse, search, and discover agents before they can install them. Without this, the platform has no utility.

**Independent Test**: Home page displays a list of at least 10 agents with name, description, and author. Users can search by keywords and filter by category. Clicking an agent name shows full details and action buttons.

**Acceptance Scenarios**:

1. **Given** user is logged in, **When** user navigates to home page, **Then** user sees grid/list of agents with name, description, author, like count, and action buttons (Install, Like, View Details)
2. **Given** user is on home page, **When** user searches for keyword "auth" or "api", **Then** results filter to show matching agents
3. **Given** user is on home page, **When** user clicks "Install" button, **Then** modal/dialog appears asking to install globally or for current project
4. **Given** user is on home page, **When** user clicks "Like" button, **Then** agent moves to user's favorites and like count increments
5. **Given** user is on home page, **When** user clicks "View Details" button, **Then** detailed agent page loads showing full description, manual, and version history

---

### User Story 3 - Agent Installation (Priority: P1)

Users need to install agents either globally (available in all VS Code projects) or project-scoped (available only in current project). Different installation scripts are executed based on scope choice.

**Why this priority**: Installing agents is a core action. Without this, users cannot actually use discovered agents. Must work reliably for both global and project-scoped installation.

**Independent Test**: User selects an agent, chooses installation scope (global/project), and sees success confirmation. Different installation scripts are invoked based on scope. User can verify agent is in VS Code after installation.

**Acceptance Scenarios**:

1. **Given** user clicks Install button, **When** user chooses "Install Globally", **Then** global installation script executes and agent becomes available in all VS Code projects
2. **Given** user clicks Install button, **When** user chooses "Install for This Project", **Then** project-scoped installation script executes and agent becomes available only in current project
3. **Given** installation script is executing, **When** script completes successfully, **Then** user sees success message with next steps (how to activate agent)
4. **Given** installation script fails, **When** error occurs, **Then** user sees detailed error message and installation failure is logged
5. **Given** agent is installed, **When** user navigates to VS Code, **Then** agent is available in command palette or agent list

---

### User Story 4 - Agent Management Dashboard (Priority: P2)

Maintainers need to create, upload, and manage their own agents through a dedicated interface. They can upload agent files (MD, skills, tools) and the system uses LLM to auto-generate description and manual.

**Why this priority**: This enables community contribution and content growth. While important for platform expansion, it's secondary to user consumption (P1 stories).

**Independent Test**: Agent maintainer can upload agent files, system generates description and manual automatically, and agent appears in the public directory. Maintainer can edit, delete, and manage versions.

**Acceptance Scenarios**:

1. **Given** user navigates to Agents Manager, **When** user clicks "Create New Agent", **Then** file upload form appears with fields for agent files (agent.md, skills.md, tools/scripts)
2. **Given** user uploads agent files, **When** files are processed, **Then** system uses LLM to analyze files and automatically generate: (1) short description, (2) usage manual
3. **Given** LLM analysis completes, **When** generated content is approved, **Then** agent is stored in database and becomes visible in public home page
4. **Given** agent exists in manager, **When** user clicks "Edit", **Then** user can re-upload new agent files and system regenerates description/manual
5. **Given** agent has multiple versions, **When** user views agent details, **Then** version history is displayed with ability to rollback to previous versions
6. **Given** agent is no longer needed, **When** user clicks "Delete", **Then** agent is removed from database and home page (archive option available)
7. **Given** agent maintainer wants to share, **When** user clicks "Share", **Then** email composition interface appears to send agent details to others

---

### User Story 5 - Agent Version Management (Priority: P2)

Maintainers need to track agent versions and allow rollback to previous versions if new versions have issues. Version numbers increment automatically on each file upload.

**Why this priority**: Version management ensures stability and allows fixes/rollbacks when needed. Important for reliability but secondary to initial agent management workflow.

**Independent Test**: When agent files are re-uploaded, new version is created automatically. Version history shows all versions with timestamps. Users can view or download previous versions.

**Acceptance Scenarios**:

1. **Given** agent has version 1.0.0, **When** agent files are re-uploaded, **Then** system creates version 1.0.1 (patch) incrementally
2. **Given** agent has multiple versions, **When** maintainer views agent, **Then** version history shows all versions with creation date and change description
3. **Given** current version has a bug, **When** maintainer clicks "Rollback to 1.0.0", **Then** agent reverts to that version and users see previous version in home page
4. **Given** user installs agent, **When** agent has updated version available, **Then** user is notified of update in VS Code or dashboard

---

## Functional Requirements

### Core Functional Requirements

1. **User Authentication System**
   - Support login with email/password (username as alternative)
   - Sessions persist for 24 hours with optional "remember me"
   - Implement secure password hashing and salting
   - Logout clears all session data

2. **Agent Directory & Discovery**
   - Display agents in grid/card layout with name, description, author, like count
   - Implement full-text search across agent name and description
   - Filter agents by category, author, installation status
   - Sort by popularity (likes), rating, newest first, alphabetical
   - Show installation status for currently logged-in user

3. **Agent Installation**
   - Global installation script executed for system-wide availability
   - Project-scoped installation script executed for workspace-specific availability
   - Installation scripts are platform-specific (Windows PS, Linux Bash, macOS Bash)
   - Success/failure status returned with descriptive messages
   - Installation history tracked per user per agent

4. **Agent Management Interface**
   - File upload interface for agent.md, skills.md, and tool scripts
   - LLM analysis to generate description and user manual
   - Editor to review and refine generated content before publishing
   - Display generated description and manual in agent details view

5. **Version Management**
   - Automatic semantic versioning on each file upload
   - Version history with timestamps and change descriptions
   - Ability to rollback to previous versions
   - Version comparison view (what changed between versions)

6. **Agent Sharing**
   - Email composition interface to share agent with others
   - Share link includes agent ID and version
   - Recipients can view and install agent directly from link

7. **Database Storage**
   - Store all agent metadata: name, description, manual, author, creation date, version history
   - Store user data: authentication, favorites/likes, installation history, preference
   - Store file references/URLs pointing to agent files (location decision: TBD in design phase)

8. **File Storage Architecture**
   - **DECISION**: Files stored on server filesystem (`/data/agent-files/`) with database references (hybrid approach)
   - Rationale: Version history support via path versioning, efficient retrieval via direct filesystem access, backup/recovery via filesystem snapshots
   - Constraints: 5MB per individual file, 15MB per agent version total

---

## Key Entities (Data Model)

### Agent
- id (UUID, primary key)
- name (string, required)
- description (string, AI-generated)
- manual (text, AI-generated)
- author_id (foreign key → User.id)
- category (string)
- repository_url (string, optional)
- license (string, default: MIT)
- like_count (integer, default: 0)
- created_at (timestamp)
- updated_at (timestamp)
- is_active (boolean)

> **Note**: Active version is determined by querying `AgentVersion.is_active = true`
> for the agent's versions — there is no denormalized `current_version` column.

### AgentVersion
- id (UUID, primary key)
- agent_id (UUID, foreign key → Agent.id)
- version_number (semantic version: X.Y.Z)
- agent_files (references to agent.md, skills.md, tools)
- description (string)
- manual (text)
- created_at (timestamp)
- is_active (boolean)

### User
- user_id (UUID)
- email (string, unique, required)
- password_hash (string, required)
- created_at (timestamp)
- last_login (timestamp)
- is_maintainer (boolean)

### UserAgentInteraction
- id (UUID, primary key)
- user_id (UUID, foreign key → User.id)
- agent_id (UUID, foreign key → Agent.id)
- is_favorite (boolean)
- installation_scope (global | project)
- installed_at (timestamp)

### AgentFile (if storing file metadata)
- id (UUID, primary key)
- version_id (UUID, foreign key → AgentVersion.id)
- file_type (agent_md | skills_md | tool_script)
- file_path_or_content (string)
- file_size (integer)
- mime_type (string)

---

## Success Criteria

### User-Facing Success Metrics

1. **Discoverability**: Users can find a desired agent within 3 clicks from home page (search or browse)
2. **Installation**: Agent installation completes successfully in under 30 seconds for 95% of attempts
3. **Content Quality**: AI-generated descriptions and manuals are sufficient for users to understand agent purpose without additional documentation (verified via user survey)
4. **Version Stability**: No agent remains broken for more than 4 hours before rollback/fix available
5. **User Engagement**: At least 30% of registered users return weekly to browse/install new agents

### System-Facing Success Metrics

1. **Performance**: Home page loads in under 2 seconds with 1000+ agents in database
2. **Reliability**: 99.5% uptime for primary user flows (login, browse, install)
3. **Scalability**: System supports 10,000 concurrent users without degradation
4. **Data Integrity**: All user sessions, installations, and version history properly persisted and recoverable

---

## Assumptions & Constraints

### Assumptions

- **Decision 1** (Authentication): Email/password primary; OAuth2 GitHub optional — see Clarifications §Decision 1
- **Decision 2** (File Storage): Server filesystem + DB references — see Clarifications §Decision 2
- **Decision 3** (Publishing): Auto-publish with post-hoc moderation — see Clarifications §Decision 3

### Technical Constraints

- Must support Python backend (per project constitution)
- Database backend must be relational (PostgreSQL/MySQL per project constitution)
- Installation scripts must work cross-platform (Windows, Linux, macOS)
- LLM analysis integration (placeholder for specific API/model selection)

### Business Constraints

- Community-driven model: All features free for all users (no premium tier)
- Agents must comply with community guidelines (no malicious code)
- Rate limiting on installation requests to prevent abuse
- File size limits: 5MB per individual file, 15MB total per agent version

---

## Clarifications & Decisions Made

### Decision 1: Authentication Method
**Selected**: Email/password with optional OAuth2 (GitHub) for faster onboarding
- Primary: Email/password with secure password reset via email
- Secondary: OAuth2 GitHub integration for streamlined developer signup
- Rationale: Developers familiar with GitHub, OAuth reduces friction; email/password provides fallback and control

### Decision 2: File Storage Strategy
**Selected**: Database for agent metadata + Server filesystem for large files
- Agent metadata (name, description, manual, versions) → PostgreSQL database
- Large files (agent.md, skills.md, tool scripts) → Server filesystem with path references in database
- Rationale: Database provides version tracking for metadata; filesystem efficient for file serving and backup
- Versioning strategy: Atomic transactions track all file changes per version

### Decision 3: Publishing Workflow
**Selected**: Auto-publish with post-hoc moderation
- New agents auto-publish immediately upon creation; visible in home page
- Community moderation flag allows users to report problematic agents
- Admin dashboard reviews flagged agents and removes if violating guidelines
- Rationale: Encourages community contribution while maintaining safety; faster time-to-value

### Decision 4: Monetization Model
**Selected**: Community-driven (all features free)
- All users: browse, install, create, and maintain agents at no cost
- No premium tiers or paywalls for core features
- Future monetization: optional premium analytics dashboard for maintainers
- Rationale: Aligns with open-source VS Code ecosystem; reduces friction for contribution; sustainable through community engagement

### Decision 5: LLM Provider
**Selected**: OpenAI GPT-4 API with GPT-3.5-turbo fallback
- Primary: GPT-4 for highest quality agent analysis and documentation
- Fallback: GPT-3.5-turbo if GPT-4 queues are high or budget constraints
- Cost estimate: ~$0.03-0.05 per agent analysis at GPT-4 pricing
- Retry logic: 3 attempts with exponential backoff; fail gracefully if LLM unavailable
- Rationale: GPT-4 provides superior code understanding; fallback ensures reliability

### Decision 6: Email Service
**Selected**: SendGrid API for transactional emails
- Use case: Agent share links, email verification, password reset, moderation notifications
- Rate limit: 100 emails per minute per account
- Retry policy: 3 retries with exponential backoff
- Rationale: Industry-standard reliability, good deliverability, simple API integration

### Decision 7: Rate Limiting Strategy
**Selected**: Token bucket per user (sliding window)
- Installation requests: 100 per hour per user
- File uploads (agent creation): 20 per day per user
- Search queries: 1000 per hour per user
- Login attempts: 5 per minute per IP address
- Rationale: Fair allocation balancing user experience with abuse prevention

### Decision 8: File Size Constraints
**Selected**: Individual file 5MB, total agent version 15MB
- agent.md: max 5MB (covers most documentation)
- skills.md: max 5MB (covers skill definitions)
- tools/scripts: max 5MB each (individual tool limit)
- Total per version: 15MB (prevents storage bloat)
- Enforcement: Client-side validation (instant feedback) + server-side validation (security)
- Rationale: Prevents abuse; accommodates typical agent size; manageable for storage/delivery

---

## Clarifications Section

### Session: 2026-04-25

**Q1: Premium Tier Model** → A: Community-driven (all features free, no paywall)  
**Q2: LLM Provider Selection** → A: Open AI GPT-4 with GPT-3.5 fallback  
**Q3: Email Service Provider** → A: SendGrid API integration  
**Q4: Rate Limiting Approach** → A: Token bucket per user with sliding window  
**Q5: File Size Limits** → A: 5MB individual, 15MB total per version  

---

**Status**: Requirements Clarified & Finalized | **Next Phase**: Design Implementation