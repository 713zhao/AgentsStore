# Frontend Quick Start Guide - Vanilla JavaScript

**Project**: VS Code Agent Manager Website  
**Frontend Technology**: HTML5 + Vanilla JavaScript + CSS (no build step required)  
**Date**: 2026-04-25

---

## Why Vanilla JavaScript?

✅ **No installation required** - built into every browser  
✅ **Fast load times** - <50KB vs Flutter Web 5-10MB  
✅ **Direct REST API integration** - native fetch() API  
✅ **Easy file handling** - FormData API for uploads  
✅ **Simple deployment** - files served directly by FastAPI  
✅ **Easier testing** - integrates with pytest backend  

---

## Setup Requirements

### What You Already Have

- ✅ VS Code installed
- ✅ Python FastAPI backend running (serves the frontend)
- ✅ Project structure in place

### What You DON'T Need to Install

- ❌ Flutter for web frontend (overkill for this project)
- ❌ npm/Node.js initially (optional, only if you want bundling later)
- ❌ Build tools (not required)
- ❌ Package managers (not required)

### Optional Tools (For Enhanced Development)

If you want professional tooling later, install these AFTER MVP:

```bash
# Optional: Package management and module bundling
npm init -y                    # Create package.json
npm install --save-dev vite    # Minimal bundler (~1MB)
npm install --save-dev vitest  # Unit test framework

# Optional: Linting and formatting
npm install --save-dev eslint prettier
```

**But these are NOT needed to start development.**

---

## File Structure

Create this structure in `frontend/` directory:

```
frontend/
├── index.html
├── pages/
│   ├── login.html
│   ├── home.html
│   ├── agent-detail.html
│   └── manager.html
├── components/
│   ├── nav.html
│   ├── install-modal.html
│   ├── upload-form.html
│   ├── edit-dialog.html
│   └── share-dialog.html
├── js/
│   ├── app.js
│   ├── api.js
│   ├── auth.js
│   ├── search.js
│   ├── filters.js
│   ├── agent-cards.js
│   ├── pagination.js
│   ├── agent-detail.js
│   ├── install.js
│   ├── upload.js
│   ├── like-button.js
│   ├── share.js
│   ├── version-history.js
│   └── utils.js
└── styles.css
```

---

## Basic HTML Template (index.html)

```html
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>VS Code Agent Manager</title>
  <link rel="stylesheet" href="/styles.css">
</head>
<body>
  <div id="app">
    <!-- Navigation will be inserted here -->
    <nav id="navbar"></nav>
    
    <!-- Main content -->
    <main id="content"></main>
    
    <!-- Modals/dialogs -->
    <div id="modals"></div>
  </div>

  <!-- No build step - just include scripts in order -->
  <script src="/js/utils.js"></script>
  <script src="/js/api.js"></script>
  <script src="/js/auth.js"></script>
  <script src="/js/app.js"></script>
</body>
</html>
```

---

## Core JavaScript Pattern

### 1. API Wrapper (js/api.js)

```javascript
class ApiClient {
  constructor() {
    this.baseURL = '/api';
  }

  getToken() {
    return localStorage.getItem('auth_token');
  }

  async request(method, path, body = null) {
    const options = {
      method,
      headers: {
        'Content-Type': 'application/json',
        'Authorization': `Bearer ${this.getToken()}`
      }
    };

    if (body) {
      options.body = JSON.stringify(body);
    }

    const response = await fetch(this.baseURL + path, options);
    
    if (response.status === 401) {
      // Token expired
      this.handleAuthError();
    }
    
    if (response.status === 429) {
      // Rate limited
      this.handleRateLimit(response);
    }

    return response.json();
  }

  get(path) { return this.request('GET', path); }
  post(path, body) { return this.request('POST', path, body); }
  put(path, body) { return this.request('PUT', path, body); }
  delete(path) { return this.request('DELETE', path); }

  handleAuthError() {
    localStorage.removeItem('auth_token');
    window.location.href = '/login.html';
  }

  handleRateLimit(response) {
    const retryAfter = response.headers.get('retry-after') || '60';
    alert(`Rate limited. Try again in ${retryAfter} seconds.`);
  }
}

const api = new ApiClient();
```

### 2. Authentication (js/auth.js)

```javascript
class AuthManager {
  async login(email, password) {
    const data = await api.post('/auth/login', { email, password });
    if (data.token) {
      localStorage.setItem('auth_token', data.token);
      localStorage.setItem('user_id', data.user_id);
      return true;
    }
    return false;
  }

  logout() {
    localStorage.removeItem('auth_token');
    localStorage.removeItem('user_id');
    window.location.href = '/login.html';
  }

  isAuthenticated() {
    return !!localStorage.getItem('auth_token');
  }

  getCurrentUserId() {
    return localStorage.getItem('user_id');
  }
}

const auth = new AuthManager();
```

### 3. Rendering Functions (js/app.js)

```javascript
async function renderHomePage() {
  const data = await api.get('/agents?page=1&limit=20');
  const html = data.agents.map(agent => `
    <div class="agent-card">
      <h3>${agent.name}</h3>
      <p>${agent.description}</p>
      <p>By ${agent.author}</p>
      <button onclick="installAgent('${agent.id}')">Install</button>
      <button onclick="likeAgent('${agent.id}')">❤️ ${agent.like_count}</button>
    </div>
  `).join('');
  
  document.getElementById('content').innerHTML = html;
}

async function installAgent(agentId) {
  const scope = prompt('Install globally or for project? (global/project)');
  const result = await api.post(`/agents/${agentId}/install`, { scope });
  alert(`Installation ${result.status}. Script URL: ${result.script_url}`);
}

// Initialize app on page load
document.addEventListener('DOMContentLoaded', () => {
  if (!auth.isAuthenticated()) {
    window.location.href = '/login.html';
    return;
  }
  renderHomePage();
});
```

---

## File Upload with Validation

```javascript
// Form HTML
const uploadHTML = `
  <form id="uploadForm">
    <input type="file" id="agentFile" accept=".md" required>
    <input type="file" id="skillsFile" accept=".md">
    <input type="file" id="toolsFile">
    <button type="submit">Upload Agent</button>
  </form>
`;

// JavaScript handler
document.getElementById('uploadForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  
  const files = {
    agent: document.getElementById('agentFile').files[0],
    skills: document.getElementById('skillsFile').files[0],
    tools: document.getElementById('toolsFile').files[0]
  };

  // Validation
  if (!files.agent) {
    alert('Agent file required');
    return;
  }

  if (!validators.fileSize(files.agent, 5)) {
    alert('Agent file must be < 5MB');
    return;
  }

  const totalSize = Object.values(files).filter(f => f).reduce((sum, f) => sum + f.size, 0);
  if (!validators.totalSize(totalSize, 15)) {
    alert('Total files must be < 15MB');
    return;
  }

  // Upload via FormData
  const formData = new FormData();
  if (files.agent) formData.append('agent', files.agent);
  if (files.skills) formData.append('skills', files.skills);
  if (files.tools) formData.append('tools', files.tools);

  try {
    const response = await fetch('/api/agents', {
      method: 'POST',
      headers: { 'Authorization': `Bearer ${auth.getToken()}` },
      body: formData
    });
    
    if (response.ok) {
      alert('Agent uploaded successfully!');
      // Redirect to agent detail page
    }
  } catch (error) {
    alert('Upload failed: ' + error.message);
  }
});
```

---

## CSS Structure (styles.css)

```css
/* Global Styles */
:root {
  --color-primary: #0078d4;
  --color-danger: #d72828;
  --spacing: 16px;
}

body {
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
  margin: 0;
  padding: var(--spacing);
  background: #f5f5f5;
}

/* Layout */
#app {
  max-width: 1200px;
  margin: 0 auto;
}

navbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: var(--spacing);
  background: white;
  border-radius: 8px;
  margin-bottom: var(--spacing);
}

/* Cards */
.agent-card {
  background: white;
  padding: var(--spacing);
  border-radius: 8px;
  margin-bottom: var(--spacing);
  box-shadow: 0 2px 4px rgba(0,0,0,0.1);
}

.agent-card h3 {
  margin: 0 0 8px 0;
}

/* Forms */
input, button {
  padding: 8px 12px;
  border: 1px solid #ddd;
  border-radius: 4px;
  font-size: 14px;
}

button {
  background: var(--color-primary);
  color: white;
  border: none;
  cursor: pointer;
}

button:hover {
  opacity: 0.9;
}

/* Responsive */
@media (max-width: 768px) {
  #app {
    padding: 8px;
  }
  
  .agent-card {
    padding: 12px;
  }
}
```

---

## Testing Without a Build Tool

```bash
# Test a single page by opening in browser
# (if backend is running on localhost:8000)
open http://localhost:8000/index.html

# Or test via curl
curl http://localhost:8000/api/agents

# Later, add testing with pytest
pytest tests/integration/test_auth.py
```

---

## No Build Step - Direct Deployment

When ready to deploy:

1. Backend (FastAPI) serves the frontend files directly
2. No compilation or bundling needed
3. Deploy frontend files to server:
   ```bash
   cp -r frontend/* /path/to/deployed/server/static/
   ```

---

## When to Consider a Build Tool (Phase 2+)

Later, if your frontend grows, add Vite for:
- Module bundling (import/export)
- Asset minification
- Dev server with hot reload
- Code splitting

But this is **NOT needed for MVP**. Start simple with vanilla JS.

---

## Summary

✅ **To start developing frontend:**
1. No installation needed
2. Create HTML/JS/CSS files in `frontend/` directory
3. Start backend server: `python -m uvicorn main:app --reload`
4. Open browser to `http://localhost:8000`
5. Write vanilla JavaScript modules
6. Test by opening pages in browser

✅ **This approach:**
- Ships faster (no build step)
- Achieves <2s load time goal
- Simpler to debug
- Easier to test with backend
- Familiar to web developers

✅ **No Flutter Web needed** - vanilla JS is the right choice for this project.

---

**Next Steps**: Begin Phase 1 setup tasks (T001-T010) - directory structure and backend configuration
