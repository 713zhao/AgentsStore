# Agents Manager Constitution

## Core Principles

### I. Polyglot Expertise
Every feature MUST leverage the full breadth of the team's expertise: Python backend 
services, web design principles, and database architecture. Cross-discipline code 
review is mandatory before merge.

**Amendment (2026-04-25)**: Flutter mobile client is **deferred** to a future phase.
The MVP (Phases 1–5) targets web only (vanilla HTML/JS), with Flutter planned for v1.2+.
All web UI must be architected for future Flutter consistency (shared API contracts,
consistent REST responses) but a Flutter build is not required for MVP deployment.

### II. Comprehensive Testing Discipline
All code requires multi-layer test coverage:
- **Unit Tests**: Individual functions/methods in isolation
- **Integration Tests**: Service-to-service and service-to-database interactions
- **Feature Tests**: End-to-end workflows from UI to backend
- **HMI Tests**: User interface responsiveness, accessibility, and interaction flows
Test-first methodology (TDD) is non-negotiable; tests MUST be written and approved 
before implementation begins.

### III. Database-First Design
All features MUST start with database schema design and migration planning. Schema 
changes are treated as first-class architectural decisions requiring approval from 
the database expert before any backend work begins.

### IV. Web & Mobile UI Consistency
Web interfaces MUST maintain consistent UX patterns via a shared design guide.
UI components should be modular and reusable. REST API response shapes MUST be
designed with future Flutter client consumption in mind.

**Amendment (2026-04-25)**: Flutter mobile client is deferred to v1.2+. Web-first
development is the MVP target. Flutter HMI tests are not required for Phases 1–5.

### V. Python as Primary Backend
Backend services are Python-first. All Python code follows PEP 8, type hints are 
mandatory via mypy or similar, and asyncio patterns are used for I/O-bound operations.

### VI. Testing Gates Before Deployment
No code reaches production without:
1. All unit tests passing (>80% coverage minimum)
2. Integration tests validating service contracts
3. Feature tests demonstrating complete workflows
4. HMI tests confirming UI/UX quality
5. Database migration validation in staging
Failure at any gate blocks deployment; waivers require written justification.

## Technology Stack Requirements

- **Backend**: Python 3.9+, async frameworks (FastAPI/Starlette)
- **Database**: Relational (PostgreSQL/MySQL) with migration tool (Alembic/Flyway)
- **Web**: HTML5, modern CSS, responsive design frameworks
- **Mobile**: Flutter (Dart), native platform integration — deferred to v1.2+
- **Testing**: pytest (Python), Jest/Vitest (Web), integration test runners,
  Selenium/Appium for HMI automation (Flutter/mockito: deferred to v1.2+)

## Development Workflow

1. **Feature Planning**: Involve Python, web design, Flutter, and database experts
2. **Schema Design**: Database expert creates migration plan
3. **Test Specification**: All test types drafted before implementation
4. **Implementation**: Backend (Python) → Web Frontend → Flutter Mobile
5. **Test Validation**: Execute all test layers sequentially
6. **Cross-Platform Review**: Each discipline reviews their domain
7. **Staging Deployment**: HMI tests run on staging environment
8. **Production Release**: All gates must pass

## Governance

This constitution supersedes all other practices and guides. Amendments require:
- Documented rationale with evidence/examples
- Approval from representatives of each expertise domain
- Migration plan for existing code
- Updated test guidance and automation

**Version**: 1.1.0 | **Ratified**: 2026-04-25 | **Last Amended**: 2026-04-25

### Amendment Log
- **v1.1.0 (2026-04-25)**: §I and §IV amended to defer Flutter mobile client to v1.2+.
  Rationale: web-first MVP chosen for faster delivery and <2s load time target.
  Design docs updated; API contracts remain Flutter-compatible.
