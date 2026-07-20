# Agents Store — Frontend

Vanilla JavaScript single-page application for discovering and managing VS Code Copilot agents.

> **No build step required.** Pure HTML, CSS, and JavaScript — just serve the files.

---

## Quick Start

### Development server (Python)

```powershell
cd frontend
python -m http.server 3000
```

Open **http://localhost:3000** in your browser.

> The frontend expects the backend API at `http://localhost:8001/api`. When accessed from another PC, it will use `http://<server-ip>:8001/api`.

---

## Project Structure

```
frontend/
├── index.html               # Main SPA entry point (Discover page)
├── styles.css               # Global stylesheet
├── components/
│   ├── edit-dialog.html     # Edit agent dialog fragment
│   ├── install-modal.html   # Install confirmation modal
│   ├── share-dialog.html    # Share agent dialog
│   └── upload-form.html     # Publish / upload form
├── js/
│   ├── app.js               # App bootstrap, API client, state
│   ├── agent-cards.js       # Agent card rendering
│   ├── agent-detail.js      # Agent detail page logic
│   ├── agent-list.js        # My Agents page (table + edit/delete)
│   ├── auth.js              # Login / register / session
│   ├── filters.js           # Category & sort filter UI
│   ├── install-modal.js     # Install modal controller
│   ├── install-status.js    # Installation progress polling
│   ├── install.js           # Install action handler
│   ├── like-button.js       # Like / unlike toggle
│   ├── pagination.js        # Pagination controls
│   ├── search.js            # Search bar handler
│   ├── share.js             # Share via email
│   ├── upload.js            # Publish agent form
│   └── version-history.js   # Version history table
└── pages/
    ├── admin.html           # Admin panel
    ├── agent-detail.html    # Agent detail view
    ├── home.html            # Home / Discover page
    ├── login.html           # Login & register
    └── manager.html         # My Agents manager
```

---

## API Configuration

The backend URL is resolved at the top of `js/app.js`:

```javascript
// Prefer the current host on port 8001, then fall back to localhost.
const API_BASE_CANDIDATES = [
    `http://${window.location.hostname}:8001/api`,
    'http://localhost:8001/api',
    'http://127.0.0.1:8001/api'
];
```

This avoids a common remote-access failure where a browser on another PC tries to call its own `localhost:8001` instead of the server host.

---

## Pages

| URL | Description |
|---|---|
| `http://localhost:3000/` | Discover agents (home) |
| `http://localhost:3000/pages/login.html` | Sign in / Register |
| `http://localhost:3000/pages/manager.html` | My Agents (requires auth) |
| `http://localhost:3000/pages/agent-detail.html?id=<id>` | Agent detail |
| `http://localhost:3000/pages/admin.html` | Admin panel (maintainers only) |

---

## Notes

- Authentication tokens are stored in `localStorage` under `auth_token`.
- All API calls include the JWT token as `Authorization: Bearer <token>` when logged in.
- The app degrades gracefully — pages load even when the backend is offline (empty state shown).
