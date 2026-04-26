# API Documentation

All endpoints are prefixed with `/api`. All protected endpoints require a `Bearer` JWT token in the `Authorization` header.

---

## Rate Limits

| Endpoint Group    | Limit                  |
|-------------------|------------------------|
| Search / browse   | 1 000 requests / hour  |
| Install           | 100 installs / hour    |
| Upload / create   | 20 uploads / day       |

---

## Authentication

### `POST /api/auth/register`
Register a new user.

**Request body**
```json
{
  "email": "user@example.com",
  "password": "Str0ngP@ss",
  "username": "myusername"
}
```

**Response 201**
```json
{
  "token": "<jwt>",
  "expires_in": 3600,
  "user_id": "<uuid>",
  "token_type": "bearer"
}
```

---

### `POST /api/auth/login`
Authenticate and receive a JWT.

**Request body**
```json
{ "email": "user@example.com", "password": "Str0ngP@ss" }
```

**Response 200** – same shape as `/register`.

---

### `POST /api/auth/logout`
Invalidate the current token.

**Request body**
```json
{ "token": "<jwt>" }
```

**Response 200**
```json
{ "success": true, "message": "Logged out" }
```

---

## Agents

### `GET /api/agents`
List agents with optional filtering.

**Query params**
| Param     | Type    | Default  | Description                         |
|-----------|---------|----------|-------------------------------------|
| search    | string  | —        | Keyword filter on name/description  |
| category  | string  | —        | Exact category match                |
| author    | string  | —        | Filter by author username           |
| installed | bool    | —        | Filter to agents installed by user  |
| sort      | string  | newest   | `newest` \| `popular` \| `name`     |
| page      | int     | 1        | 1-based page number                 |
| limit     | int     | 20       | Per-page (max 100)                  |

**Response 200**
```json
{
  "agents": [ { "id": "<uuid>", "name": "...", "slug": "...", "description": "...", "category": "...", "like_count": 0, "author": { ... } } ],
  "total": 42,
  "page": 1,
  "limit": 20
}
```

---

### `GET /api/agents/{agent_id}`
Full agent detail including version list.

**Response 200** – `AgentDetailResponse` with `versions[]` array.

---

### `POST /api/agents` 🔒
Create a new agent with file upload. Requires auth.

**Content-type**: `multipart/form-data`

| Field          | Required | Description                      |
|----------------|----------|----------------------------------|
| name           | ✓        | Agent name (1–255 chars)         |
| agent_file     | ✓        | `.md` / `.txt` / `.zip`, max 5 MB|
| skills_file    |          | Optional skills file             |
| category       |          | Category string                  |
| repository_url |          | GitHub URL                       |
| license        |          | Default `MIT`                    |

**Response 201**
```json
{ "agent_id": "<uuid>", "version": "1.0.0", "message": "Agent created successfully" }
```

---

### `PUT /api/agents/{agent_id}` 🔒
Update agent metadata. Author only.

**Request body** (all optional)
```json
{ "name": "...", "description": "...", "category": "...", "repository_url": "..." }
```

**Response 200** – updated `AgentResponse`.

---

### `DELETE /api/agents/{agent_id}` 🔒
Soft-delete an agent. Author only.

**Response 204** (no body)

---

### `GET /api/agents/{agent_id}/versions`
Paginated version history.

**Query params**: `page`, `limit`

**Response 200**
```json
{ "versions": [ { "id": "<uuid>", "version_number": "1.0.0", "is_active": true, "created_at": "..." } ], "total": 5, "page": 1, "limit": 20 }
```

---

### `POST /api/agents/{agent_id}/version/{version}/rollback` 🔒
Activate a previous version. Author only.

**Response 200** – the newly-activated `AgentVersionResponse`.

---

### `POST /api/agents/{agent_id}/like` 🔒
Toggle like/favorite.

**Request body**
```json
{ "action": "like" }
```
`action` is `"like"` or `"unlike"`.

**Response 200**
```json
{ "is_favorite": true, "like_count": 12 }
```

---

### `POST /api/agents/{agent_id}/share` 🔒
Send a share email.

**Request body**
```json
{ "recipient_email": "friend@example.com", "message": "Check this out!" }
```

**Response 200**
```json
{ "success": true, "message": "Agent shared successfully" }
```

---

## Installation

### `POST /api/agents/{agent_id}/install` 🔒
Start installation.

**Request body**
```json
{ "scope": "global" }
```
`scope` is `"global"` or `"project"`.

**Response 201**
```json
{
  "installation_id": "<uuid>",
  "agent_id": "<uuid>",
  "scope": "global",
  "status": "pending",
  "script_url": "/api/agents/<id>/install/<install_id>/script"
}
```

---

### `GET /api/agents/{agent_id}/install/{install_id}` 🔒
Poll installation status.

**Response 200**
```json
{ "installation_id": "<uuid>", "agent_id": "<uuid>", "scope": "global", "status": "pending|running|success|failed", "progress": 50 }
```

---

### `PATCH /api/agents/{agent_id}/install/{install_id}` 🔒
Report installation complete.

**Request body**
```json
{ "status": "success" }
```

---

## Users

### `GET /api/users/me/favorites` 🔒
Return the current user's favorited agents.

**Response 200** – same shape as `GET /api/agents`.

---

## Error Responses

All errors follow:
```json
{ "detail": "Human-readable message" }
```

| Status | Meaning                          |
|--------|----------------------------------|
| 400    | Bad request / validation error   |
| 401    | Not authenticated                |
| 403    | Not authorised                   |
| 404    | Not found                        |
| 422    | Unprocessable entity (Pydantic)  |
| 429    | Rate limit exceeded              |
| 500    | Internal server error            |
