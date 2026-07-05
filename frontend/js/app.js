/**
 * Agent Manager Frontend Application
 * Vanilla JavaScript SPA for VS Code Agent Discovery and Management
 */

// API Configuration - detect backend URL dynamically
// Use the same host but port 8001 for the API backend
const API_BASE_URL = `http://${window.location.hostname}:8001/api`;
const API_TIMEOUT = 30000;

// State Management
const state = {
    currentPage: "discoverPage",
    currentUser: null,
    agents: [],
    filteredAgents: [],
    selectedAgent: null,
    isAuthenticated: false,
};

// ============================================================
// API Client
// ============================================================

class APIClient {
    constructor(baseURL) {
        this.baseURL = baseURL;
    }

    async request(endpoint, options = {}) {
        const url = `${this.baseURL}${endpoint}`;
        const headers = {
            "Content-Type": "application/json",
            ...options.headers,
        };

        // Add auth token if available
        const token = localStorage.getItem("auth_token");
        if (token) {
            headers["Authorization"] = `Bearer ${token}`;
        }

        const config = {
            ...options,
            headers,
        };

        try {
            const response = await Promise.race([
                fetch(url, config),
                new Promise((_, reject) =>
                    setTimeout(() => reject(new Error("Request timeout")), API_TIMEOUT)
                ),
            ]);

            if (!response.ok) {
                if (response.status === 401) {
                    handleUnauthorized();
                }
                // Include response body so callers can parse validation errors (422)
                let errorBody;
                try { errorBody = await response.text(); } catch (_) { errorBody = ''; }
                const err = new Error(errorBody || `API Error: ${response.status} ${response.statusText}`);
                err.status = response.status;
                throw err;
            }

            return await response.json();
        } catch (error) {
            console.error("API Request Failed:", error);
            throw error;
        }
    }

    async get(endpoint, options = {}) {
        return this.request(endpoint, { method: "GET", ...options });
    }

    async post(endpoint, data, options = {}) {
        return this.request(endpoint, { method: "POST", body: JSON.stringify(data), ...options });
    }

    async put(endpoint, data, options = {}) {
        return this.request(endpoint, { method: "PUT", body: JSON.stringify(data), ...options });
    }

    async delete(endpoint, options = {}) {
        return this.request(endpoint, { method: "DELETE", ...options });
    }

    async uploadFile(endpoint, formData, options = {}) {
        const headers = {
            ...options.headers,
        };

        // Add auth token if available
        const token = localStorage.getItem("auth_token");
        if (token) {
            headers["Authorization"] = `Bearer ${token}`;
        }

        const response = await fetch(`${this.baseURL}${endpoint}`, {
            method: "POST",
            headers,
            body: formData,
            ...options,
        });

        if (!response.ok) {
            let errBody = '';
            try { errBody = await response.text(); } catch (_) {}
            throw new Error(errBody || `Upload failed: ${response.status} ${response.statusText}`);
        }

        return await response.json();
    }
}

const api = new APIClient(API_BASE_URL);

// ============================================================
// Authentication
// ============================================================

async function signIn(identifier, password) {
    try {
        const response = await api.post("/auth/login", { identifier, password });
        localStorage.setItem("auth_token", response.token);
        localStorage.setItem("user_id", response.user_id);
        const username = response.username || identifier;
        localStorage.setItem("auth_username", username);
        localStorage.setItem("auth_user", JSON.stringify({ userId: response.user_id, username, expiresAt: Date.now() + (response.expires_in || 86400) * 1000 }));
        state.currentUser = { id: response.user_id, username };
        state.isAuthenticated = true;
        updateAuthUI();
        closeModal();
        navigateTo("discoverPage");
        showNotification("Signed in successfully!", "success");
    } catch (error) {
        if (error.status === 404 || (error.message && error.message.includes("USER_NOT_FOUND"))) {
            // No account for this identifier — switch to sign-up with prefill
            const isEmail = identifier.includes("@");
            showSignUpForm(isEmail ? identifier : "", !isEmail ? identifier : "");
            showNotification(`No account for "${identifier}" — please create one.`, "info");
        } else {
            showNotification("Sign in failed: " + error.message, "error");
        }
    }
}

async function signUp(email, password, username) {
    try {
        const response = await api.post("/auth/register", { email, password, username });
        // Auto-login after registration
        localStorage.setItem("auth_token", response.token);
        localStorage.setItem("user_id", response.user_id);
        const resolvedUsername = response.username || username;
        localStorage.setItem("auth_username", resolvedUsername);
        localStorage.setItem("auth_user", JSON.stringify({ userId: response.user_id, username: resolvedUsername, expiresAt: Date.now() + (response.expires_in || 86400) * 1000 }));
        state.currentUser = { id: response.user_id, username: resolvedUsername };
        state.isAuthenticated = true;
        updateAuthUI();
        closeModal();
        navigateTo("discoverPage");
        showNotification("Account created! Welcome to UX Agents Store.", "success");
    } catch (error) {
        let msg = error.message;
        try {
            const body = JSON.parse(error.message);
            if (body.detail && Array.isArray(body.detail)) {
                msg = body.detail.map(d => d.msg.replace(/^Value error, /, '')).join('. ');
            } else if (typeof body.detail === 'string') {
                msg = body.detail;
            }
        } catch (_) { /* use raw message */ }
        showNotification(msg, "error");
    }
}

function signOut() {
    localStorage.removeItem("auth_token");
    localStorage.removeItem("user_id");
    localStorage.removeItem("auth_user");
    localStorage.removeItem("auth_username");
    sessionStorage.removeItem("auth_token");
    sessionStorage.removeItem("user_id");
    sessionStorage.removeItem("auth_user");
    sessionStorage.removeItem("auth_username");
    state.currentUser = null;
    state.isAuthenticated = false;
    updateAuthUI();
    navigateTo("discoverPage");
    showNotification("Signed out successfully", "success");
}

function handleUnauthorized() {
    state.isAuthenticated = false;
    localStorage.removeItem("auth_token");
    updateAuthUI();
    showModal();
}

function updateAuthUI() {
    const isAuth = state.isAuthenticated;
    const username = state.currentUser && state.currentUser.username ? state.currentUser.username : '';
    const initial = username ? username[0].toUpperCase() : '?';

    // Sidebar auth link
    const authLink = document.getElementById('authLink');
    if (authLink) {
        const span = authLink.querySelector('span');
        if (isAuth) {
            authLink.dataset.action = 'signout';
            if (span) span.textContent = username || 'Sign Out';
            authLink.onclick = (e) => { e.preventDefault(); signOut(); };
        } else {
            if (span) span.textContent = 'Sign In';
            authLink.onclick = (e) => { e.preventDefault(); showModal(); };
        }
    }

    // Topbar auth link (mobile)
    const topbarAuthLink = document.getElementById('topbarAuthLink');
    if (topbarAuthLink) {
        if (isAuth) {
            topbarAuthLink.outerHTML = `<span class="user-avatar" id="topbarAuthLink" title="${escapeHtml(username)}" onclick="signOut()">${initial}</span>`;
        } else {
            // Restore as link if it was swapped to span
            const existing = document.getElementById('topbarAuthLink');
            if (existing && existing.tagName !== 'A') {
                existing.outerHTML = '<a href="#" class="topbar-auth" id="topbarAuthLink">Sign In</a>';
            }
            const link = document.getElementById('topbarAuthLink');
            if (link) { link.textContent = 'Sign In'; link.onclick = (e) => { e.preventDefault(); showModal(); }; }
        }
    }

    // Nav avatar for navbar pages (home.html, manager.html, agent-detail.html)
    const authNavBtn = document.getElementById('authNavBtn');
    if (authNavBtn) {
        if (isAuth) {
            authNavBtn.innerHTML = `<span class="user-avatar" title="${escapeHtml(username)}">${initial}</span>`;
            authNavBtn.onclick = (e) => { e.preventDefault(); signOut(); };
        } else {
            authNavBtn.textContent = 'Sign In';
            authNavBtn.onclick = (e) => { e.preventDefault(); window.location.href = '/pages/login.html'; };
        }
    }

    // My Agents nav link visibility
    const managerLink = document.getElementById('managerLink');
    if (managerLink) managerLink.style.display = isAuth ? 'inline' : 'none';
}

// ============================================================
// Navigation
// ============================================================

/**
 * Returns the current user's username from the most reliable available source:
 * state > localStorage auth_user > JWT token payload (decoded locally, no verify).
 */
function _getCurrentUsername() {
    if (state.currentUser && state.currentUser.username) return state.currentUser.username;
    // Most reliable flat key stored at login
    const _direct = localStorage.getItem('auth_username') || sessionStorage.getItem('auth_username');
    if (_direct) return _direct;
    try {
        const _au = JSON.parse(localStorage.getItem('auth_user') || sessionStorage.getItem('auth_user') || 'null');
        if (_au && _au.username) return _au.username;
    } catch (_) {}
    try {
        const _tok = localStorage.getItem('auth_token') || sessionStorage.getItem('auth_token');
        if (_tok) {
            const _b64 = _tok.split('.')[1].replace(/-/g, '+').replace(/_/g, '/');
            const _padded = _b64 + '=='.slice(0, (4 - _b64.length % 4) % 4);
            const _payload = JSON.parse(atob(_padded));
            if (_payload && _payload.username) return _payload.username;
        }
    } catch (_) {}
    return '';
}

function navigateTo(page) {
    // Hide all pages
    document.querySelectorAll(".page").forEach((p) => p.classList.remove("active"));

    // Show selected page
    const selectedPage = document.getElementById(page);
    if (selectedPage) {
        selectedPage.classList.add("active");
        state.currentPage = page;

        // Load page data
        if (page === "discoverPage") {
            loadAgents();
        } else if (page === "myAgentsPage") {
            if (!state.isAuthenticated) {
                showModal();
                navigateTo("discoverPage");
                return;
            }
            loadMyAgents();
        } else if (page === "publishPage") {
            if (!state.isAuthenticated) {
                showModal();
                navigateTo("discoverPage");
                return;
            }
            // Pre-fill contributors with current user immediately
            const _curUsername = _getCurrentUsername();
            setContributors(_curUsername ? [_curUsername] : ['']);
        }
    }

    window.scrollTo(0, 0);
}

// ============================================================
// Agent Discovery — uses modular helpers (search.js, filters.js, agent-cards.js, pagination.js)
// ============================================================

/** Default page size for agent listings. */
const PAGE_SIZE = 20;

/**
 * Core load function called by search / filter / pagination modules.
 * Reads current state from AgentSearch, AgentFilters, AgentPagination
 * and fetches from the API.
 */
async function loadAgents() {
    if (!window.AgentCards) return; // not on a page with agent cards

    window.AgentCards.showLoading();

    // Wait for collection to load first if user is authenticated
    const token = localStorage.getItem('auth_token');
    if (token && window.loadCollectionData) {
        try {
            await window.loadCollectionData();
        } catch (err) {
            console.warn('Failed to load collection before rendering agents:', err);
        }
    }

    const search = window.AgentSearch ? window.AgentSearch.getSearchTerm() : '';
    const category = window.AgentFilters ? window.AgentFilters.getCategory() : '';
    const sort = window.AgentFilters ? window.AgentFilters.getSortOrder() : 'newest';
    const page = window.AgentPagination ? window.AgentPagination.getCurrentPage() : 1;

    const params = new URLSearchParams();
    if (search) params.set('search', search);
    if (category) params.set('category', category);
    if (sort) params.set('sort', sort);
    params.set('page', String(page));
    params.set('limit', String(PAGE_SIZE));

    try {
        const headers = { 'Content-Type': 'application/json' };
        if (token) headers['Authorization'] = `Bearer ${token}`;

        const response = await fetch(`${API_BASE_URL}/agents?${params.toString()}`, { headers });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);

        const data = await response.json();
        const agents = data.agents || [];
        const total = data.total || 0;

        state.agents = agents;
        state.filteredAgents = agents;

        window.AgentCards.renderAgents(agents);
        if (window.AgentPagination) {
            window.AgentPagination.renderPagination(page, total, PAGE_SIZE);
        }
    } catch (error) {
        console.error('Failed to load agents:', error);
        window.AgentCards.renderError('Failed to load agents. Please try again later.');
    }
}

/** Legacy compatibility — still works if called directly from non-modular code. */
function searchAgents() {
    if (window.AgentSearch) {
        if (window.AgentPagination) window.AgentPagination.resetPage();
        loadAgents();
    }
}

async function installAgent(agentId, agentName) {
    if (!state.isAuthenticated) {
        showModal();
        return;
    }
    if (window.InstallModal && window.InstallModal.open) {
        window.InstallModal.open(agentId, agentName || 'this agent');
    }
}

/** Toggle like on an agent card. */
async function toggleLikeOnCard(agentId, btn) {
    if (!state.isAuthenticated) { showModal(); return; }
    const token = localStorage.getItem('auth_token');
    const currentlyLiked = btn.dataset.liked === 'true';
    const action = currentlyLiked ? 'unlike' : 'like';
    try {
        const r = await fetch(`${API_BASE_URL}/agents/${agentId}/like`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
            body: JSON.stringify({ action }),
        });
        if (r.ok) {
            const data = await r.json();
            btn.dataset.liked = data.is_favorite ? 'true' : 'false';
            btn.textContent = data.is_favorite ? `♥ ${data.like_count}` : `♡ ${data.like_count}`;
            btn.style.color = data.is_favorite ? '#e74c3c' : '';
        } else if (r.status === 401) {
            handleUnauthorized();
        }
    } catch { /* silent failure */ }
}

/** Render a minimal markdown string to safe HTML (headings, lists, bold, inline code). */
function _renderMarkdownInSpa(md) {
    if (!md) return '<p>No documentation available.</p>';
    const _e = (s) => String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
    const lines = md.split('\n');
    const out = []; let inCode = false; let inList = false;
    for (const line of lines) {
        if (line.startsWith('```')) {
            if (inList) { out.push('</ul>'); inList = false; }
            inCode ? out.push('</code></pre>') : out.push('<pre><code>');
            inCode = !inCode; continue;
        }
        if (inCode) { out.push(_e(line)); continue; }
        if (line.startsWith('### ')) { if(inList){out.push('</ul>');inList=false;} out.push(`<h3>${_e(line.slice(4))}</h3>`); continue; }
        if (line.startsWith('## '))  { if(inList){out.push('</ul>');inList=false;} out.push(`<h2>${_e(line.slice(3))}</h2>`); continue; }
        if (line.startsWith('# '))   { if(inList){out.push('</ul>');inList=false;} out.push(`<h1>${_e(line.slice(2))}</h1>`); continue; }
        if (line.startsWith('- ') || line.startsWith('* ')) {
            if (!inList) { out.push('<ul>'); inList = true; }
            out.push(`<li>${_e(line.slice(2)).replace(/\*\*(.+?)\*\*/g,'<strong>$1</strong>').replace(/`([^`]+)`/g,'<code>$1</code>')}</li>`);
            continue;
        }
        if (inList) { out.push('</ul>'); inList = false; }
        if (!line.trim()) { out.push('<br>'); continue; }
        out.push(`<p>${_e(line).replace(/\*\*(.+?)\*\*/g,'<strong>$1</strong>').replace(/`([^`]+)`/g,'<code>$1</code>')}</p>`);
    }
    if (inList) out.push('</ul>');
    if (inCode) out.push('</code></pre>');
    return out.join('\n');
}

/** Open the detail view for an agent within the SPA. */
async function showAgentDetail(agentId) {
    navigateTo('agentDetailPage');
    const container = document.getElementById('agentDetailContent');
    if (!container) return;
    container.innerHTML = '<div class="loading"><div class="spinner"></div><p>Loading agent…</p></div>';

    try {
        const token = localStorage.getItem('auth_token');
        const headers = { 'Content-Type': 'application/json' };
        if (token) headers['Authorization'] = `Bearer ${token}`;
        const r = await fetch(`${API_BASE_URL}/agents/${encodeURIComponent(agentId)}`, { headers });
        if (!r.ok) { container.innerHTML = '<p class="error-message">Agent not found.</p>'; return; }
        const a = await r.json();

        const _e = (s) => String(s == null ? '' : s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
        const contributors = Array.isArray(a.contributors) && a.contributors.length > 0
            ? a.contributors.map(_e).join(', ')
            : (a.author ? _e(a.author.username || a.author.email || '') : '');
        const repoHtml = a.repository_url
            ? `<a href="${_e(a.repository_url)}" target="_blank" rel="noopener" class="btn btn-sm btn-secondary">View Repository ↗</a>`
            : '';
        const liked = false; // default; we don't have per-user state on load
        const likes = Number(a.like_count) || 0;

        container.innerHTML = `
<div class="detail-view">
  <div class="detail-header">
    <div class="detail-header-main">
      <h1 class="detail-title">${_e(a.name || '')}</h1>
      ${a.category ? `<span class="category badge">${_e(a.category)}</span>` : ''}
    </div>
    <div class="detail-header-actions">
      <button class="btn btn-primary" onclick="installAgent('${_e(a.id)}', '${_e(a.name)}')">Install</button>
      <button id="spaLikeBtn" class="like-btn" data-id="${_e(a.id)}" data-liked="false"
        onclick="toggleLikeOnCard('${_e(a.id)}', this)">♡ ${likes}</button>
      ${repoHtml}
    </div>
  </div>

  <div class="detail-meta">
    ${contributors ? `<span class="detail-meta-item">👤 ${contributors}</span>` : ''}
    ${a.category ? `<span class="detail-meta-item">🏷 ${_e(a.category)}</span>` : ''}
    ${a.license ? `<span class="detail-meta-item">📄 ${_e(a.license)}</span>` : ''}
  </div>

  <section class="detail-section">
    <h2>Description</h2>
    <p>${_e(a.description || 'No description provided.')}</p>
  </section>

  ${(() => {
    const manualContent = a.manual ? _renderMarkdownInSpa(a.manual) : '<p style="color:var(--text-muted);font-style:italic">No user manual provided.</p>';
    return `<section class="detail-section">
    <h2>User Manual</h2>
    <div class="detail-manual">${manualContent}</div>
  </section>`;
  })()}

  ${Array.isArray(a.versions) && a.versions.length ? `<section class="detail-section">
    <h2>Version History</h2>
    <table class="version-table">
      <thead><tr><th>Version</th><th>Released</th><th>Status</th></tr></thead>
      <tbody>${a.versions.map(v => `<tr>
        <td>${_e(v.version_number)}</td>
        <td>${v.created_at ? new Date(v.created_at).toLocaleDateString() : '—'}</td>
        <td>${v.is_active ? '<span class="badge">Active</span>' : '<span class="badge badge-inactive">Inactive</span>'}</td>
      </tr>`).join('')}</tbody>
    </table>
  </section>` : ''}

  <section class="detail-section">
    <h2>Comments</h2>
    <div id="detailCommentsList" class="detail-comments-list">
      <p class="comments-loading">Loading comments…</p>
    </div>
    <div id="detailAddComment"></div>
  </section>
</div>`;
        // Load comments async after HTML is stamped
        _loadDetailComments(agentId);
    } catch (err) {
        console.error('Failed to load agent detail:', err);
        container.innerHTML = '<p class="error-message">Failed to load agent details. Please try again.</p>';
    }
}

async function _loadDetailComments(agentId) {
    const listEl = document.getElementById('detailCommentsList');
    const formEl = document.getElementById('detailAddComment');
    if (!listEl) return;

    const isLoggedIn = !!localStorage.getItem('auth_token');
    if (formEl) {
        formEl.innerHTML = isLoggedIn
            ? `<form class="detail-comment-form" onsubmit="_postDetailComment(event, '${agentId}')">
                <textarea id="detailCommentInput" class="comment-textarea" placeholder="Write your comment…" rows="3" maxlength="2000" required></textarea>
                <button type="submit" class="btn btn-primary btn-sm" style="margin-top:8px">Post Comment</button>
               </form>`
            : `<p class="comments-login-prompt" style="margin-top:0.75rem">Please <a href="#" onclick="openModal(); return false;">sign in</a> to leave a comment.</p>`;
    }

    try {
        const res = await fetch(`${API_BASE_URL}/agents/${encodeURIComponent(agentId)}/comments`);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const items = await res.json();
        listEl.innerHTML = items.length === 0
            ? '<p class="comments-empty">No comments yet. Be the first!</p>'
            : items.map(c => `
                <div class="comment-item">
                    <div class="comment-meta">
                        <span class="comment-author">${escapeHtml(c.author_username || 'Anonymous')}</span>
                        <span class="comment-date">${new Date(c.created_at).toLocaleDateString()}</span>
                    </div>
                    <p class="comment-content">${escapeHtml(c.content)}</p>
                </div>`).join('');
    } catch (err) {
        listEl.innerHTML = '<p class="error-message">Failed to load comments.</p>';
    }
}

async function _postDetailComment(event, agentId) {
    event.preventDefault();
    const input = document.getElementById('detailCommentInput');
    if (!input) return;
    const content = input.value.trim();
    if (!content) return;
    try {
        const token = localStorage.getItem('auth_token');
        const res = await fetch(`${API_BASE_URL}/agents/${encodeURIComponent(agentId)}/comments`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
            body: JSON.stringify({ content }),
        });
        if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            throw new Error(err.detail || `HTTP ${res.status}`);
        }
        input.value = '';
        await _loadDetailComments(agentId);
    } catch (err) {
        showNotification('Failed to post comment: ' + err.message, 'error');
    }
}

// ============================================================
// User Agents Management
// ============================================================

async function loadMyAgents() {
    showLoadingSpinner(true);
    const token = localStorage.getItem('auth_token') || sessionStorage.getItem('auth_token');
    const headers = token ? { 'Authorization': `Bearer ${token}` } : {};
    try {
        // Fetch authored agents and collection agents in parallel
        const [authoredRes, collectionRes] = await Promise.all([
            fetch(`${API_BASE_URL}/agents/me?page=1&limit=100`, { headers }),
            fetch(`${API_BASE_URL}/agents/collection/my-agents?page=1&limit=100`, { headers }),
        ]);

        let agents = [];
        let authoredIds = new Set();
        if (authoredRes.ok) {
            const data = await authoredRes.json();
            agents = agents.concat(data.agents || []);
            authoredIds = new Set((data.agents || []).map(a => a.id));
        }
        if (collectionRes.ok) {
            const data = await collectionRes.json();
            const newAgents = (data.agents || []).filter(a => !authoredIds.has(a.id));
            // Tag collection-only agents so we can show the right buttons
            newAgents.forEach(a => { a._collectionOnly = true; });
            agents = agents.concat(newAgents);
        }

        const list = document.getElementById('myAgentsList');
        const installAllBtn = document.getElementById('spaInstallAllBtn');

        if (agents.length === 0) {
            if (installAllBtn) installAllBtn.style.display = 'none';
            list.innerHTML = '<p style="color:var(--text-muted)">No agents yet. Click <strong>+ Publish New Agent</strong> to upload one, or add agents from the Discover page.</p>';
        } else {
            if (installAllBtn) {
                installAllBtn.style.display = 'inline-flex';
                installAllBtn.onclick = _handleSpaInstallAll;
            }
            list.innerHTML = agents.map(agent => {
                const isOwned = !agent._collectionOnly;
                const actionBtns = isOwned
                    ? `<button class="btn btn-secondary" onclick="editAgent('${agent.id}')">Edit</button>
                       <button class="btn btn-danger" onclick="deleteAgent('${agent.id}')">Delete</button>`
                    : `<button class="btn btn-ghost" onclick="removeFromCollection('${agent.id}')">Remove</button>`;
                return `
                <div class="agent-item" id="agent-item-${agent.id}">
                    <div style="flex:1;min-width:0">
                        <h3 style="margin:0 0 0.25rem">${escapeHtml(agent.name)}</h3>
                        <p style="margin:0 0 0.5rem;color:var(--text-muted);font-size:0.875rem">${escapeHtml((agent.description || '').substring(0, 100))}${(agent.description || '').length > 100 ? '\u2026' : ''}</p>
                        ${agent.author ? `<small style="color:var(--text-muted)">by ${escapeHtml(agent.author.username)}</small>` : ''}
                    </div>
                    <div style="display:flex;gap:0.5rem;flex-shrink:0">
                        ${actionBtns}
                    </div>
                </div>`;
            }).join('');
        }
    } catch (error) {
        showNotification('Failed to load your agents', 'error');
    } finally {
        showLoadingSpinner(false);
    }
}

async function _handleSpaInstallAll() {
    const token = localStorage.getItem('auth_token') || sessionStorage.getItem('auth_token');
    if (!token) { showModal(); return; }
    try {
        const resp = await fetch(`${API_BASE_URL}/agents/batch-download/zip`, {
            headers: { 'Authorization': `Bearer ${token}` },
        });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const blob = await resp.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url; a.download = 'my-agents.zip'; a.click();
        setTimeout(() => URL.revokeObjectURL(url), 5000);
    } catch (err) {
        showNotification('Download failed: ' + err.message, 'error');
    }
}

async function deleteAgent(agentId) {
    if (!confirm('Delete this agent? This cannot be undone.')) return;
    try {
        const token = localStorage.getItem('auth_token');
        const res = await fetch(`${API_BASE_URL}/agents/${encodeURIComponent(agentId)}`, {
            method: 'DELETE',
            headers: token ? { 'Authorization': `Bearer ${token}` } : {},
        });
        if (!res.ok && res.status !== 204) {
            const err = await res.json().catch(() => ({}));
            throw new Error(err.detail || `HTTP ${res.status}`);
        }
        showNotification('Agent deleted successfully.', 'success');
        loadMyAgents();
    } catch (err) {
        showNotification('Delete failed: ' + err.message, 'error');
    }
}

async function removeFromCollection(agentId) {
    if (!confirm('Remove this agent from your list? The agent will still be available in Discover.')) return;
    try {
        const token = localStorage.getItem('auth_token') || sessionStorage.getItem('auth_token');
        const res = await fetch(`${API_BASE_URL}/agents/${encodeURIComponent(agentId)}/remove`, {
            method: 'DELETE',
            headers: token ? { 'Authorization': `Bearer ${token}` } : {},
        });
        if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            throw new Error(err.detail || `HTTP ${res.status}`);
        }
        // Remove the row instantly without reloading the whole list
        const row = document.getElementById(`agent-item-${agentId}`);
        if (row) row.remove();
        // Hide Install All if list is now empty
        const list = document.getElementById('myAgentsList');
        if (list && !list.querySelector('.agent-item')) {
            const btn = document.getElementById('spaInstallAllBtn');
            if (btn) btn.style.display = 'none';
            list.innerHTML = '<p style="color:var(--text-muted)">No agents yet. Click <strong>+ Publish New Agent</strong> to upload one, or add agents from the Discover page.</p>';
        }
        showNotification('Removed from your list.', 'success');
    } catch (err) {
        showNotification('Remove failed: ' + err.message, 'error');
    }
}

async function editAgent(agentId) {
    try {
        const token = localStorage.getItem('auth_token');
        const headers = { 'Content-Type': 'application/json' };
        if (token) headers['Authorization'] = `Bearer ${token}`;
        const res = await fetch(`${API_BASE_URL}/agents/${encodeURIComponent(agentId)}`, { headers });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const agent = await res.json();

        document.getElementById('editAgentId').value = agent.id;
        document.getElementById('editAgentName').value = agent.name || '';
        document.getElementById('editAgentDescription').value = agent.description || '';
        document.getElementById('editAgentCategory').value = agent.category || '';
        document.getElementById('editAgentRepo').value = agent.repository_url || '';

        const modal = document.getElementById('editAgentModal');
        modal.style.display = 'flex';
    } catch (err) {
        showNotification('Could not load agent data: ' + err.message, 'error');
    }
}

function closeEditAgentModal() {
    document.getElementById('editAgentModal').style.display = 'none';
}

async function submitEditAgent(event) {
    event.preventDefault();
    const agentId = document.getElementById('editAgentId').value;
    const body = {
        name: document.getElementById('editAgentName').value.trim(),
        description: document.getElementById('editAgentDescription').value.trim() || null,
        category: document.getElementById('editAgentCategory').value || null,
        repository_url: document.getElementById('editAgentRepo').value.trim() || null,
    };
    try {
        const token = localStorage.getItem('auth_token');
        const headers = { 'Content-Type': 'application/json' };
        if (token) headers['Authorization'] = `Bearer ${token}`;
        const res = await fetch(`${API_BASE_URL}/agents/${encodeURIComponent(agentId)}`, {
            method: 'PUT',
            headers,
            body: JSON.stringify(body),
        });
        if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            throw new Error(err.detail || `HTTP ${res.status}`);
        }
        showNotification('Agent updated successfully.', 'success');
        closeEditAgentModal();
        loadMyAgents();
    } catch (err) {
        showNotification('Update failed: ' + err.message, 'error');
    }
}

// ============================================================
// Comments
// ============================================================

let _commentsAgentId = null;

async function openCommentsModal(agentId, agentName) {
    _commentsAgentId = agentId;
    document.getElementById('commentsModalTitle').textContent = `Comments — ${agentName}`;
    document.getElementById('commentContent').value = '';
    document.getElementById('commentsModal').style.display = 'flex';

    const isLoggedIn = !!localStorage.getItem('auth_token');
    document.getElementById('commentForm').style.display = isLoggedIn ? 'block' : 'none';
    document.getElementById('commentsLoginPrompt').style.display = isLoggedIn ? 'none' : 'block';

    await loadComments(agentId);
}

function closeCommentsModal() {
    document.getElementById('commentsModal').style.display = 'none';
    _commentsAgentId = null;
}

async function loadComments(agentId) {
    const list = document.getElementById('commentsList');
    list.innerHTML = '<p class="comments-loading">Loading comments…</p>';
    try {
        const res = await fetch(`${API_BASE_URL}/agents/${encodeURIComponent(agentId)}/comments`);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const comments = await res.json();
        if (comments.length === 0) {
            list.innerHTML = '<p class="comments-empty">No comments yet. Be the first!</p>';
        } else {
            list.innerHTML = comments.map(c => `
                <div class="comment-item">
                    <div class="comment-meta">
                        <span class="comment-author">${escapeHtml(c.author_username || 'Anonymous')}</span>
                        <span class="comment-date">${new Date(c.created_at).toLocaleDateString()}</span>
                    </div>
                    <p class="comment-content">${escapeHtml(c.content)}</p>
                </div>
            `).join('');
        }
    } catch (err) {
        list.innerHTML = '<p class="error-message">Failed to load comments.</p>';
    }
}

async function submitComment(event) {
    event.preventDefault();
    if (!_commentsAgentId) return;
    const content = document.getElementById('commentContent').value.trim();
    if (!content) return;
    try {
        const token = localStorage.getItem('auth_token');
        const res = await fetch(`${API_BASE_URL}/agents/${encodeURIComponent(_commentsAgentId)}/comments`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${token}`,
            },
            body: JSON.stringify({ content }),
        });
        if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            throw new Error(err.detail || `HTTP ${res.status}`);
        }
        document.getElementById('commentContent').value = '';
        await loadComments(_commentsAgentId);
        // Update the comment count button on the agent card immediately
        const _card = document.querySelector(`[data-agent-id="${_commentsAgentId}"]`);
        if (_card) {
            const _btn = _card.querySelector('.comment-count-btn');
            if (_btn) {
                const _cur = parseInt(_btn.textContent.replace('💬', '').trim()) || 0;
                _btn.textContent = `💬 ${_cur + 1}`;
                _btn.setAttribute('aria-label', `${_cur + 1} comments`);
            }
        }
        const _agentIdx = state.agents.findIndex(a => String(a.id) === String(_commentsAgentId));
        if (_agentIdx !== -1) state.agents[_agentIdx].comment_count = (state.agents[_agentIdx].comment_count || 0) + 1;
    } catch (err) {
        showNotification('Failed to post comment: ' + err.message, 'error');
    }
}

// ============================================================
// Agent Publishing
// ============================================================

/** Show/hide the Analyze button whenever the agent file input changes */
function onAgentFileChange(file) {
    const btn = document.getElementById('analyzeBtn');
    if (btn) btn.style.display = file ? 'inline-flex' : 'none';
    // Reset analysis status when a new file is chosen
    const statusEl = document.getElementById('analyzeStatus');
    if (statusEl) { statusEl.style.display = 'none'; statusEl.className = 'analyze-status'; }
    document.getElementById('publishFormFields').style.display = 'none';
}

/** Update display of selected skill files */
/** Get folder name from skill files (webkitdirectory) */
function _getSkillFolderName() {
    const input = document.getElementById('skillFiles');
    const files = Array.from(input.files || []);
    if (files.length === 0) return null;
    // Folder name is the first path component
    const firstPath = files[0].webkitRelativePath || '';
    const folderName = firstPath.split('/')[0];
    return folderName || null;
}

/** Get folder name from tool files (webkitdirectory) */
function _getToolFolderName() {
    const input = document.getElementById('toolFiles');
    const files = Array.from(input.files || []);
    if (files.length === 0) return null;
    // Folder name is the first path component
    const firstPath = files[0].webkitRelativePath || '';
    const folderName = firstPath.split('/')[0];
    return folderName || null;
}

function updateSkillFilesDisplay() {
    const input = document.getElementById('skillFiles');
    const display = document.getElementById('skillFilesSelected');
    const files = Array.from(input.files || []);
    
    if (files.length === 0) {
        display.textContent = '';
    } else {
        const folderName = _getSkillFolderName();
        const count = files.length;
        display.innerHTML = `<strong>Folder:</strong> ${folderName} <span style="color:var(--text-muted)">(${count} file${count !== 1 ? 's' : ''})</span> <button type="button" class="btn-link" onclick="clearSkillFiles();" style="margin-left:8px">Clear</button>`;
    }
}

/** Update display of selected tool files */
function updateToolFilesDisplay() {
    const input = document.getElementById('toolFiles');
    const display = document.getElementById('toolFilesSelected');
    const files = Array.from(input.files || []);
    
    if (files.length === 0) {
        display.textContent = '';
    } else {
        const folderName = _getToolFolderName();
        const count = files.length;
        display.innerHTML = `<strong>Folder:</strong> ${folderName} <span style="color:var(--text-muted)">(${count} file${count !== 1 ? 's' : ''})</span> <button type="button" class="btn-link" onclick="clearToolFiles();" style="margin-left:8px">Clear</button>`;
    }
}

/** Clear skill files and update display */
function clearSkillFiles() {
    document.getElementById('skillFiles').value = '';
    updateSkillFilesDisplay();
    checkAndShowFormFields();
}

/** Clear tool files and update display */
function clearToolFiles() {
    document.getElementById('toolFiles').value = '';
    updateToolFilesDisplay();
    checkAndShowFormFields();
}

/** Check if any files are selected and show appropriate UI */
function checkAndShowFormFields() {
    const agentFile = document.getElementById('agentFile');
    const skillFiles = _getSkillFiles();
    const toolFiles = _getToolFiles();
    
    const hasAgentFile = agentFile && agentFile.files && agentFile.files[0];
    const hasSkillOrTools = skillFiles.length > 0 || toolFiles.length > 0;
    const hasAnyFile = hasAgentFile || hasSkillOrTools;
    
    const fieldsEl = document.getElementById('publishFormFields');
    const analyzeBtn = document.getElementById('analyzeBtn');
    
    if (!hasAnyFile) {
        // No files selected - hide everything
        fieldsEl.style.display = 'none';
        if (analyzeBtn) analyzeBtn.style.display = 'none';
    } else {
        // Files selected - always show Analyze button, hide form until analysis
        if (analyzeBtn) analyzeBtn.style.display = 'inline-block';
        fieldsEl.style.display = 'none';
    }
}

// Setup event listeners for file inputs
document.addEventListener('DOMContentLoaded', () => {
    const agentFileInput = document.getElementById('agentFile');
    const skillFilesInput = document.getElementById('skillFiles');
    const toolFilesInput = document.getElementById('toolFiles');
    
    if (agentFileInput) {
        agentFileInput.addEventListener('change', () => {
            checkAndShowFormFields();
        });
    }
    if (skillFilesInput) {
        skillFilesInput.addEventListener('change', () => {
            updateSkillFilesDisplay();
            checkAndShowFormFields();
        });
    }
    if (toolFilesInput) {
        toolFilesInput.addEventListener('change', () => {
            updateToolFilesDisplay();
            checkAndShowFormFields();
        });
    }
});

/** Collect all attached skill files from folder (webkitdirectory) */
function _getSkillFiles() {
    const input = document.getElementById('skillFiles');
    const allFiles = Array.from(input.files || []);
    // Only include files that are 1 level deep under the folder
    const folderName = _getSkillFolderName();
    if (!folderName) return [];
    return allFiles.filter(f => {
        const pathParts = (f.webkitRelativePath || '').split('/');
        return pathParts.length === 2; // folderName/filename
    });
}

/** Collect all attached tool files from folder (webkitdirectory) */
function _getToolFiles() {
    const input = document.getElementById('toolFiles');
    const allFiles = Array.from(input.files || []);
    // Only include files that are 1 level deep under the folder
    const folderName = _getToolFolderName();
    if (!folderName) return [];
    return allFiles.filter(f => {
        const pathParts = (f.webkitRelativePath || '').split('/');
        return pathParts.length === 2; // folderName/filename
    });
}

/** Called by the Analyze button — sends all files to /api/agents/analyze */
async function triggerAnalysis() {
    const agentFileInput = document.getElementById('agentFile');
    const skillFiles = _getSkillFiles();
    const toolFiles = _getToolFiles();
    
    const agentFile = agentFileInput && agentFileInput.files && agentFileInput.files[0];
    
    // Check if any file is selected
    if (!agentFile && skillFiles.length === 0 && toolFiles.length === 0) {
        showNotification('Please select at least an agent file, skill folder, or tool folder.', 'error');
        return;
    }
    
    // Determine file type for categorization
    let fileType = 'agent'; // Default
    if (!agentFile && skillFiles.length > 0 && toolFiles.length === 0) {
        fileType = 'skill';
    } else if (!agentFile && toolFiles.length > 0 && skillFiles.length === 0) {
        fileType = 'tool';
    }
    
    await analyzeAgentFile(agentFile, skillFiles, toolFiles, fileType);
}

/** Sends agent + skill + tool files to /api/agents/analyze for LLM analysis */
async function analyzeAgentFile(agentFile, skillFiles, toolFiles, fileType) {
    const statusEl = document.getElementById('analyzeStatus');
    const fieldsEl = document.getElementById('publishFormFields');
    const btnSpinner = document.getElementById('analyzeBtnSpinner');

    statusEl.style.display = 'block';
    statusEl.className = 'analyze-status analyzing';
    statusEl.innerHTML = '<span class="analyze-spinner"></span> Analyzing files with AI…';
    fieldsEl.style.display = 'none';
    if (btnSpinner) btnSpinner.style.display = 'inline-block';

    const formData = new FormData();
    if (agentFile) {
        formData.append('agent_file', agentFile);
    }
    skillFiles.forEach(f => formData.append('skill_files', f));
    toolFiles.forEach(f => formData.append('tool_files', f));

    const token = localStorage.getItem('auth_token');
    const headers = {};
    if (token) headers['Authorization'] = `Bearer ${token}`;

    try {
        const response = await fetch(`${API_BASE_URL}/agents/analyze`, {
            method: 'POST', headers, body: formData,
        });
        if (!response.ok) throw new Error(await response.text() || `HTTP ${response.status}`);
        const data = await response.json();

        // Generate fallback name based on file type and first file
        let fallbackName = '';
        if (agentFile) {
            const _rawFallback = agentFile.name.replace(/\.(md|zip)$/i,'').replace(/[-_]/g,' ')
                .replace(/\b\w/g,c=>c.toUpperCase()).substring(0,74);
            fallbackName = /agent$/i.test(_rawFallback) ? _rawFallback : (_rawFallback + ' Agent');
        } else if (skillFiles && skillFiles[0]) {
            fallbackName = skillFiles[0].webkitRelativePath.split('/')[0] + ' Skills';
        } else if (toolFiles && toolFiles[0]) {
            fallbackName = toolFiles[0].webkitRelativePath.split('/')[0] + ' Tools';
        }

        // Name: LLM > fallback
        const _SKIP_NAMES = new Set(['role','instructions','overview','context','guidelines','background','description','prompt']);
        let _llmName = (data.name || '').trim();
        if (!_llmName || _SKIP_NAMES.has(_llmName.replace(/\s*agent\s*$/i,'').trim().toLowerCase())) {
            const _m = (data.manual || '').match(/^#\s+(.+)$/m);
            if (_m) { const _c = _m[1].trim().substring(0,74); if (_c && !_SKIP_NAMES.has(_c.replace(/\s*agent\s*$/i,'').trim().toLowerCase())) _llmName = _c; }
        }
        if (_llmName && !/agent$/i.test(_llmName) && fileType === 'agent') _llmName = (_llmName + ' Agent').substring(0,80);
        
        document.getElementById('agentName').value = _llmName || fallbackName;
        document.getElementById('agentDescription').value = data.description || '';
        const manualEl = document.getElementById('agentManual');
        if (manualEl) manualEl.value = data.manual || '';
        const catSelect = document.getElementById('agentCategory');
        if (data.category) catSelect.value = data.category;

        // Contributors
        const _curUser = _getCurrentUsername();
        const _llmContribs = Array.isArray(data.contributors) ? data.contributors.filter(c => c && c !== _curUser) : [];
        setContributors(_curUser ? [_curUser, ..._llmContribs] : (_llmContribs.length > 0 ? _llmContribs : ['']));

        // Handle validation and display based on file type
        if (!data.is_valid_vscode_agent && fileType === 'agent') {
            statusEl.className = 'analyze-status warning';
            const reason = data.validation_message ? ` Reason: ${data.validation_message}` : '';
            statusEl.innerHTML = `<strong>⚠️ This file may not be a VS Code agent.</strong>${reason}
                <div style="margin-top:8px">
                    <button type="button" class="btn btn-sm btn-primary" onclick="confirmNonAgentPublish()">Publish Anyway</button>
                    <button type="button" class="btn btn-sm btn-ghost" onclick="resetPublishForm()">Choose Another File</button>
                </div>`;
        } else {
            const typeLabel = fileType === 'skill' ? 'Skills' : (fileType === 'tool' ? 'Tools' : 'Agent');
            statusEl.className = 'analyze-status success';
            statusEl.innerHTML = `✓ ${typeLabel} detected. Fields have been auto-filled — review and publish.`;
            fieldsEl.style.display = 'block';
        }
    } catch (err) {
        console.error('Analyze failed:', err);
        statusEl.className = 'analyze-status error';
        statusEl.innerHTML = '⚠️ Could not analyze files automatically. Please fill in the fields manually.';
        
        // Generate fallback name for error case
        let fallbackName = '';
        if (agentFile) {
            const _rawFb = agentFile.name.replace(/\.(md|zip)$/i,'').replace(/[-_]/g,' ')
                .replace(/\b\w/g,c=>c.toUpperCase()).substring(0,74);
            fallbackName = /agent$/i.test(_rawFb) ? _rawFb : (_rawFb + ' Agent');
        } else if (skillFiles && skillFiles[0]) {
            fallbackName = skillFiles[0].webkitRelativePath.split('/')[0] + ' Skills';
        } else if (toolFiles && toolFiles[0]) {
            fallbackName = toolFiles[0].webkitRelativePath.split('/')[0] + ' Tools';
        }
        
        const nameInput = document.getElementById('agentName');
        if (nameInput && !nameInput.value) nameInput.value = fallbackName;
        fieldsEl.style.display = 'block';
    } finally {
        if (btnSpinner) btnSpinner.style.display = 'none';
    }
}

/** User chose to publish despite the file not looking like a VS Code agent */
function confirmNonAgentPublish() {
    const statusEl = document.getElementById('analyzeStatus');
    statusEl.className = 'analyze-status warning';
    statusEl.innerHTML = '⚠️ Publishing as non-standard agent — fields auto-filled where possible.';
    document.getElementById('publishFormFields').style.display = 'block';
}

/** Check if skill or tool folder name already exists in database */
async function checkFolderNamesInDatabase(skillFolderName, toolFolderName) {
    const results = { skillExists: false, toolExists: false };
    
    try {
        // Check skill folder name
        if (skillFolderName) {
            const skillCheck = await fetch(
                `${API_BASE_URL}/agents/check-folder-name?folder_type=skill&folder_name=${encodeURIComponent(skillFolderName)}`
            );
            if (skillCheck.ok) {
                const skillData = await skillCheck.json();
                results.skillExists = skillData.exists;
            }
        }
        
        // Check tool folder name
        if (toolFolderName) {
            const toolCheck = await fetch(
                `${API_BASE_URL}/agents/check-folder-name?folder_type=tool&folder_name=${encodeURIComponent(toolFolderName)}`
            );
            if (toolCheck.ok) {
                const toolData = await toolCheck.json();
                results.toolExists = toolData.exists;
            }
        }
    } catch (e) {
        console.warn('Could not check folder names:', e);
    }
    
    return results;
}

/** Show warning dialog if folder names exist, allow user to reuse or rename */
async function showFolderDuplicateWarning(skillFolderName, toolFolderName) {
    const check = await checkFolderNamesInDatabase(skillFolderName, toolFolderName);
    
    if (!check.skillExists && !check.toolExists) {
        return { proceed: true, newSkillFolderName: skillFolderName, newToolFolderName: toolFolderName };
    }
    
    return new Promise(resolve => {
        const duplicateTypes = [];
        if (check.skillExists) duplicateTypes.push('Skill');
        if (check.toolExists) duplicateTypes.push('Tool');
        
        // Create modal dialog
        const dialog = document.createElement('div');
        dialog.className = 'modal';
        dialog.style.display = 'flex';
        dialog.innerHTML = `
            <div class="modal-content" style="max-width: 500px;">
                <h3>⚠️ Folder Name Already Exists</h3>
                <p>The following folder name(s) already exist in the database:</p>
                <ul style="margin: 10px 0;">
                    ${check.skillExists ? `<li><strong>Skill folder:</strong> "${skillFolderName}"</li>` : ''}
                    ${check.toolExists ? `<li><strong>Tool folder:</strong> "${toolFolderName}"</li>` : ''}
                </ul>
                <p>You can:</p>
                <div style="margin: 15px 0;">
                    <label><strong>Reuse existing:</strong> (same folder name will link to existing files)</label>
                    ${check.skillExists ? `<div style="margin: 5px 0;"><input type="checkbox" id="reuseSkill" checked> Skill: "${skillFolderName}"</div>` : ''}
                    ${check.toolExists ? `<div style="margin: 5px 0;"><input type="checkbox" id="reuseTool" checked> Tool: "${toolFolderName}"</div>` : ''}
                </div>
                <div style="margin: 15px 0;">
                    <label><strong>Or rename:</strong></label>
                    ${check.skillExists ? `<div style="margin: 5px 0;">Skill folder: <input type="text" id="newSkillName" value="${skillFolderName}-v2" style="width: 200px; padding: 5px;"></div>` : ''}
                    ${check.toolExists ? `<div style="margin: 5px 0;">Tool folder: <input type="text" id="newToolName" value="${toolFolderName}-v2" style="width: 200px; padding: 5px;"></div>` : ''}
                </div>
                <div style="margin-top: 20px; text-align: right;">
                    <button class="btn btn-sm btn-ghost" onclick="document.querySelector('.modal').style.display='none'; window.__folderDialogResolve({proceed: false, newSkillFolderName: null, newToolFolderName: null})">Cancel</button>
                    <button class="btn btn-sm btn-primary" onclick="
                        const reuseSkill = document.getElementById('reuseSkill');
                        const reuseTool = document.getElementById('reuseTool');
                        const newSkillInput = document.getElementById('newSkillName');
                        const newToolInput = document.getElementById('newToolName');
                        
                        const newSkill = (reuseSkill && reuseSkill.checked) ? '${skillFolderName}' : (newSkillInput ? newSkillInput.value : '${skillFolderName}');
                        const newTool = (reuseTool && reuseTool.checked) ? '${toolFolderName}' : (newToolInput ? newToolInput.value : '${toolFolderName}');
                        
                        document.querySelector('.modal').style.display='none';
                        window.__folderDialogResolve({proceed: true, newSkillFolderName: newSkill, newToolFolderName: newTool});
                    ">Continue</button>
                </div>
            </div>
        `;
        
        document.body.appendChild(dialog);
        
        window.__folderDialogResolve = (result) => {
            dialog.remove();
            resolve(result);
        };
    });
}

/** Reset the publish form so the user can pick different files */
function resetPublishForm() {
    document.getElementById('agentFile').value = '';
    document.getElementById('skillFiles').value = '';
    document.getElementById('toolFiles').value = '';
    document.getElementById('skillFilesSelected').textContent = '';
    document.getElementById('toolFilesSelected').textContent = '';
    document.getElementById('analyzeBtn').style.display = 'none';
    const statusEl = document.getElementById('analyzeStatus');
    if (statusEl) { statusEl.style.display = 'none'; statusEl.className = 'analyze-status'; }
    document.getElementById('publishFormFields').style.display = 'none';
    setContributors([]);
}

// ── Contributors dynamic list ────────────────────────────────────────────────

/**
 * Populate the contributors list from an array of name strings.
 * Always keeps at least one empty row for manual entry.
 */
function setContributors(names) {
    const list = document.getElementById('contributorsList');
    if (!list) return;
    list.innerHTML = '';
    const entries = names.length > 0 ? names : [''];
    entries.forEach(name => _appendContributorRow(name));
}

/** Add a new blank contributor row (or a pre-filled one). */
function addContributor(name = '') {
    _appendContributorRow(name);
}

function _appendContributorRow(value) {
    const list = document.getElementById('contributorsList');
    const row = document.createElement('div');
    row.className = 'contributor-row';
    row.innerHTML = `
        <input type="text" name="contributors" class="contributor-input"
               placeholder="Name"
               value="${escapeHtml(value)}">
        <button type="button" class="btn-remove-contributor"
                onclick="removeContributor(this)" title="Remove">×</button>
    `;
    list.appendChild(row);
}

/** Remove a contributor row; keep at least one empty row. */
function removeContributor(btn) {
    const list = document.getElementById('contributorsList');
    const row = btn.closest('.contributor-row');
    if (list.children.length > 1) {
        row.remove();
    } else {
        // Clear the last row rather than removing it
        row.querySelector('input').value = '';
    }
}

// ────────────────────────────────────────────────────────────────────────────

async function publishAgent(event) {
    event.preventDefault();

    if (!state.isAuthenticated) {
        showModal();
        return;
    }

    // Get the submit button and disable it
    const submitBtn = event.target.querySelector('button[type="submit"]');
    const originalBtnText = submitBtn.textContent;
    submitBtn.disabled = true;
    submitBtn.textContent = 'Publishing…';

    try {
        // Build FormData manually — HTML field names differ from backend param names
        const formData = new FormData();

        // Optional: agent file (at least one file type must be provided)
        const agentFileInput = document.getElementById('agentFile');
        const skillFiles = _getSkillFiles();
        const toolFiles = _getToolFiles();

        if (!agentFileInput.files[0] && skillFiles.length === 0 && toolFiles.length === 0) {
            showNotification('Please select at least an agent file, skill folder, or tool folder.', 'error');
            submitBtn.disabled = false;
            submitBtn.textContent = originalBtnText;
            return;
        }

        if (agentFileInput.files[0]) {
            formData.append('agent_file', agentFileInput.files[0]);
        }

        // Check for duplicate folder names in database and get user's choice
        const skillFolderName = _getSkillFolderName();
        const toolFolderName = _getToolFolderName();
        
        let newSkillFolderName = skillFolderName;
        let newToolFolderName = toolFolderName;
        
        if (skillFolderName || toolFolderName) {
            const warningResult = await showFolderDuplicateWarning(skillFolderName, toolFolderName);
            if (!warningResult.proceed) {
                showNotification('Please rename your folder and try again.', 'info');
                submitBtn.disabled = false;
                submitBtn.textContent = originalBtnText;
                return;
            }
            // Use the (possibly renamed) folder names
            newSkillFolderName = warningResult.newSkillFolderName;
            newToolFolderName = warningResult.newToolFolderName;
        }

        // Add skill files
        skillFiles.forEach(f => formData.append('skill_files', f));
        // Add tool files
        toolFiles.forEach(f => formData.append('tool_files', f));

        // Add folder name overrides if user renamed them
        if (newSkillFolderName && newSkillFolderName !== skillFolderName) {
            formData.append('skill_folder_name_override', newSkillFolderName);
        }
        if (newToolFolderName && newToolFolderName !== toolFolderName) {
            formData.append('tool_folder_name_override', newToolFolderName);
        }

        // Required: name
        const name = (document.getElementById('agentName')?.value || '').trim();
        if (!name) {
            showNotification('Agent name is required.', 'error');
            return;
        }

        // Check if agent with this name already exists
        try {
            const existingCheck = await fetch('/api/agents?search=' + encodeURIComponent(name) + '&limit=100');
            if (existingCheck.ok) {
                const data = await existingCheck.json();
                const duplicate = data.agents?.some(a => a.name.toLowerCase() === name.toLowerCase());
                if (duplicate) {
                    showNotification(`An agent named "${name}" already exists. Please choose a different name.`, 'error');
                    submitBtn.disabled = false;
                    submitBtn.textContent = originalBtnText;
                    return;
                }
            }
        } catch (e) {
            console.warn('Could not check for duplicate agent names:', e);
            // Continue anyway if check fails
        }

        formData.append('name', name);

        // Optional fields
        const desc = (document.getElementById('agentDescription')?.value || '').trim();
        if (desc) formData.append('description', desc);

        const manual = (document.getElementById('agentManual')?.value || '').trim();
        if (manual) formData.append('manual', manual);

        const category = (document.getElementById('agentCategory')?.value || '').trim();
        if (category) formData.append('category', category);

        const repoUrl = (document.getElementById('agentRepoUrl')?.value || '').trim();
        if (repoUrl) formData.append('repository_url', repoUrl);

        // Contributors — collect all non-empty inputs
        document.querySelectorAll('#contributorsList .contributor-input').forEach(input => {
            const val = (input.value || '').trim();
            if (val) formData.append('contributors', val);
        });

        await api.uploadFile('/agents', formData);
        showNotification('Agent published successfully!', 'success');
        document.getElementById('publishForm').reset();
        resetPublishForm();
        navigateTo('myAgentsPage');
    } catch (error) {
        showNotification('Failed to publish agent: ' + error.message, 'error');
    } finally {
        // Re-enable the button
        submitBtn.disabled = false;
        submitBtn.textContent = originalBtnText;
    }
}

// ============================================================
// Modal & UI
// ============================================================

function showModal() {
    document.getElementById("authModal").classList.add("active");
    showSignInForm();
}

function closeModal() {
    document.getElementById("authModal").classList.remove("active");
}

function showSignInForm() {
    const container = document.getElementById("authFormContainer");
    container.innerHTML = `
        <h2>Sign In</h2>
        <form id="signInForm">
            <div class="form-group">
                <label>Email or Username</label>
                <input type="text" id="signInId" autocomplete="username" required
                       placeholder="e.g. john.zhao@aumovio.com or john.zhao">
                <span class="field-error" id="signInIdErr" style="display:none"></span>
            </div>
            <div class="form-group">
                <label>Password</label>
                <input type="password" id="signInPassword" autocomplete="current-password" required
                       placeholder="e.g. MyPass123">
                <span class="field-error" id="signInPwErr" style="display:none"></span>
            </div>
            <div id="signInFormErr" class="form-error" style="display:none"></div>
            <button type="submit" class="btn btn-primary" id="signInBtn">Sign In</button>
            <p>Don't have an account? <a href="#" onclick="showSignUpForm(); return false;">Sign Up</a></p>
        </form>
    `;

    document.getElementById("signInForm").onsubmit = async (e) => {
        e.preventDefault();
        const id  = (document.getElementById("signInId")?.value || "").trim();
        const pw  = document.getElementById("signInPassword")?.value || "";
        const btn = document.getElementById("signInBtn");
        ["signInIdErr","signInPwErr","signInFormErr"].forEach(x => {
            const el = document.getElementById(x); if (el) { el.textContent=""; el.style.display="none"; }
        });
        if (!id) { const el=document.getElementById("signInIdErr"); el.textContent="Required."; el.style.display="block"; return; }
        if (!pw) { const el=document.getElementById("signInPwErr"); el.textContent="Required."; el.style.display="block"; return; }
        if (btn) { btn.disabled=true; btn.textContent="Please wait…"; }
        try { await signIn(id, pw); }
        finally { if (btn) { btn.disabled=false; btn.textContent="Sign In"; } }
    };
}

function showSignUpForm(prefillEmail, prefillUsername) {
    const container = document.getElementById("authFormContainer");
    container.innerHTML = `
        <h2>Create Account</h2>
        <form id="signUpForm">
            <div class="form-group">
                <label>Email address</label>
                <input type="email" id="signUpEmail" autocomplete="email" required
                       placeholder="e.g. john.zhao@aumovio.com">
                <small style="color:var(--text-muted);font-size:0.78rem;margin-top:4px;display:block">Must be an @aumovio.com address</small>
                <span class="field-error" id="signUpEmailErr" style="display:none"></span>
            </div>
            <div class="form-group" id="signUpUsernameGroup" style="display:none">
                <label>Username</label>
                <input type="text" id="signUpUsername" placeholder="e.g. john.zhao" maxlength="100">
                <small style="color:var(--text-muted);font-size:0.78rem;margin-top:4px;display:block">Auto-filled from email — you can change it</small>
            </div>
            <div class="form-group" id="signUpPwGroup" style="display:none">
                <label>Password</label>
                <input type="password" id="signUpPassword" autocomplete="new-password" required minlength="8"
                       placeholder="e.g. MyPass123">
                <small style="color:var(--text-muted);font-size:0.78rem;margin-top:4px;display:block">Min 8 chars · uppercase · lowercase · digit</small>
                <span class="field-error" id="signUpPwErr" style="display:none"></span>
            </div>
            <div class="form-group" id="signUpPwConfirmGroup" style="display:none">
                <label>Confirm Password</label>
                <input type="password" id="signUpPasswordConfirm" autocomplete="new-password" required
                       placeholder="Re-enter your password">
                <span class="field-error" id="signUpPwConfirmErr" style="display:none"></span>
            </div>
            <div id="signUpFormErr" class="form-error" style="display:none"></div>
            <button type="submit" class="btn btn-primary" id="signUpBtn" disabled>Create Account</button>
            <p>Already have an account? <a href="#" onclick="showSignInForm(); return false;">Sign In</a></p>
        </form>
    `;

    let _usernameEdited = false;
    const emailInput   = document.getElementById("signUpEmail");
    const userInput    = document.getElementById("signUpUsername");
    const usernameGrp  = document.getElementById("signUpUsernameGroup");
    const pwGrp        = document.getElementById("signUpPwGroup");
    const pwConfirmGrp = document.getElementById("signUpPwConfirmGroup");
    const submitBtn    = document.getElementById("signUpBtn");

    function _evalEmail() {
        const v = emailInput.value.trim();
        const emailErr = document.getElementById("signUpEmailErr");
        emailErr.textContent=""; emailErr.style.display="none";
        const isAumovio = /^[^\s@]+@aumovio\.com$/i.test(v);
        if (v && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v)) {
            emailErr.textContent="Please enter a valid email."; emailErr.style.display="block";
        } else if (v && !isAumovio) {
            emailErr.textContent="Only @aumovio.com addresses are accepted."; emailErr.style.display="block";
        }
        [usernameGrp, pwGrp, pwConfirmGrp].forEach(g => { if(g) g.style.display = isAumovio ? "block" : "none"; });
        if (submitBtn) submitBtn.disabled = !isAumovio;
        if (isAumovio && userInput && !_usernameEdited) userInput.value = v.split("@")[0];
    }
    emailInput.addEventListener("input", _evalEmail);
    if (userInput) userInput.addEventListener("input", () => { _usernameEdited = true; });

    // Pre-fill if arguments were passed
    if (prefillEmail) {
        emailInput.value = prefillEmail;
        _evalEmail();
        if (prefillUsername && userInput) { userInput.value = prefillUsername; _usernameEdited = true; }
    }

    document.getElementById("signUpForm").onsubmit = async (e) => {
        e.preventDefault();
        const email   = emailInput.value.trim();
        const user    = userInput?.value.trim() || "";
        const pw      = document.getElementById("signUpPassword")?.value || "";
        const pwConf  = document.getElementById("signUpPasswordConfirm")?.value || "";
        const btn     = document.getElementById("signUpBtn");
        const formErr = document.getElementById("signUpFormErr");
        const pwErr   = document.getElementById("signUpPwErr");
        const cfmErr  = document.getElementById("signUpPwConfirmErr");
        [formErr, pwErr, cfmErr].forEach(el => { if(el) { el.textContent=""; el.style.display="none"; } });
        if (!/^[^\s@]+@aumovio\.com$/i.test(email)) { const el=document.getElementById("signUpEmailErr"); el.textContent="Only @aumovio.com allowed."; el.style.display="block"; return; }
        const pwErrs = [];
        if (pw.length < 8)       pwErrs.push("8+ chars");
        if (!/[A-Z]/.test(pw))   pwErrs.push("uppercase");
        if (!/[a-z]/.test(pw))   pwErrs.push("lowercase");
        if (!/[0-9]/.test(pw))   pwErrs.push("digit");
        if (pwErrs.length) { pwErr.textContent="Password needs: "+pwErrs.join(", ")+"."; pwErr.style.display="block"; return; }
        if (pw !== pwConf) { cfmErr.textContent="Passwords do not match."; cfmErr.style.display="block"; return; }
        if (btn) { btn.disabled=true; btn.textContent="Please wait…"; }
        try { await signUp(email, pw, user); }
        catch (err) {
            if (formErr) { formErr.textContent = err.message || "Registration failed."; formErr.style.display="block"; }
        }
        finally { if (btn) { btn.disabled=false; btn.textContent="Create Account"; } }
    };
}

function showLoadingSpinner(show) {
    const spinner = document.getElementById("loadingSpinner");
    if (spinner) {
        spinner.style.display = show ? "block" : "none";
    }
}

function showNotification(message, type = "info") {
    const container = document.getElementById("toastContainer");
    if (!container) {
        console.log(`[${type.toUpperCase()}] ${message}`);
        return;
    }
    const toast = document.createElement("div");
    toast.className = `toast toast-${type}`;
    toast.textContent = message;
    container.appendChild(toast);
    // Trigger animation
    requestAnimationFrame(() => toast.classList.add("show"));
    setTimeout(() => {
        toast.classList.remove("show");
        setTimeout(() => toast.remove(), 300);
    }, 4000);
}

// ============================================================
// Event Listeners
// ============================================================

document.addEventListener("DOMContentLoaded", () => {
    // Expose AgentApp for modular JS (search.js, filters.js, pagination.js)
    window.AgentApp = { loadAgents };

    // Initialize modular helpers (they may not be present on every page)
    if (window.AgentSearch) window.AgentSearch.initSearch();
    if (window.AgentFilters) window.AgentFilters.initFilters();
    if (window.AgentPagination) window.AgentPagination.initPagination();

    // Navigation — sidebar links
    document.querySelectorAll(".sidebar-link[data-page]").forEach((link) => {
        link.addEventListener("click", (e) => {
            e.preventDefault();
            const page = link.getAttribute("data-page");
            if (page) {
                // Update active sidebar link
                document.querySelectorAll(".sidebar-link[data-page]").forEach(l => l.classList.remove("active"));
                link.classList.add("active");
                // Close mobile sidebar if open
                const sidebar = document.getElementById("sidebar");
                const overlay = document.getElementById("sidebarOverlay");
                if (sidebar) sidebar.classList.remove("open");
                if (overlay) overlay.classList.remove("active");
                navigateTo(page);
            }
        });
    });
    // Legacy nav-link support
    document.querySelectorAll(".nav-link[data-page]").forEach((link) => {
        link.addEventListener("click", (e) => {
            e.preventDefault();
            const page = link.getAttribute("data-page");
            if (page) navigateTo(page);
        });
    });

    // Hamburger / sidebar toggle (mobile)
    const hamburger = document.getElementById("hamburger");
    const sidebar = document.getElementById("sidebar");
    const sidebarOverlay = document.getElementById("sidebarOverlay");
    if (hamburger && sidebar) {
        hamburger.addEventListener("click", () => {
            sidebar.classList.toggle("open");
            if (sidebarOverlay) sidebarOverlay.classList.toggle("active");
        });
        if (sidebarOverlay) {
            sidebarOverlay.addEventListener("click", () => {
                sidebar.classList.remove("open");
                sidebarOverlay.classList.remove("active");
            });
        }
    }

    // Category tab buttons — sync with hidden #categoryFilter select
    document.querySelectorAll(".tab-btn[data-category]").forEach((btn) => {
        btn.addEventListener("click", () => {
            document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
            btn.classList.add("active");
            const cat = btn.getAttribute("data-category");
            const categorySelect = document.getElementById("categoryFilter");
            if (categorySelect) { categorySelect.value = cat; }
            if (window.AgentPagination) window.AgentPagination.resetPage();
            if (window.AgentApp) window.AgentApp.loadAgents();
        });
    });

    // Publish New Agent button on My Agents page
    document.getElementById("publishNewBtn")?.addEventListener("click", () => {
        navigateTo("publishPage");
        // Update active sidebar link to reflect Publish page
        document.querySelectorAll(".sidebar-link[data-page]").forEach(l => {
            l.classList.toggle("active", l.getAttribute("data-page") === "publishPage");
        });
    });

    // Agent file upload — show Analyze button on file select
    document.getElementById("agentFile")?.addEventListener("change", (e) => {
        const file = e.target.files && e.target.files[0];
        onAgentFileChange(file || null);
    });

    // Legacy search button (fallback if search.js not present)
    document.getElementById("searchBtn")?.addEventListener("click", searchAgents);

    // authLink click is handled inside updateAuthUI()

    document.querySelector(".close")?.addEventListener("click", closeModal);
    window.addEventListener("click", (e) => {
        const modal = document.getElementById("authModal");
        if (e.target === modal) closeModal();
    });

    // Initialize auth UI
    // One-time migration: write auth_username flat key if missing but auth_user has it
    if (!localStorage.getItem('auth_username')) {
        try {
            const _migrate = JSON.parse(localStorage.getItem('auth_user') || 'null');
            if (_migrate && _migrate.username) localStorage.setItem('auth_username', _migrate.username);
        } catch (_) {}
    }
    // Restore auth state from storage before updating the UI
    const _savedToken = localStorage.getItem("auth_token") || sessionStorage.getItem("auth_token");
    const _savedUserId = localStorage.getItem("user_id") || sessionStorage.getItem("user_id");
    if (_savedToken && _savedUserId) {
        let _savedUsername = "";
        let _tokenExpired = false;
        // Priority 1: flat auth_username key (most reliable)
        _savedUsername = localStorage.getItem("auth_username") || sessionStorage.getItem("auth_username") || "";
        try {
            const _authUser = JSON.parse(
                localStorage.getItem("auth_user") || sessionStorage.getItem("auth_user") || "null"
            );
            if (!_savedUsername && _authUser && _authUser.username) _savedUsername = _authUser.username;
            if (_authUser && _authUser.expiresAt && Date.now() > _authUser.expiresAt) _tokenExpired = true;
        } catch (_) {}
        // Priority 3: JWT payload decode (base64url with proper padding)
        if (!_savedUsername) {
            try {
                const _b64 = _savedToken.split('.')[1].replace(/-/g, '+').replace(/_/g, '/');
                const _padded = _b64 + '=='.slice(0, (4 - _b64.length % 4) % 4);
                const _pl = JSON.parse(atob(_padded));
                if (_pl && _pl.username) _savedUsername = _pl.username;
            } catch (_) {}
        }
        if (!_tokenExpired) {
            state.isAuthenticated = true;
            state.currentUser = { id: _savedUserId, username: _savedUsername };
            // Background token validation — silently clears auth if token rejected
            fetch(`${API_BASE_URL}/auth/me`, {
                headers: { 'Authorization': `Bearer ${_savedToken}` }
            }).then(r => {
                if (!r.ok) {
                    // Token invalid on backend — silently log out (no modal)
                    ['auth_token','user_id','auth_user'].forEach(k => {
                        localStorage.removeItem(k); sessionStorage.removeItem(k);
                    });
                    state.isAuthenticated = false;
                    state.currentUser = null;
                    updateAuthUI();
                } else {
                    r.json().then(user => {
                        if (user && user.username && state.currentUser) {
                            state.currentUser.username = user.username;
                            // Persist username in both flat key and auth_user blob
                            localStorage.setItem('auth_username', user.username);
                            try {
                                const _au = JSON.parse(localStorage.getItem('auth_user') || 'null');
                                if (_au) { _au.username = user.username; localStorage.setItem('auth_user', JSON.stringify(_au)); }
                            } catch (_) {}
                            // If user is on publish page and contributor field is blank, fill it now
                            if (state.currentPage === 'publishPage') {
                                const _list = document.getElementById('contributorsList');
                                if (_list) {
                                    const _inputs = _list.querySelectorAll('.contributor-input');
                                    const _hasValue = Array.from(_inputs).some(i => i.value.trim());
                                    if (!_hasValue) setContributors([user.username]);
                                }
                            }
                        }
                    }).catch(() => {});
                }
            }).catch(() => {}); // backend unreachable — keep current state
        } else {
            // Expired locally — clean up
            ['auth_token','user_id','auth_user'].forEach(k => {
                localStorage.removeItem(k); sessionStorage.removeItem(k);
            });
        }
    }
    updateAuthUI();

    // Back button on agent detail page
    document.getElementById("backBtn")?.addEventListener("click", () => {
        navigateTo("discoverPage");
    });

    // Auto-load agents on the discovery page
    if (document.getElementById("agentsGrid")) {
        loadAgents();
    }
});

// ============================================================
// Utility Functions
// ============================================================

function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text;
    return div.innerHTML;
}
