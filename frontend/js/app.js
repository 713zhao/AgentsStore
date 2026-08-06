/**
 * Agent Manager Frontend Application
 * Vanilla JavaScript SPA for VS Code Agent Discovery and Management
 */

// API configuration with runtime fallback between common local/proxy setups.
function _normalizeApiBase(url) {
    if (!url || typeof url !== "string") return null;
    return url.replace(/\/+$/, "");
}

function _buildApiBaseCandidates() {
    const protocol = window.location.protocol || "http:";
    const host = window.location.hostname || "localhost";
    const preferred = _normalizeApiBase(`${protocol}//${host}:8001/api`);
    const explicitRaw = _normalizeApiBase(window.__API_BASE_URL__);
    const explicit = explicitRaw && explicitRaw.includes(":8001") ? explicitRaw : null;

    // Drop potentially stale persisted API overrides from previous sessions.
    try { localStorage.removeItem("api_base_url"); } catch (_) {}

    const candidates = [
        explicit,
        preferred,
        _normalizeApiBase("http://localhost:8001/api"),
        _normalizeApiBase("http://127.0.0.1:8001/api"),
    ].filter(Boolean);

    return [...new Set(candidates)];
}

const API_BASE_CANDIDATES = _buildApiBaseCandidates();
const API_BASE_URL = API_BASE_CANDIDATES[0] || `http://${window.location.hostname}:8001/api`;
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

let _publishInProgress = false;

/**
 * Normalize a FastAPI error `detail` payload (string | {code,message} | list of
 * validation error objects) into a human-readable string. Prevents
 * "[object Object]" from leaking into notifications when `detail` is an object.
 */
function _extractDetailMessage(detail) {
    if (!detail) return null;
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) {
        return detail
            .map(d => (d && typeof d.msg === 'string') ? d.msg.replace(/^Value error, /, '') : JSON.stringify(d))
            .join('. ');
    }
    if (typeof detail === 'object') {
        if (typeof detail.message === 'string') return detail.message;
        try { return JSON.stringify(detail); } catch (_) { return String(detail); }
    }
    return String(detail);
}

// ============================================================
// API Client
// ============================================================

class APIClient {
    constructor(baseURL, fallbackBases = []) {
        this.baseURL = baseURL;
        this.baseCandidates = [baseURL, ...fallbackBases].filter(Boolean);
    }

    _withTimeout(promise) {
        return Promise.race([
            promise,
            new Promise((_, reject) =>
                setTimeout(() => reject(new Error("Request timeout")), API_TIMEOUT)
            ),
        ]);
    }

    _isRetryableNetworkError(error) {
        if (!error) return false;
        const message = String(error.message || "").toLowerCase();
        return (
            !error.status
            && (
                message.includes("failed to fetch")
                || message.includes("networkerror")
                || message.includes("load failed")
                || message.includes("err_connection")
                || message.includes("request timeout")
            )
        );
    }

    async _fetchWithFallback(endpoint, options) {
        const lastIndex = this.baseCandidates.length - 1;

        for (let i = 0; i < this.baseCandidates.length; i += 1) {
            const base = this.baseCandidates[i];
            try {
                const response = await this._withTimeout(fetch(`${base}${endpoint}`, options));
                if (this.baseURL !== base) {
                    this.baseURL = base;
                }
                return response;
            } catch (error) {
                const canRetry = i < lastIndex && this._isRetryableNetworkError(error);
                if (canRetry) {
                    console.warn(`API request failed via ${base}, retrying with fallback...`, error);
                    continue;
                }
                throw error;
            }
        }

        throw new Error("API request failed: no reachable backend URL");
    }

    async request(endpoint, options = {}) {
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
            const response = await this._fetchWithFallback(endpoint, config);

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

        const response = await this._fetchWithFallback(endpoint, {
            method: "POST",
            headers,
            body: formData,
            ...options,
        });

        if (!response.ok) {
            let errBody = '';
            let parsed = null;
            try { errBody = await response.text(); } catch (_) {}
            try { parsed = errBody ? JSON.parse(errBody) : null; } catch (_) { parsed = null; }

            const errorMessage =
                _extractDetailMessage(parsed && parsed.detail)
                || (parsed && (parsed.error || parsed.message))
                || errBody
                || `Upload failed: ${response.status} ${response.statusText}`;

            const err = new Error(errorMessage);
            err.status = response.status;
            err.code = (parsed && parsed.code) || (parsed && parsed.detail && parsed.detail.code) || null;
            throw err;
        }

        return await response.json();
    }
}

function _isGitUploadError(message) {
    if (!message) return false;
    const m = String(message).toLowerCase();
    return m.includes('git upload failed')
        || m.includes('pathspec')
        || m.includes('complete authentication in your browser')
        || m.includes('not a git repository')
        || m.includes('failed to push some refs');
}

function _maybeShowGitUploadPopup(errorMessage) {
    if (_isGitUploadError(errorMessage)) {
        window.alert(`Git upload issue:\n\n${errorMessage}`);
    }
}

const api = new APIClient(API_BASE_URL, API_BASE_CANDIDATES.slice(1));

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
        const _isAdmin = !!response.is_maintainer;
        localStorage.setItem("auth_user", JSON.stringify({ userId: response.user_id, username, isAdmin: _isAdmin, expiresAt: Date.now() + (response.expires_in || 86400) * 1000 }));
        state.currentUser = { id: response.user_id, username, isAdmin: _isAdmin };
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
        const _isAdmin = !!response.is_maintainer;
        localStorage.setItem("auth_user", JSON.stringify({ userId: response.user_id, username: resolvedUsername, isAdmin: _isAdmin, expiresAt: Date.now() + (response.expires_in || 86400) * 1000 }));
        state.currentUser = { id: response.user_id, username: resolvedUsername, isAdmin: _isAdmin };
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
            onPublishKindChange();
        } else if (page === "projectsPage") {
            loadProjects();
        } else if (["skillsPage", "scriptsPage", "mcpServersPage", "hooksPage", "schedulersPage"].includes(page)) {
            const section = document.getElementById(page);
            if (section) loadCatalogItems(section.dataset.kind);
        }
    }

    window.scrollTo(0, 0);
}

// ============================================================
// Git Catalog Pages
// ============================================================

const CATALOG_PAGE_BY_KIND = {
    'skills': 'skillsPage',
    'scripts': 'scriptsPage',
    'mcp-servers': 'mcpServersPage',
    'hooks': 'hooksPage',
    'schedulers': 'schedulersPage',
};

// Page the detail view should return to when the Back button is pressed.
let _detailBackTarget = 'discoverPage';

const CATALOG_LIST_BY_KIND = {
    'skills': 'skillsCatalogList',
    'scripts': 'scriptsCatalogList',
    'mcp-servers': 'mcpServersCatalogList',
    'hooks': 'hooksCatalogList',
    'schedulers': 'schedulersCatalogList',
};

// Project filter select / clear button / results-count element ids per catalog kind
// (each catalog page follows the same hero+toolbar design as Schedulers/Jobs).
const CATALOG_FILTER_IDS_BY_KIND = {
    'skills': { select: 'skillsProjectFilter', clear: 'skillsProjectFilterClear', count: 'skillsResultsCount' },
    'scripts': { select: 'scriptsProjectFilter', clear: 'scriptsProjectFilterClear', count: 'scriptsResultsCount' },
    'mcp-servers': { select: 'mcpServersProjectFilter', clear: 'mcpServersProjectFilterClear', count: 'mcpServersResultsCount' },
    'hooks': { select: 'hooksProjectFilter', clear: 'hooksProjectFilterClear', count: 'hooksResultsCount' },
    'schedulers': { select: 'schedulerProjectFilter', clear: 'schedulerProjectFilterClear', count: 'schedulerResultsCount' },
};

async function loadCatalogItems(kind) {
    const listId = CATALOG_LIST_BY_KIND[kind];
    const list = document.getElementById(listId);
    if (!list) return;
    list.innerHTML = '<div class="loading inline-loading"><div class="spinner"></div><p>Loading items...</p></div>';

    const input = document.querySelector(`.catalog-search[data-kind="${kind}"]`);
    const params = new URLSearchParams({ page: '1', limit: '100' });
    const search = input ? input.value.trim() : '';
    if (search) params.set('search', search);

    try {
        const data = await api.get(`/catalog/${encodeURIComponent(kind)}?${params.toString()}`);
        _catalogItemsRaw[kind] = data.items || [];
        loadCatalogProjectsFilter(kind);
        renderCatalogFilteredList(kind);
    } catch (error) {
        list.innerHTML = `<p class="error-message">Failed to load ${escapeHtml(kind)}: ${escapeHtml(error.message)}</p>`;
    }
}

// ============================================================
// Catalog pages: Project grouping + freeform category tags, shared across every kind
// (per-item "project"/"tags" set via PUT /catalog/{id}, any owner allowed —
// distinct from the unrelated `projects/<name>` git-branch feature above.)
// ============================================================

const _catalogItemsRaw = {};
const _selectedCatalogProject = {};
const CATALOG_ITEM_NOUN_BY_KIND = {
    'schedulers': 'task',
    'skills': 'skill',
    'scripts': 'script',
    'mcp-servers': 'server',
    'hooks': 'hook',
};

function onCatalogProjectFilterChange(kind, project) {
    _selectedCatalogProject[kind] = project;
    const ids = CATALOG_FILTER_IDS_BY_KIND[kind];
    const select = ids ? document.getElementById(ids.select) : null;
    if (select) select.value = project;
    const clearBtn = ids ? document.getElementById(ids.clear) : null;
    if (clearBtn) clearBtn.hidden = !project;
    renderCatalogFilteredList(kind);
}

function renderCatalogFilteredList(kind) {
    const listId = CATALOG_LIST_BY_KIND[kind];
    const list = document.getElementById(listId);
    if (!list) return;
    const rawItems = _catalogItemsRaw[kind] || [];
    const selectedProject = _selectedCatalogProject[kind] || '';
    const items = selectedProject ? rawItems.filter((i) => (i.project || '') === selectedProject) : rawItems;
    const ids = CATALOG_FILTER_IDS_BY_KIND[kind];
    const countEl = ids ? document.getElementById(ids.count) : null;
    const noun = CATALOG_ITEM_NOUN_BY_KIND[kind] || 'item';
    if (countEl) {
        countEl.textContent = selectedProject
            ? `${items.length} of ${rawItems.length} ${noun}${rawItems.length === 1 ? '' : 's'}`
            : `${items.length} ${noun}${items.length === 1 ? '' : 's'}`;
    }
    if (!items.length) {
        list.innerHTML = selectedProject
            ? `<div class="empty-state catalog-empty"><h3>No ${noun}s in this project</h3><p>No ${noun} is currently assigned to this project.</p></div>`
            : '<div class="empty-state catalog-empty"><h3>No items found</h3><p>No matching items were found in the indexed catalog branches.</p></div>';
        return;
    }
    list.innerHTML = items.map(renderCatalogItemWithBadges).join('');
}

async function loadCatalogProjectsFilter(kind) {
    const ids = CATALOG_FILTER_IDS_BY_KIND[kind];
    const select = ids ? document.getElementById(ids.select) : null;
    if (!select) return;
    try {
        const data = await api.get(`/catalog/${encodeURIComponent(kind)}/task-projects`);
        const projects = data.projects || [];
        const current = select.value;
        select.innerHTML = '<option value="">All Projects</option>' +
            projects.map((p) => `<option value="${escapeHtml(p)}">${escapeHtml(p)}</option>`).join('');
        if (current && projects.includes(current)) select.value = current;
        else _selectedCatalogProject[kind] = '';
    } catch (error) {
        console.warn(`Could not load ${kind} task-projects:`, error);
    }
}

function renderCatalogItemWithBadges(item) {
    const base = renderCatalogItem(item);
    const projectBadge = item.project ? `<span class="scheduler-project-badge">📁 ${escapeHtml(item.project)}</span>` : '';
    const tagBadges = (item.tags || []).map((t) => `<span class="scheduler-tag-badge">${escapeHtml(t)}</span>`).join('');
    if (!projectBadge && !tagBadges) return base;
    const tagsRow = `<div class="scheduler-card-tags-row">${projectBadge}${tagBadges}</div>`;
    // Insert the tags row right after the description paragraph, inside the card body.
    return base.replace('</p>\n    </div>\n    <div class="agent-card-footer">', `</p>\n        ${tagsRow}\n    </div>\n    <div class="agent-card-footer">`);
}
function renderCatalogItem(item) {
    const author = item.author_name || item.author_email || 'Unknown author';
    const likes = Number(item.like_count) || 0;
    const comments = Number(item.comment_count) || 0;
    const id = escapeHtml(item.id);
    const name = escapeHtml(item.name || 'Unnamed item');
    const kind = escapeHtml(item.kind || 'catalog');
    const version = escapeHtml(item.version || 'v01.01.01');
    const maturityTier = item.maturity_tier || 'personal';
    const maturityStatus = item.maturity_status || 'new';
    const shortDesc = escapeHtml(truncateWords(item.description || 'No description available yet.', 30));
    return `
<article class="agent-card catalog-card card-status-${escapeHtml(maturityStatus)}" data-catalog-id="${id}" onclick="handleCatalogCardClick(event, '${id}')" style="cursor:pointer;">
    <div class="agent-card-body">
        <div class="agent-card-top">
            ${renderCardMetaRow(kind, maturityStatus, version, maturityTier)}
            <h3 class="agent-card-name">${name}</h3>
            <p class="agent-card-author">by ${escapeHtml(author)}</p>
        </div>
        <p class="agent-card-desc">${shortDesc}</p>
    </div>
    <div class="agent-card-footer">
        <div class="card-stats">
            <button class="like-btn" data-id="${id}" data-liked="false" onclick="event.stopPropagation(); toggleCatalogLikeOnCard('${id}', this)" aria-label="${likes} likes">♡ ${likes}</button>
            <button class="comment-count-btn" onclick="event.stopPropagation(); openCatalogCommentsModal('${id}', '${name}')" aria-label="${comments} comments">💬 ${comments}</button>
        </div>
        <div class="card-actions">
            <button class="btn btn-sm btn-secondary" onclick="event.stopPropagation(); openCatalogInstallConfirm('${id}', '${name}')">Install</button>
        </div>
    </div>
</article>`;
}

/** Guard catalog card clicks so inner buttons/links never trigger the detail view. */
function handleCatalogCardClick(event, itemId) {
    if (event.target.closest('button, a')) return;
    showCatalogDetail(itemId);
}

// ============================================================
// Projects (projects/<name> git branches)
// ============================================================

async function loadProjects() {
    const grid = document.getElementById('projectsGrid');
    const loading = document.getElementById('projectsLoading');
    const emptyState = document.getElementById('projectsEmptyState');
    if (!grid) return;
    grid.innerHTML = '';
    if (emptyState) emptyState.style.display = 'none';
    if (loading) loading.style.display = 'flex';

    try {
        const data = await api.get('/catalog/projects');
        const projects = data.items || [];
        if (!projects.length) {
            if (emptyState) emptyState.style.display = 'block';
            return;
        }
        grid.innerHTML = projects.map(renderProjectCard).join('');
    } catch (error) {
        grid.innerHTML = `<p class="error-message">Failed to load projects: ${escapeHtml(error.message)}</p>`;
    } finally {
        if (loading) loading.style.display = 'none';
    }
}

function renderProjectCard(project) {
    const id = escapeHtml(project.id);
    const name = escapeHtml(project.name || project.id);
    const branch = escapeHtml(project.branch || '');
    return `
<article class="agent-card" onclick="openProjectWindow('${id}')" style="cursor:pointer;">
    <div class="agent-card-body">
        <div class="agent-card-top">
            <span class="badge">📁 project</span>
            <h3 class="agent-card-name">${name}</h3>
            <p class="agent-card-author">${branch}</p>
        </div>
        <p class="agent-card-desc">Project-specific agents, skills &amp; scripts, plus reused main-branch agents.</p>
    </div>
    <div class="agent-card-footer">
        <span class="agent-likes">Click to open in a new window →</span>
    </div>
</article>`;
}

function openProjectWindow(projectId) {
    window.open(`/pages/project-detail.html?project=${encodeURIComponent(projectId)}`, '_blank');
}

async function toggleCatalogLikeOnCard(itemId, btn) {
    if (!state.isAuthenticated) { showModal(); return; }
    const token = localStorage.getItem('auth_token');
    const currentlyLiked = btn.dataset.liked === 'true';
    const action = currentlyLiked ? 'unlike' : 'like';
    try {
        const res = await fetch(`${API_BASE_URL}/catalog/${encodeURIComponent(itemId)}/like`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
            body: JSON.stringify({ action }),
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        btn.dataset.liked = data.is_favorite ? 'true' : 'false';
        btn.textContent = data.is_favorite ? `♥ ${data.like_count}` : `♡ ${data.like_count}`;
        btn.style.color = data.is_favorite ? '#e74c3c' : '';
    } catch (error) {
        showNotification('Could not update like: ' + error.message, 'error');
    }
}

async function installCatalogItem(itemId, itemName) {
    try {
        const resp = await fetch(`${API_BASE_URL}/catalog/${encodeURIComponent(itemId)}/install`);
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const blob = await resp.blob();
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        // Filename is derived from the Content-Disposition header set by the
        // backend, which uses the item's plain display name (no kind/slug/
        // version prefix) so downstream tools showing the filename verbatim
        // (e.g. AAP's scheduler-import prompt) stay short and readable.
        const disposition = resp.headers.get('Content-Disposition') || '';
        const match = /filename="?([^"]+)"?/i.exec(disposition);
        link.download = match ? match[1] : `${itemName || 'catalog-item'}.zip`;
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
        setTimeout(() => URL.revokeObjectURL(url), 5000);
        showNotification(`Downloading ${itemName || 'item'}…`, 'success');
    } catch (error) {
        showNotification('Install download failed: ' + error.message, 'error');
    }
}

// ============================================================
// Catalog Install — shows the item's description + instructions before
// downloading (informational only, download is available immediately).
// ============================================================

let _catalogInstallPending = null;

async function openCatalogInstallConfirm(itemId, itemName) {
    const modal = document.getElementById('catalogInstallConfirmModal');
    if (!modal) return;
    _catalogInstallPending = { id: itemId, name: itemName };

    const nameEl = document.getElementById('catalogInstallConfirmName');
    const versionEl = document.getElementById('catalogInstallConfirmVersion');
    const descEl = document.getElementById('catalogInstallConfirmDescription');
    const bodyEl = document.getElementById('catalogInstallConfirmBody');
    const toggleBtn = document.getElementById('catalogInstallConfirmToggle');
    if (nameEl) nameEl.textContent = itemName || 'this item';
    if (versionEl) versionEl.textContent = '';
    if (descEl) descEl.innerHTML = '';
    if (bodyEl) { bodyEl.innerHTML = '<div class="loading"><div class="spinner"></div><p>Loading instructions…</p></div>'; bodyEl.hidden = true; }
    if (toggleBtn) toggleBtn.textContent = '▶ View details';
    modal.style.display = 'flex';

    try {
        const r = await fetch(`${API_BASE_URL}/catalog/detail/${encodeURIComponent(itemId)}`);
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        const item = await r.json();
        if (versionEl) versionEl.textContent = item.version || 'v01.01.01';
        if (descEl) descEl.innerHTML = _renderMarkdownInSpa(item.description || 'No description available yet.');
        if (bodyEl) {
            bodyEl.innerHTML = item.content
                ? _renderMarkdownInSpa(item.content)
                : '<p style="color:var(--text-muted);font-style:italic">No instructions/content available for this item.</p>';
        }
    } catch (err) {
        if (bodyEl) bodyEl.innerHTML = '<p class="error-message">Failed to load instructions: ' + escapeHtml(err.message) + '</p>';
    }
}

function toggleCatalogInstallConfirmBody() {
    const bodyEl = document.getElementById('catalogInstallConfirmBody');
    const toggleBtn = document.getElementById('catalogInstallConfirmToggle');
    if (!bodyEl || !toggleBtn) return;
    bodyEl.hidden = !bodyEl.hidden;
    toggleBtn.textContent = bodyEl.hidden ? '▶ View details' : '▼ Hide details';
}

/** Toggles a collapsible detail-page section (e.g. "Details"/README content) — the header
 * itself is clickable, and its own arrow button flips ▶/▼ to match the body's visibility. */
function toggleDetailSection(bodyId, headerEl) {
    const bodyEl = document.getElementById(bodyId);
    if (!bodyEl) return;
    bodyEl.hidden = !bodyEl.hidden;
    const arrow = headerEl?.querySelector('.detail-collapse-arrow');
    if (arrow) {
        arrow.textContent = bodyEl.hidden ? '▶' : '▼';
        arrow.setAttribute('aria-label', bodyEl.hidden ? 'Expand' : 'Collapse');
    }
}

function closeCatalogInstallConfirmModal() {
    const modal = document.getElementById('catalogInstallConfirmModal');
    if (modal) modal.style.display = 'none';
    _catalogInstallPending = null;
}

async function confirmCatalogInstallDownload() {
    const btn = document.getElementById('catalogInstallConfirmBtn');
    if (!_catalogInstallPending || (btn && btn.disabled)) return;
    const { id, name } = _catalogInstallPending;
    closeCatalogInstallConfirmModal();
    await installCatalogItem(id, name);
}

function openPublishForKind(kind) {
    navigateTo('publishPage');
    const select = document.getElementById('publishKind');
    if (select) select.value = kind;
    onPublishKindChange();
    document.querySelectorAll('.sidebar-link[data-page]').forEach(l => {
        l.classList.toggle('active', l.getAttribute('data-page') === 'publishPage');
    });
}

function onPublishKindChange() {
    const kind = document.getElementById('publishKind')?.value || 'agents';
    const isAgent = kind === 'agents';
    const title = document.querySelector('#publishPage .page-header h1');
    const nameGroup = document.getElementById('catalogItemNameGroup');
    const descriptionGroup = document.getElementById('catalogItemDescriptionGroup');
    const primaryLabel = document.getElementById('primaryFileLabel');
    const primaryHelp = document.getElementById('primaryFileHelp');
    const fileInput = document.getElementById('agentFile');
    const analyzeBtn = document.getElementById('analyzeBtn');
    const agentFields = document.getElementById('publishFormFields');
    const catalogActions = document.getElementById('catalogPublishActions');
    const skillGroup = document.getElementById('skillFilesList')?.closest('.form-group');
    const toolGroup = document.getElementById('toolFilesList')?.closest('.form-group');
    const catalogItemNameInput = document.getElementById('catalogItemName');
    const agentRequiredFields = [
        document.getElementById('agentName'),
        document.getElementById('agentDescription'),
        document.getElementById('agentCategory'),
        document.getElementById('agentTerms'),
    ];

    if (title) title.textContent = isAgent ? 'Publish an Agent' : `Upload ${_catalogKindLabel(kind)}`;
    if (nameGroup) nameGroup.style.display = isAgent ? 'none' : 'block';
    if (descriptionGroup) descriptionGroup.style.display = isAgent ? 'none' : 'block';
    if (primaryLabel) primaryLabel.innerHTML = isAgent ? 'Agent File <span style="color:#c0392b">*</span>' : 'Files <span style="color:#c0392b">*</span>';
    if (primaryHelp) primaryHelp.innerHTML = isAgent
        ? 'Your main VS Code agent file: <code>.agent.md</code>, <code>.instructions.md</code>, <code>.prompt.md</code>'
        : 'Files will be committed under the matching folder in the git branch.';
    if (fileInput) {
        fileInput.multiple = !isAgent;
        fileInput.accept = isAgent ? '.md,.txt,.zip' : '';
    }
    if (analyzeBtn) analyzeBtn.style.display = isAgent && fileInput && fileInput.files.length ? 'inline-flex' : 'none';
    if (agentFields) agentFields.style.display = isAgent && agentFields.style.display === 'block' ? 'block' : 'none';
    if (catalogActions) catalogActions.style.display = isAgent ? 'none' : 'flex';
    if (skillGroup) skillGroup.style.display = isAgent ? 'block' : 'none';
    if (toolGroup) toolGroup.style.display = isAgent ? 'block' : 'none';

    // Prevent hidden required controls from blocking submit in catalog upload mode.
    agentRequiredFields.forEach((el) => {
        if (!el) return;
        el.required = isAgent;
    });

    // Catalog uploads require item name except for hooks and schedulers
    // (both are single-file uploads named after the file itself).
    if (catalogItemNameInput) {
        catalogItemNameInput.required = !isAgent && kind !== 'hooks' && kind !== 'schedulers';
    }
}

function _catalogKindLabel(kind) {
    return ({
        'skills': 'Skill',
        'scripts': 'Script',
        'mcp-servers': 'MCP-server',
        'hooks': 'Hook',
        'schedulers': 'Scheduler',
    })[kind] || 'Item';
}

function getCurrentAuthUser() {
    if (state.currentUser) return state.currentUser;
    try {
        return JSON.parse(localStorage.getItem('auth_user') || sessionStorage.getItem('auth_user') || 'null');
    } catch (_) {
        return null;
    }
}

function normalizeMaturityStatus(value, fallback = 'new') {
    const normalized = String(value || '').trim().toLowerCase();
    return ['new', 'trial', 'ready'].includes(normalized) ? normalized : fallback;
}

function normalizeMaturityTier(value, fallback = 'personal') {
    const normalized = String(value || '').trim().toLowerCase();
    return ['certified', 'project', 'personal'].includes(normalized) ? normalized : fallback;
}

function maturityTierShortLabel(tier) {
    const normalized = normalizeMaturityTier(tier);
    if (normalized === 'certified') return 'C';
    if (normalized === 'project') return '📁';
    return 'P';
}

function renderMaturityBadges(tier, status) {
    const normalizedTier = normalizeMaturityTier(tier);
    const normalizedStatus = normalizeMaturityStatus(status, normalizedTier === 'certified' ? 'ready' : 'new');
    return `<div class="maturity-badges-row">
        <span class="badge maturity-tier badge-${normalizedTier}">${escapeHtml(maturityTierShortLabel(normalizedTier))}</span>
        <span class="badge maturity-status badge-${normalizedStatus}">${escapeHtml(normalizedStatus)}</span>
    </div>`;
}

function renderCardMetaRow(categoryLabel, status, version, tier) {
    const normalizedTier = normalizeMaturityTier(tier);
    const normalizedStatus = normalizeMaturityStatus(status, normalizedTier === 'certified' ? 'ready' : 'new');
    const safeCategory = escapeHtml(categoryLabel || 'general');
    const safeVersion = escapeHtml(version || 'v01.01.01');
    return `<div class="card-meta-row">
        <div class="card-meta-left">
            <span class="category badge">${safeCategory}</span>
            <span class="badge maturity-status badge-${normalizedStatus}">${escapeHtml(normalizedStatus)}</span>
            <span class="badge version-badge">${safeVersion}</span>
        </div>
        <div class="card-meta-right">
            <span class="badge maturity-tier badge-${normalizedTier}">${escapeHtml(maturityTierShortLabel(normalizedTier))}</span>
        </div>
    </div>`;
}

function canEditCatalogItem(item) {
    const user = getCurrentAuthUser();
    if (!user) return false;
    if (user.isAdmin) return true;
    const username = String(user.username || '').trim().toLowerCase();
    if (!username) return false;
    const branch = String(item?.branch || '').trim().toLowerCase();
    if (branch === `personal/${username}`) return true;
    // Fall back to matching the item's recorded author (the backend's own
    // `_require_catalog_editor` check allows this too) — the branch alone can miss cases
    // like items synced/uploaded outside a plain `personal/<username>` branch.
    const authorName = String(item?.author_name || '').trim().toLowerCase();
    return !!(authorName && authorName === username);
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

        const data = await api.get(`/agents?${params.toString()}`, { headers });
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
    _detailBackTarget = 'discoverPage';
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
        const maturityBadges = renderMaturityBadges(a.maturity_tier || 'personal', a.maturity_status || 'new');
        const adminEditBtn = isAdminUser()
            ? `<button class="btn btn-sm btn-secondary" onclick="openCatalogEditForAgent('${_e(a.id)}')">✏️ Edit</button>
      <button id="detailAiGenBtn" class="btn btn-sm btn-secondary" onclick="aiGenerateFromAgent('${_e(a.id)}')" title="Analyze files and regenerate the description">🤖 AI Gen</button>`
            : '';

        container.innerHTML = `
<div class="detail-view">
  <div class="detail-header">
    <div class="detail-header-main">
      <h1 class="detail-title">${_e(a.name || '')}</h1>
            <div class="detail-header-badges">
                ${a.category ? `<span class="category badge">${_e(a.category)}</span>` : ''}
                <span class="badge version-badge">${_e(a.current_version || 'v01.01.01')}</span>
            </div>
            ${maturityBadges}
    </div>
    <div class="detail-header-actions">
      <button class="btn btn-primary" onclick="installAgent('${_e(a.id)}', '${_e(a.name)}')">Install</button>
      <button id="spaLikeBtn" class="like-btn" data-id="${_e(a.id)}" data-liked="false"
        onclick="toggleLikeOnCard('${_e(a.id)}', this)">♡ ${likes}</button>
      ${repoHtml}
      ${adminEditBtn}
    </div>
  </div>

  <div class="detail-meta">
    ${contributors ? `<span class="detail-meta-item">👤 ${contributors}</span>` : ''}
    ${a.category ? `<span class="detail-meta-item">🏷 ${_e(a.category)}</span>` : ''}
        <span class="detail-meta-item">🚦 ${_e(normalizeMaturityTier(a.maturity_tier || 'personal'))} · ${_e(normalizeMaturityStatus(a.maturity_status || 'new'))}</span>
    ${a.license ? `<span class="detail-meta-item">📄 ${_e(a.license)}</span>` : ''}
  </div>

  <section class="detail-section">
    <h2>Description</h2>
    <div class="detail-manual">${a.description ? _renderMarkdownInSpa(a.description) : '<p style="color:var(--text-muted);font-style:italic">No description provided.</p>'}</div>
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

async function showCatalogDetail(itemId) {
    navigateTo('agentDetailPage');
    const container = document.getElementById('agentDetailContent');
    if (!container) return;
    container.innerHTML = '<div class="loading"><div class="spinner"></div><p>Loading…</p></div>';

    try {
        const token = localStorage.getItem('auth_token');
        const headers = { 'Content-Type': 'application/json' };
        if (token) headers['Authorization'] = `Bearer ${token}`;
        const r = await fetch(`${API_BASE_URL}/catalog/detail/${encodeURIComponent(itemId)}`, { headers });
        if (!r.ok) { container.innerHTML = '<p class="error-message">Item not found.</p>'; return; }
        const item = await r.json();

        const _e = (s) => String(s == null ? '' : s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
        // Remember which catalog page to return to when Back is pressed
        _detailBackTarget = CATALOG_PAGE_BY_KIND[item.kind] || 'discoverPage';
        const author = item.author_name || item.author_email || 'Unknown author';
        const likes = Number(item.like_count) || 0;
        const idArg = JSON.stringify(item.id || '');
        const nameArg = JSON.stringify(item.name || 'Unnamed item');
        const tags = Array.isArray(item.tags) ? item.tags : [];
        const tagsHtml = tags.length
            ? `<div class="detail-tags">${tags.map(t => `<span class="badge">${_e(t)}</span>`).join(' ')}</div>`
            : '';
        const contentHtml = item.content
            ? _renderMarkdownInSpa(item.content)
            : '<p style="color:var(--text-muted);font-style:italic">No content preview available.</p>';
        const contributorsList = Array.isArray(item.contributors)
            ? item.contributors.map(c => typeof c === 'string' ? c : (c && (c.name || c.email) || '')).filter(Boolean)
            : [];
        const contributorsHtml = contributorsList.length
            ? `<span class="detail-meta-item">👥 ${_e(contributorsList.join(', '))}</span>`
            : '';
        const canEdit = canEditCatalogItem(item);
        const maturityBadges = renderMaturityBadges(item.maturity_tier || 'personal', item.maturity_status || 'new');
        const editBtn = canEdit
            ? `<button class="btn btn-sm btn-secondary" onclick='openCatalogEdit(${idArg})'>✏️ Edit</button>`
            : '';
        const deleteBtn = canEdit
            ? `<button class="btn btn-sm btn-danger" onclick='deleteCatalogItem(${idArg}, ${nameArg})'>🗑 Delete</button>`
            : '';
        const aiBtn = isAdminUser()
            ? `<button id="detailAiGenBtn" class="btn btn-sm btn-secondary" onclick='aiGenerateFromDetail(${idArg})' title="Analyze files and regenerate the description">🤖 AI Gen</button>`
            : '';

        container.innerHTML = `
<div class="detail-view">
  <div class="detail-header">
    <div class="detail-header-main">
      <h1 class="detail-title">${_e(item.name || '')}</h1>
            <div class="detail-header-badges">
                <span class="category badge">${_e(item.kind || 'catalog')}</span>
                <span class="badge version-badge">${_e(item.version || 'v01.01.01')}</span>
            </div>
            ${maturityBadges}
    </div>
    <div class="detail-header-actions">
      <button class="btn btn-primary" onclick='openCatalogInstallConfirm(${idArg}, ${nameArg})'>Install</button>
      <button id="spaLikeBtn" class="like-btn" data-id="${_e(item.id)}" data-liked="false"
        onclick="toggleCatalogLikeOnCard('${_e(item.id)}', this)">♡ ${likes}</button>
      <button class="btn btn-sm btn-secondary" onclick='openCatalogCommentsModal(${idArg}, ${nameArg})'>💬 Comments</button>
            ${editBtn}
            ${deleteBtn}
            ${aiBtn}
    </div>
  </div>

  <div class="detail-meta">
    <span class="detail-meta-item">👤 ${_e(author)}</span>
    ${contributorsHtml}
    ${item.category ? `<span class="detail-meta-item">🏷 ${_e(item.category)}</span>` : ''}
        <span class="detail-meta-item">🚦 ${_e(normalizeMaturityTier(item.maturity_tier || 'personal'))} · ${_e(normalizeMaturityStatus(item.maturity_status || 'new'))}</span>
    <span class="detail-meta-item">📦 ${_e(item.kind || 'catalog')}</span>
    ${item.git_path ? `<span class="detail-meta-item">📁 ${_e(item.git_path)}</span>` : ''}
  </div>

  <section class="detail-section">
    <h2>Description</h2>
    <div class="detail-manual">${item.description ? _renderMarkdownInSpa(item.description) : '<p style="color:var(--text-muted);font-style:italic">No description available yet.</p>'}</div>
    ${tagsHtml}
  </section>

  <section class="detail-section">
    <h2 class="detail-collapsible-header" onclick="toggleDetailSection('detailContentBody', this)">
        <button type="button" class="detail-collapse-arrow" aria-label="Expand">▶</button>
        Details
    </h2>
    <div class="detail-manual" id="detailContentBody" hidden>${contentHtml}</div>
  </section>
</div>`;
    } catch (err) {
        console.error('Failed to load catalog detail:', err);
        container.innerHTML = '<p class="error-message">Failed to load details. Please try again.</p>';
    }
}

// ============================================================
// Admin editing (maintainers only) — edit catalog items on main branch
// ============================================================

/** True if the currently signed-in user is an admin/maintainer. */
function isAdminUser() {
    if (state.currentUser && state.currentUser.isAdmin) return true;
    try {
        const _au = JSON.parse(localStorage.getItem('auth_user') || sessionStorage.getItem('auth_user') || 'null');
        return !!(_au && _au.isAdmin);
    } catch (_) { return false; }
}

let _editingCatalogItem = null;

/**
 * Deletes a catalog item after confirmation: removes its file from git
 * (server-side commit + push on the item's own branch) and deactivates it,
 * so it disappears from its catalog page. Same owner/maintainer permission
 * as Edit — the button is only rendered when `canEditCatalogItem` is true.
 */
async function deleteCatalogItem(itemId, itemName) {
    if (!confirm(`Delete "${itemName || 'this item'}"? This removes it from git and cannot be undone.`)) {
        return;
    }
    try {
        const token = localStorage.getItem('auth_token') || sessionStorage.getItem('auth_token');
        const res = await fetch(`${API_BASE_URL}/catalog/${encodeURIComponent(itemId)}`, {
            method: 'DELETE',
            headers: { 'Authorization': `Bearer ${token}` },
        });
        if (!res.ok) {
            let detail = `HTTP ${res.status}`;
            try { detail = (await res.json()).detail || detail; } catch (_) { /* ignore */ }
            throw new Error(typeof detail === 'string' ? detail : JSON.stringify(detail));
        }
        showNotification(`Deleted "${itemName || 'item'}".`, 'success');
        // Instantly drop it from whichever cached catalog list it belonged to too
        // (belt-and-braces alongside navigateTo's own fresh refetch below).
        for (const kind of Object.keys(_catalogItemsRaw)) {
            _catalogItemsRaw[kind] = _catalogItemsRaw[kind].filter((i) => String(i.id) !== String(itemId));
        }
        navigateTo(_detailBackTarget || 'discoverPage');
    } catch (err) {
        showNotification('Delete failed: ' + err.message, 'error');
    }
}

/** Open the admin edit modal for a catalog item, prefilled from its detail. */
async function openCatalogEdit(itemId) {
    try {
        const token = localStorage.getItem('auth_token') || sessionStorage.getItem('auth_token');
        const headers = { 'Content-Type': 'application/json' };
        if (token) headers['Authorization'] = `Bearer ${token}`;
        const r = await fetch(`${API_BASE_URL}/catalog/detail/${encodeURIComponent(itemId)}`, { headers });
        if (!r.ok) { showNotification('Could not load item for editing.', 'error'); return; }
        const item = await r.json();
        _showCatalogEditModal(item);
    } catch (err) {
        console.error('openCatalogEdit failed:', err);
        showNotification('Could not open editor.', 'error');
    }
}

/** Open the admin edit modal for an agent by resolving its catalog item. */
async function openCatalogEditForAgent(agentId) {
    if (!isAdminUser()) { showNotification('Admin privileges required.', 'error'); return; }
    try {
        const token = localStorage.getItem('auth_token') || sessionStorage.getItem('auth_token');
        const headers = { 'Content-Type': 'application/json' };
        if (token) headers['Authorization'] = `Bearer ${token}`;
        const r = await fetch(`${API_BASE_URL}/catalog/agent/${encodeURIComponent(agentId)}`, { headers });
        if (r.status === 404) {
            showNotification('This agent is not backed by a git catalog item and cannot be edited on main.', 'error');
            return;
        }
        if (!r.ok) { showNotification('Could not load agent for editing.', 'error'); return; }
        const item = await r.json();
        _showCatalogEditModal(item);
    } catch (err) {
        console.error('openCatalogEditForAgent failed:', err);
        showNotification('Could not open editor.', 'error');
    }
}

function _showCatalogEditModal(item) {
    _editingCatalogItem = item;
    const modal = document.getElementById('catalogEditModal');
    if (!modal) { showNotification('Editor UI is unavailable.', 'error'); return; }
    const adminMode = isAdminUser();
    // Scheduler tasks: the owner may edit name/description themselves (mirrors the backend's
    // own `can_edit_name_description` in catalog.py) — content/category/authors stay admin-only.
    const canEditNameDescription = adminMode || item.kind === 'schedulers';
    document.getElementById('catalogEditName').value = item.name || '';
    document.getElementById('catalogEditDescription').value = item.description || '';
    setDescriptionMode('catalogEditDescription', 'write');
    document.getElementById('catalogEditContent').value = item.content || '';
    const catEl = document.getElementById('catalogEditCategory');
    if (catEl) catEl.value = item.category || '';
    const authEl = document.getElementById('catalogEditAuthors');
    if (authEl) authEl.value = _contributorsToText(item.contributors);
    const maturityEl = document.getElementById('catalogEditMaturityStatus');
    if (maturityEl) maturityEl.value = normalizeMaturityStatus(item.maturity_status, item.maturity_tier === 'certified' ? 'ready' : 'new');
    const meta = document.getElementById('catalogEditMeta');
    if (meta) meta.textContent = `${item.kind || 'catalog'} · ${item.branch || 'main'}${item.git_path ? ' · ' + item.git_path : ''}`;
    ['catalogEditName', 'catalogEditDescription'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.disabled = !canEditNameDescription;
    });
    ['catalogEditContent', 'catalogEditCategory', 'catalogEditAuthors'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.disabled = !adminMode;
    });
    // Every kind now has its own freeform, owner-editable Project + Category/Tags rows —
    // hide the single admin-only Category field for non-admins entirely (not the same feature).
    const categoryGroup = document.getElementById('catalogEditCategoryGroup');
    if (categoryGroup) categoryGroup.style.display = adminMode ? '' : 'none';

    const projectGroup = document.getElementById('catalogEditProjectGroup');
    const tagsGroup = document.getElementById('catalogEditTagsGroup');
    if (projectGroup) projectGroup.style.display = '';
    if (tagsGroup) tagsGroup.style.display = '';
    const projectEl = document.getElementById('catalogEditProject');
    const tagsEl = document.getElementById('catalogEditTags');
    if (projectEl) projectEl.value = item.project || '';
    if (tagsEl) tagsEl.value = (item.tags || []).join(', ');
    Promise.all([
        api.get(`/catalog/${encodeURIComponent(item.kind)}/task-projects`).catch(() => ({ projects: [] })),
        api.get(`/catalog/${encodeURIComponent(item.kind)}/task-tags`).catch(() => ({ tags: [] })),
    ]).then(([projectData, tagData]) => {
        const projectDatalist = document.getElementById('catalogEditProjectDatalist');
        if (projectDatalist) projectDatalist.innerHTML = (projectData.projects || []).map((p) => `<option value="${escapeHtml(p)}">`).join('');
        const tagsDatalist = document.getElementById('catalogEditTagsDatalist');
        if (tagsDatalist) tagsDatalist.innerHTML = (tagData.tags || []).map((t) => `<option value="${escapeHtml(t)}">`).join('');
    });

    const aiBtn = document.getElementById('catalogEditAiBtn');
    if (aiBtn) aiBtn.style.display = adminMode ? 'inline-flex' : 'none';
    const saveBtn = document.getElementById('catalogEditSaveBtn');
    if (saveBtn) saveBtn.textContent = adminMode ? 'Save to branch' : (canEditNameDescription ? 'Save' : 'Save status');
    modal.style.display = 'flex';
}

/** Insert simple Jira-style formatting (bold / bullet list) into a description textarea at
 * the cursor, or wrapped around the current selection. Deliberately minimal — no WYSIWYG. */
function formatDescriptionField(textareaId, kind) {
    const el = document.getElementById(textareaId);
    if (!el) return;
    if (kind === 'autoformat') {
        el.value = autoFormatDescription(el.value);
        el.focus();
        return;
    }
    const start = el.selectionStart, end = el.selectionEnd;
    const selected = el.value.slice(start, end);
    let insertion;
    if (kind === 'bold') {
        insertion = `**${selected || 'bold text'}**`;
    } else {
        const lines = (selected || 'list item').split('\n');
        insertion = lines.map((line) => (line.startsWith('- ') ? line : `- ${line}`)).join('\n');
    }
    el.value = el.value.slice(0, start) + insertion + el.value.slice(end);
    el.focus();
    el.selectionStart = start;
    el.selectionEnd = start + insertion.length;
}

/** Reformats a messy, single-paragraph "intro - Item A - Item B - Item C" description
 * (common shape for AI-generated summaries, e.g. of AAP scheduler task steps) into a proper
 * intro paragraph + bullet list. Splits only on " - " immediately before a capitalized word,
 * so it doesn't break on em-dashes ("—") or hyphenated words within an item. Returns the
 * original text unchanged if fewer than 2 list-like segments are found. */
function autoFormatDescription(text) {
    const trimmed = (text || '').trim();
    const parts = trimmed.split(/\s+-\s+(?=[A-Z])/).map((p) => p.trim()).filter(Boolean);
    if (parts.length < 2) return text;
    const [intro, ...items] = parts;
    return [intro, '', ...items.map((item) => `- ${item}`)].join('\n');
}

/** Toggles a description field between its raw "Write" textarea and a rendered "Preview" —
 * ids are derived from the textarea's own id (e.g. catalogEditDescription ->
 * catalogEditDescriptionPreview / catalogEditWriteTab / catalogEditPreviewTab). */
function setDescriptionMode(textareaId, mode) {
    const textarea = document.getElementById(textareaId);
    const preview = document.getElementById(`${textareaId}Preview`);
    const writeTab = document.getElementById(textareaId.replace('Description', 'WriteTab'));
    const previewTab = document.getElementById(textareaId.replace('Description', 'PreviewTab'));
    if (!textarea || !preview) return;
    const isPreview = mode === 'preview';
    textarea.hidden = isPreview;
    preview.hidden = !isPreview;
    if (isPreview) preview.innerHTML = _renderMarkdownInSpa(textarea.value || '');
    if (writeTab) writeTab.classList.toggle('active', !isPreview);
    if (previewTab) previewTab.classList.toggle('active', isPreview);
}

/** Convert a contributors array (strings or {name}) into a comma-separated string. */
function _contributorsToText(contributors) {
    if (!Array.isArray(contributors)) return '';
    return contributors
        .map(c => (typeof c === 'string' ? c : (c && (c.name || c.email) || '')))
        .filter(Boolean)
        .join(', ');
}

function closeCatalogEditModal() {
    const modal = document.getElementById('catalogEditModal');
    if (modal) modal.style.display = 'none';
    _editingCatalogItem = null;
}

/** Save catalog edits: PUT /catalog/{id} (admin-only fields vs. owner-editable name/description
 * for schedulers are enforced server-side; disabled fields here just submit their unchanged value). */
async function submitCatalogEdit(evt) {
    if (evt && evt.preventDefault) evt.preventDefault();
    if (!_editingCatalogItem) return;
    const itemId = _editingCatalogItem.id;
    const name = document.getElementById('catalogEditName').value.trim();
    const description = document.getElementById('catalogEditDescription').value.trim();
    const content = document.getElementById('catalogEditContent').value;
    const category = (document.getElementById('catalogEditCategory') || {}).value || '';
    const authorsRaw = (document.getElementById('catalogEditAuthors') || {}).value || '';
    const maturityStatus = (document.getElementById('catalogEditMaturityStatus') || {}).value || 'new';
    const contributors = authorsRaw.split(',').map(s => s.trim()).filter(Boolean);
    const payload = { name, description, content, category: category.trim(), contributors, maturity_status: maturityStatus };
    // Project/tags: now shown (and thus always safe to include) for every kind's Edit modal.
    payload.project = (document.getElementById('catalogEditProject') || {}).value?.trim() || '';
    payload.tags = ((document.getElementById('catalogEditTags') || {}).value || '').split(',').map(s => s.trim()).filter(Boolean);
    const saveBtn = document.getElementById('catalogEditSaveBtn');
    if (saveBtn) { saveBtn.disabled = true; saveBtn.textContent = 'Saving…'; }
    try {
        const token = localStorage.getItem('auth_token') || sessionStorage.getItem('auth_token');
        const r = await fetch(`${API_BASE_URL}/catalog/${encodeURIComponent(itemId)}`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
            body: JSON.stringify(payload),
        });
        if (!r.ok) {
            let msg = 'Save failed.';
            try { const b = await r.json(); if (b.detail) msg = typeof b.detail === 'string' ? b.detail : JSON.stringify(b.detail); } catch (_) {}
            showNotification(msg, 'error');
            return;
        }
        const updated = await r.json();
        closeCatalogEditModal();
        showNotification('Saved successfully.', 'success');
        // Refresh the detail view
        if (updated && updated.id) showCatalogDetail(updated.id);
    } catch (err) {
        console.error('submitCatalogEdit failed:', err);
        showNotification('Save failed: ' + err.message, 'error');
    } finally {
        if (saveBtn) { saveBtn.disabled = false; saveBtn.textContent = isAdminUser() ? 'Save to branch' : 'Save status'; }
    }
}

/**
 * AI-generate a fresh description by analyzing the item's files.
 * When the edit modal is open, fills the description field (save=false).
 * Otherwise (called from the detail page) generates + saves, then reloads (save=true).
 */
let _aiGenTargetItem = null;
let _aiGenInProgress = false;

/** Toggle the busy state for all AI Gen buttons (disable + show progress label). */
function _setAiGenBusy(busy) {
    _aiGenInProgress = busy;
    ['catalogEditAiBtn', 'detailAiGenBtn'].forEach(id => {
        const b = document.getElementById(id);
        if (!b) return;
        b.disabled = busy;
        if (busy) {
            if (b.dataset._label === undefined) b.dataset._label = b.textContent;
            b.textContent = '🤖 Generating…';
        } else if (b.dataset._label !== undefined) {
            b.textContent = b.dataset._label;
            delete b.dataset._label;
        }
    });
}

async function aiGenerateDescription(save, reloadFn) {
    const item = _editingCatalogItem || _aiGenTargetItem;
    if (!item) { showNotification('No item selected.', 'error'); return; }
    if (!isAdminUser()) { showNotification('Admin privileges required.', 'error'); return; }
    // Guard against concurrent/double clicks (used when called directly from the modal button).
    const _ownBusy = !_aiGenInProgress;
    if (_ownBusy) _setAiGenBusy(true);
    try {
        const token = localStorage.getItem('auth_token') || sessionStorage.getItem('auth_token');
        const r = await fetch(`${API_BASE_URL}/catalog/${encodeURIComponent(item.id)}/generate-description?save=${save ? 'true' : 'false'}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
        });
        if (!r.ok) {
            let msg = 'AI generation failed.';
            try { const b = await r.json(); if (b.detail) msg = typeof b.detail === 'string' ? b.detail : JSON.stringify(b.detail); } catch (_) {}
            showNotification(msg, 'error');
            return;
        }
        const result = await r.json();
        const desc = (result && result.description) || '';
        if (!desc) { showNotification('AI returned no description.', 'error'); return; }
        if (!save) {
            const descEl = document.getElementById('catalogEditDescription');
            if (descEl) descEl.value = desc;
            showNotification('AI description generated — review and Save.', 'success');
        } else {
            showNotification('AI description generated and saved.', 'success');
            if (typeof reloadFn === 'function') reloadFn();
            else showCatalogDetail(item.id);
        }
    } catch (err) {
        console.error('aiGenerateDescription failed:', err);
        showNotification('AI generation failed: ' + err.message, 'error');
    } finally {
        if (_ownBusy) _setAiGenBusy(false);
    }
}

/** Trigger AI generation directly from the detail page (fetches item first). */
async function aiGenerateFromDetail(itemId) {
    if (_aiGenInProgress) return;
    if (!isAdminUser()) { showNotification('Admin privileges required.', 'error'); return; }
    _setAiGenBusy(true);
    try {
        const token = localStorage.getItem('auth_token') || sessionStorage.getItem('auth_token');
        const headers = { 'Content-Type': 'application/json' };
        if (token) headers['Authorization'] = `Bearer ${token}`;
        const r = await fetch(`${API_BASE_URL}/catalog/detail/${encodeURIComponent(itemId)}`, { headers });
        if (!r.ok) { showNotification('Could not load item.', 'error'); return; }
        _aiGenTargetItem = await r.json();
        await aiGenerateDescription(true);
    } finally {
        _aiGenTargetItem = null;
        _setAiGenBusy(false);
    }
}

/** Trigger AI generation for an agent (resolves its catalog item first). */
async function aiGenerateFromAgent(agentId) {
    if (_aiGenInProgress) return;
    if (!isAdminUser()) { showNotification('Admin privileges required.', 'error'); return; }
    _setAiGenBusy(true);
    try {
        const token = localStorage.getItem('auth_token') || sessionStorage.getItem('auth_token');
        const headers = { 'Content-Type': 'application/json' };
        if (token) headers['Authorization'] = `Bearer ${token}`;
        const r = await fetch(`${API_BASE_URL}/catalog/agent/${encodeURIComponent(agentId)}`, { headers });
        if (r.status === 404) {
            showNotification('This agent is not backed by a git catalog item.', 'error');
            return;
        }
        if (!r.ok) { showNotification('Could not load agent.', 'error'); return; }
        const item = await r.json();
        _aiGenTargetItem = item;
        // Save + reload the agent detail (not the catalog detail).
        await aiGenerateDescription(true, () => showAgentDetail(agentId));
    } finally {
        _aiGenTargetItem = null;
        _setAiGenBusy(false);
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
        document.getElementById('editAgentMaturityStatus').value = normalizeMaturityStatus(agent.maturity_status, agent.maturity_tier === 'certified' ? 'ready' : 'new');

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
        maturity_status: document.getElementById('editAgentMaturityStatus').value || 'new',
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
let _commentsResourceType = 'agent';

async function openCommentsModal(agentId, agentName) {
    _commentsAgentId = agentId;
    _commentsResourceType = 'agent';
    document.getElementById('commentsModalTitle').textContent = `Comments — ${agentName}`;
    document.getElementById('commentContent').value = '';
    document.getElementById('commentsModal').style.display = 'flex';

    const isLoggedIn = !!localStorage.getItem('auth_token');
    document.getElementById('commentForm').style.display = isLoggedIn ? 'block' : 'none';
    document.getElementById('commentsLoginPrompt').style.display = isLoggedIn ? 'none' : 'block';

    await loadComments(agentId);
}

async function openCatalogCommentsModal(itemId, itemName) {
    _commentsAgentId = itemId;
    _commentsResourceType = 'catalog';
    document.getElementById('commentsModalTitle').textContent = `Comments — ${itemName}`;
    document.getElementById('commentContent').value = '';
    document.getElementById('commentsModal').style.display = 'flex';

    const isLoggedIn = !!localStorage.getItem('auth_token');
    document.getElementById('commentForm').style.display = isLoggedIn ? 'block' : 'none';
    document.getElementById('commentsLoginPrompt').style.display = isLoggedIn ? 'none' : 'block';

    await loadComments(itemId);
}

function closeCommentsModal() {
    document.getElementById('commentsModal').style.display = 'none';
    _commentsAgentId = null;
    _commentsResourceType = 'agent';
}

async function loadComments(agentId) {
    const list = document.getElementById('commentsList');
    list.innerHTML = '<p class="comments-loading">Loading comments…</p>';
    try {
        const endpoint = _commentsResourceType === 'catalog'
            ? `${API_BASE_URL}/catalog/${encodeURIComponent(agentId)}/comments`
            : `${API_BASE_URL}/agents/${encodeURIComponent(agentId)}/comments`;
        const res = await fetch(endpoint);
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
        const endpoint = _commentsResourceType === 'catalog'
            ? `${API_BASE_URL}/catalog/${encodeURIComponent(_commentsAgentId)}/comments`
            : `${API_BASE_URL}/agents/${encodeURIComponent(_commentsAgentId)}/comments`;
        const res = await fetch(endpoint, {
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
        const _card = _commentsResourceType === 'catalog'
            ? document.querySelector(`[data-catalog-id="${_commentsAgentId}"]`)
            : document.querySelector(`[data-agent-id="${_commentsAgentId}"]`);
        if (_card) {
            const _btn = _card.querySelector('.comment-count-btn');
            if (_btn) {
                const _cur = parseInt(_btn.textContent.replace('💬', '').trim()) || 0;
                _btn.textContent = `💬 ${_cur + 1}`;
                _btn.setAttribute('aria-label', `${_cur + 1} comments`);
            }
        }
        if (_commentsResourceType === 'agent') {
            const _agentIdx = state.agents.findIndex(a => String(a.id) === String(_commentsAgentId));
            if (_agentIdx !== -1) state.agents[_agentIdx].comment_count = (state.agents[_agentIdx].comment_count || 0) + 1;
        }
    } catch (err) {
        showNotification('Failed to post comment: ' + err.message, 'error');
    }
}

// ============================================================
// Agent Publishing
// ============================================================

/** Show/hide the Analyze button whenever the agent file input changes */
function onAgentFileChange(file) {
    const kind = document.getElementById('publishKind')?.value || 'agents';
    if (kind !== 'agents') return;
    const btn = document.getElementById('analyzeBtn');
    if (btn) btn.style.display = file ? 'inline-flex' : 'none';
    // Reset analysis status when a new file is chosen
    const statusEl = document.getElementById('analyzeStatus');
    if (statusEl) { statusEl.style.display = 'none'; statusEl.className = 'analyze-status'; }
    document.getElementById('publishFormFields').style.display = 'none';
}

/** Add a new skill file row */
function addSkillFileRow() {
    const list = document.getElementById('skillFilesList');
    const row = document.createElement('div');
    row.className = 'file-row';
    row.innerHTML = `<input type="file" class="skill-file-input" accept=".md,.txt">
        <button type="button" class="btn-remove-file" onclick="removeFileRow(this)" title="Remove">×</button>`;
    list.appendChild(row);
}

/** Add a new tool file row */
function addToolFileRow() {
    // Tool/script attachments are temporarily disabled — see Tool Files note in the publish form.
    showNotification('Script attachments are temporarily disabled. Please contact the AI community for help.', 'info');
}

/** Remove a file row; keep at least one empty row */
function removeFileRow(btn) {
    const list = btn.closest('div[id]') || btn.closest('.file-row').parentElement;
    const row = btn.closest('.file-row');
    if (list.querySelectorAll('.file-row').length > 1) {
        row.remove();
    } else {
        row.querySelector('input').value = '';
    }
}

/** Collect all attached skill files (non-empty inputs) */
function _getSkillFiles() {
    return Array.from(document.querySelectorAll('#skillFilesList .skill-file-input'))
        .map(i => i.files && i.files[0]).filter(Boolean);
}

/** Collect all attached tool files (non-empty inputs) */
function _getToolFiles() {
    return Array.from(document.querySelectorAll('#toolFilesList .tool-file-input'))
        .map(i => i.files && i.files[0]).filter(Boolean);
}

/** Called by the Analyze button — sends all files to /api/agents/analyze */
async function triggerAnalysis() {
    const agentFileInput = document.getElementById('agentFile');
    const file = agentFileInput && agentFileInput.files && agentFileInput.files[0];
    if (!file) { showNotification('Please select an agent file first.', 'error'); return; }
    await analyzeAgentFile(file);
}

/** Sends agent + skill + tool files to /api/agents/analyze for LLM analysis */
async function analyzeAgentFile(file) {
    const statusEl = document.getElementById('analyzeStatus');
    const fieldsEl = document.getElementById('publishFormFields');
    const btnSpinner = document.getElementById('analyzeBtnSpinner');

    statusEl.style.display = 'block';
    statusEl.className = 'analyze-status analyzing';
    statusEl.innerHTML = '<span class="analyze-spinner"></span> Analyzing files with AI…';
    fieldsEl.style.display = 'none';
    if (btnSpinner) btnSpinner.style.display = 'inline-block';

    const formData = new FormData();
    formData.append('agent_file', file);
    _getSkillFiles().forEach(f => formData.append('skill_files', f));
    _getToolFiles().forEach(f => formData.append('tool_files', f));

    const token = localStorage.getItem('auth_token');
    const headers = {};
    if (token) headers['Authorization'] = `Bearer ${token}`;

    try {
        const response = await fetch(`${API_BASE_URL}/agents/analyze`, {
            method: 'POST', headers, body: formData,
        });
        if (!response.ok) throw new Error(await response.text() || `HTTP ${response.status}`);
        const data = await response.json();

        // Name: LLM > manual heading > filename
        const _rawFallback = file.name.replace(/\.(md|zip)$/i,'').replace(/[-_]/g,' ')
            .replace(/\b\w/g,c=>c.toUpperCase()).substring(0,74);
        const fallbackName = /agent$/i.test(_rawFallback) ? _rawFallback : (_rawFallback + ' Agent');
        const _SKIP_NAMES = new Set(['role','instructions','overview','context','guidelines','background','description','prompt']);
        let _llmName = (data.name || '').trim();
        if (!_llmName || _SKIP_NAMES.has(_llmName.replace(/\s*agent\s*$/i,'').trim().toLowerCase())) {
            const _m = (data.manual || '').match(/^#\s+(.+)$/m);
            if (_m) { const _c = _m[1].trim().substring(0,74); if (_c && !_SKIP_NAMES.has(_c.replace(/\s*agent\s*$/i,'').trim().toLowerCase())) _llmName = _c; }
        }
        if (_llmName && !/agent$/i.test(_llmName)) _llmName = (_llmName + ' Agent').substring(0,80);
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

        if (!data.is_valid_vscode_agent) {
            statusEl.className = 'analyze-status warning';
            const reason = data.validation_message ? ` Reason: ${data.validation_message}` : '';
            statusEl.innerHTML = `<strong>⚠️ This file may not be a VS Code agent.</strong>${reason}
                <div style="margin-top:8px">
                    <button type="button" class="btn btn-sm btn-primary" onclick="confirmNonAgentPublish()">Publish Anyway</button>
                    <button type="button" class="btn btn-sm btn-ghost" onclick="resetPublishForm()">Choose Another File</button>
                </div>`;
        } else {
            statusEl.className = 'analyze-status success';
            statusEl.innerHTML = '✓ Valid VS Code agent detected. Fields have been auto-filled — review and publish.';
            fieldsEl.style.display = 'block';
        }
    } catch (err) {
        console.error('Analyze failed:', err);
        statusEl.className = 'analyze-status error';
        statusEl.innerHTML = '⚠️ Could not analyze file automatically. Please fill in the fields manually.';
        const _rawFb = file.name.replace(/\.(md|zip)$/i,'').replace(/[-_]/g,' ')
            .replace(/\b\w/g,c=>c.toUpperCase()).substring(0,74);
        const _fb = /agent$/i.test(_rawFb) ? _rawFb : (_rawFb + ' Agent');
        const nameInput = document.getElementById('agentName');
        if (nameInput && !nameInput.value) nameInput.value = _fb;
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

/** Reset the publish form so the user can pick different files */
function resetPublishForm() {
    document.getElementById('agentFile').value = '';
    document.getElementById('analyzeBtn').style.display = 'none';
    // Reset skill/tool lists to one empty row each
    document.getElementById('skillFilesList').innerHTML = `<div class="file-row"><input type="file" class="skill-file-input" accept=".md,.txt"><button type="button" class="btn-remove-file" onclick="removeFileRow(this)" title="Remove">×</button></div>`;
    document.getElementById('toolFilesList').innerHTML = `<div class="file-row"><input type="file" class="tool-file-input" accept=".py,.bat,.sh,.ps1,.js,.ts,.rb,.go,.java,.cs,.cpp,.c,.yaml,.yml,.json,.toml" disabled></div>`;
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

    if (_publishInProgress) {
        showNotification('Publish is already in progress. Please wait.', 'info');
        return;
    }

    const publishKind = document.getElementById('publishKind')?.value || 'agents';
    const submitBtn = publishKind === 'agents'
        ? document.getElementById('publishSubmitBtn')
        : document.getElementById('catalogPublishSubmitBtn');
    const originalBtnText = submitBtn ? submitBtn.textContent : 'Publish';

    _publishInProgress = true;
    if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.textContent = publishKind === 'agents' ? 'Publishing...' : 'Uploading...';
    }

    try {
        if (publishKind !== 'agents') {
            await publishCatalogItem(publishKind);
            return;
        }

    // Build FormData manually — HTML field names differ from backend param names
    const formData = new FormData();

    // Required: agent file
    const agentFileInput = document.getElementById('agentFile');
    if (!agentFileInput || !agentFileInput.files[0]) {
        showNotification('Please select an agent file.', 'error');
        return;
    }
    formData.append('agent_file', agentFileInput.files[0]);

    // Skill files
    _getSkillFiles().forEach(f => formData.append('skill_files', f));
    // Tool files
    _getToolFiles().forEach(f => formData.append('tool_files', f));

    // Required: name
    const name = (document.getElementById('agentName')?.value || '').trim();
    if (!name) {
        showNotification('Agent name is required.', 'error');
        return;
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

        // Duplicate check: allow same-user duplicate, confirm for other-user duplicate.
        try {
            const dup = await api.get(`/agents/duplicate-check?name=${encodeURIComponent(name)}`);
            if (dup && dup.exists) {
                if (dup.same_user_exists) {
                    showNotification('You already have an agent with this name. It will publish to your same personal branch.', 'info');
                }
                if (Array.isArray(dup.other_users) && dup.other_users.length) {
                    const ownerLabel = dup.other_users
                        .map(u => u.username || u.email || 'unknown user')
                        .join(', ');
                    const proceed = window.confirm(
                        `An agent named "${name}" already exists by: ${ownerLabel}.\n\nDo you want to create another one with the same name?`
                    );
                    if (!proceed) {
                        showNotification('Publish cancelled.', 'info');
                        return;
                    }
                    formData.append('allow_existing_other_user', 'true');
                }
            }
        } catch (dupErr) {
            console.warn('Could not check duplicate agent names:', dupErr);
        }

        await api.uploadFile('/agents', formData);
        showNotification('Agent published successfully!', 'success');
        document.getElementById('publishForm').reset();
        resetPublishForm();
        navigateTo('myAgentsPage');
        document.querySelectorAll('.sidebar-link[data-page]').forEach(l => {
            l.classList.toggle('active', l.getAttribute('data-page') === 'myAgentsPage');
        });
    } catch (error) {
        _maybeShowGitUploadPopup(error.message);
        showNotification('Failed to publish agent: ' + error.message, 'error');
    } finally {
        _publishInProgress = false;
        if (submitBtn) {
            submitBtn.disabled = false;
            submitBtn.textContent = originalBtnText;
        }
    }
}

async function publishCatalogItem(kind) {
    const fileInput = document.getElementById('agentFile');
    const files = fileInput && fileInput.files ? Array.from(fileInput.files) : [];
    if (!files.length) {
        showNotification('Please select at least one file.', 'error');
        return;
    }

    const itemName = (document.getElementById('catalogItemName')?.value || '').trim();
    if (kind !== 'hooks' && kind !== 'schedulers' && !itemName) {
        showNotification('Item name is required.', 'error');
        return;
    }

    const formData = new FormData();
    if (itemName) formData.append('item_name', itemName);
    const itemDescription = (document.getElementById('catalogItemDescription')?.value || '').trim();
    if (itemDescription) formData.append('description', itemDescription);
    files.forEach(file => formData.append('files', file));

    // Duplicate check for non-agent catalog kinds with explicit user confirmation.
    if (itemName && (kind === 'skills' || kind === 'scripts')) {
        try {
            const dup = await api.get(`/catalog/${encodeURIComponent(kind)}/duplicate-check?item_name=${encodeURIComponent(itemName)}`);
            if (dup && dup.exists) {
                if (dup.same_user_exists) {
                    showNotification(`You already have a ${_catalogKindLabel(kind).toLowerCase()} with this name. Upload will continue on your same branch.`, 'info');
                }
                if (Array.isArray(dup.other_users) && dup.other_users.length) {
                    const ownerLabel = dup.other_users
                        .map(u => u.author_name || u.author_email || 'unknown user')
                        .join(', ');
                    const proceed = window.confirm(
                        `A ${_catalogKindLabel(kind)} named "${itemName}" already exists by: ${ownerLabel}.\n\nDo you want to create another one with the same name?`
                    );
                    if (!proceed) {
                        showNotification('Upload cancelled.', 'info');
                        return;
                    }
                    formData.append('allow_existing_other_user', 'true');
                }
            }
        } catch (dupErr) {
            console.warn(`Could not check duplicate ${kind} names:`, dupErr);
        }
    }

    try {
        const result = await api.uploadFile(`/catalog/${encodeURIComponent(kind)}/upload`, formData);
        showNotification(`Uploaded to ${result.branch}`, 'success');
        document.getElementById('publishForm').reset();
        onPublishKindChange();
        const targetPage = CATALOG_PAGE_BY_KIND[kind] || 'discoverPage';
        navigateTo(targetPage);
        document.querySelectorAll('.sidebar-link[data-page]').forEach(l => {
            l.classList.toggle('active', l.getAttribute('data-page') === targetPage);
        });
    } catch (error) {
        _maybeShowGitUploadPopup(error.message);
        showNotification('Upload failed: ' + error.message, 'error');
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
            <p style="margin-top:0.75rem;text-align:center;font-size:0.85rem;">
                <a href="#" id="forgotPwdLink" style="color:#6366f1;text-decoration:none;">Forgot password?</a>
                &nbsp;·&nbsp;
                Don't have an account? <a href="#" onclick="showSignUpForm(); return false;">Sign Up</a>
            </p>
        </form>

        <!-- Forgot password panel (hidden by default) -->
        <div id="forgotPwdPanel" style="display:none">
            <h2>Reset Password</h2>
            <p style="color:var(--text-muted,#888);font-size:0.875rem;margin-bottom:1rem;">Enter your email or username and we'll send you a reset link.</p>
            <div class="form-group">
                <label>Email or Username</label>
                <input type="text" id="forgotPwdInput" placeholder="e.g. john.zhao@aumovio.com" autocomplete="username">
                <span class="field-error" id="forgotPwdErr" style="display:none"></span>
            </div>
            <div id="forgotPwdSuccess" style="display:none;background:rgba(34,197,94,.1);border:1px solid #22c55e;border-radius:6px;padding:.6rem .9rem;color:#22c55e;font-size:.85rem;margin-bottom:.75rem;"></div>
            <div style="display:flex;gap:.75rem;justify-content:space-between;align-items:center;margin-top:.5rem;">
                <a href="#" id="backToSignIn" style="font-size:.85rem;color:#6366f1;text-decoration:none;">&#8592; Back to Sign In</a>
                <button class="btn btn-primary" id="forgotPwdSubmit">Send Reset Link</button>
            </div>
        </div>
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

    // Forgot password flow
    const forgotLink  = document.getElementById("forgotPwdLink");
    const backLink    = document.getElementById("backToSignIn");
    const signInForm2 = document.getElementById("signInForm");
    const forgotPanel = document.getElementById("forgotPwdPanel");
    const forgotInput = document.getElementById("forgotPwdInput");
    const forgotErr   = document.getElementById("forgotPwdErr");
    const forgotOk    = document.getElementById("forgotPwdSuccess");
    const forgotBtn   = document.getElementById("forgotPwdSubmit");

    if (forgotLink) {
        forgotLink.addEventListener("click", e => {
            e.preventDefault();
            if (signInForm2)  signInForm2.style.display  = "none";
            if (forgotPanel)  forgotPanel.style.display  = "block";
            if (forgotInput)  forgotInput.value = "";
            if (forgotErr)    forgotErr.style.display    = "none";
            if (forgotOk)     forgotOk.style.display     = "none";
            if (forgotBtn)    forgotBtn.style.display     = "inline-block";
            setTimeout(() => forgotInput && forgotInput.focus(), 50);
        });
    }
    if (backLink) {
        backLink.addEventListener("click", e => {
            e.preventDefault();
            if (forgotPanel)  forgotPanel.style.display  = "none";
            if (signInForm2)  signInForm2.style.display  = "block";
        });
    }
    if (forgotBtn) {
        forgotBtn.addEventListener("click", async () => {
            const identifier = (forgotInput ? forgotInput.value : "").trim();
            if (forgotErr)  forgotErr.style.display  = "none";
            if (forgotOk)   forgotOk.style.display   = "none";
            if (!identifier) {
                if (forgotErr) { forgotErr.textContent = "Please enter your email or username."; forgotErr.style.display = "block"; }
                return;
            }
            forgotBtn.disabled = true;
            forgotBtn.textContent = "Sending…";
            try {
                const res  = await fetch(`${API_BASE_URL}/auth/forgot-password`, {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ identifier }),
                });
                const data = await res.json();
                if (res.ok) {
                    if (forgotOk)  {
                        forgotOk.innerHTML = data.message
                            || "If an account with that address exists, a password reset email has been sent. Please check your inbox.";
                        forgotOk.style.display = "block";
                    }
                    if (forgotBtn)   forgotBtn.style.display = "none";
                } else {
                    if (forgotErr) { forgotErr.textContent = data.detail || "Something went wrong."; forgotErr.style.display = "block"; }
                }
            } catch {
                if (forgotErr) { forgotErr.textContent = "Network error. Please try again."; forgotErr.style.display = "block"; }
            } finally {
                forgotBtn.disabled = false;
                forgotBtn.textContent = "Send Reset Link";
            }
        });
    }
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

    document.querySelectorAll('.catalog-search').forEach((input) => {
        let timer = null;
        input.addEventListener('input', () => {
            clearTimeout(timer);
            timer = setTimeout(() => loadCatalogItems(input.dataset.kind), 250);
        });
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
        let _savedIsAdmin = false;
        let _tokenExpired = false;
        // Priority 1: flat auth_username key (most reliable)
        _savedUsername = localStorage.getItem("auth_username") || sessionStorage.getItem("auth_username") || "";
        try {
            const _authUser = JSON.parse(
                localStorage.getItem("auth_user") || sessionStorage.getItem("auth_user") || "null"
            );
            if (!_savedUsername && _authUser && _authUser.username) _savedUsername = _authUser.username;
            if (_authUser && _authUser.isAdmin) _savedIsAdmin = true;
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
            state.currentUser = { id: _savedUserId, username: _savedUsername, isAdmin: _savedIsAdmin };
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
                        if (user && state.currentUser) {
                            if (user.username) state.currentUser.username = user.username;
                            state.currentUser.isAdmin = !!user.is_maintainer;
                            // Persist username in both flat key and auth_user blob
                            if (user.username) localStorage.setItem('auth_username', user.username);
                            try {
                                const _au = JSON.parse(localStorage.getItem('auth_user') || 'null');
                                if (_au) { if (user.username) _au.username = user.username; _au.isAdmin = !!user.is_maintainer; localStorage.setItem('auth_user', JSON.stringify(_au)); }
                            } catch (_) {}
                            updateAuthUI();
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
        navigateTo(_detailBackTarget || "discoverPage");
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

function truncateWords(text, maxWords) {
    const words = String(text).trim().split(/\s+/);
    if (words.length <= maxWords) return words.join(' ');
    return words.slice(0, maxWords).join(' ') + '...';
}
