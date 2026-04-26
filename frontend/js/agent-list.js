/**
 * Agent list manager for the My Agents page (T077).
 * Loads the current user's agents, renders them in the table,
 * and wires up Edit / Delete / auth-gate behaviour.
 */
(function () {
    'use strict';

    const API_BASE = '/api/agents';

    // -------------------------------------------------------------------------
    // Public API
    // -------------------------------------------------------------------------
    window.AgentListManager = {
        refresh: loadAgents,
    };

    // -------------------------------------------------------------------------
    // Boot
    // -------------------------------------------------------------------------
    document.addEventListener('DOMContentLoaded', async () => {
        await _checkAuth();
        await _loadEditDialog();
        await loadAgents();
    });

    // -------------------------------------------------------------------------
    // Auth gate
    // -------------------------------------------------------------------------
    async function _checkAuth() {
        const managerView = document.getElementById('managerView');
        const authRequired = document.getElementById('authRequired');

        const token = window.AuthService && AuthService.getToken ? AuthService.getToken() : _readTokenFromStorage();
        if (!token) {
            if (managerView) managerView.style.display = 'none';
            if (authRequired) authRequired.style.display = 'block';
            return;
        }

        // Update nav
        const authNavBtn = document.getElementById('authNavBtn');
        if (authNavBtn) {
            authNavBtn.textContent = 'Sign Out';
            authNavBtn.addEventListener('click', (e) => {
                e.preventDefault();
                localStorage.removeItem('auth_token');
                window.location.href = '/pages/login.html';
            });
        }
    }

    function _readTokenFromStorage() {
        return localStorage.getItem('auth_token') || null;
    }

    // -------------------------------------------------------------------------
    // Load agents
    // -------------------------------------------------------------------------
    async function loadAgents() {
        const token = _readTokenFromStorage();
        if (!token) return;

        const tbody = document.getElementById('agentTableBody');
        if (!tbody) return;

        tbody.innerHTML = '<tr><td colspan="5" style="text-align:center;padding:1.5rem;color:#888;">Loading…</td></tr>';

        try {
            const response = await fetch(`${API_BASE}?author=me&limit=100`, {
                headers: { 'Authorization': `Bearer ${token}` },
            });

            if (!response.ok) {
                _renderTableError(tbody, 'Failed to load agents.');
                return;
            }

            const data = await response.json();
            const agents = data.agents || [];
            _renderTable(tbody, agents);
        } catch {
            _renderTableError(tbody, 'Network error. Could not load agents.');
        }
    }

    function _renderTable(tbody, agents) {
        if (agents.length === 0) {
            tbody.innerHTML = `
                <tr id="emptyRow">
                    <td colspan="5" style="text-align:center;color:#888;padding:2rem;">
                        No agents yet. Click <strong>Upload Agent</strong> to add one.
                    </td>
                </tr>`;
            return;
        }

        tbody.innerHTML = '';
        agents.forEach(agent => {
            const tr = document.createElement('tr');
            tr.dataset.agentId = agent.id;

            const latestVersion = (agent.versions && agent.versions.length > 0)
                ? agent.versions[agent.versions.length - 1].version_number
                : '—';

            const statusBadge = agent.is_active
                ? '<span class="badge badge-active">Active</span>'
                : '<span class="badge badge-inactive">Inactive</span>';

            tr.innerHTML = `
                <td><a href="/pages/agent-detail.html?id=${_esc(agent.id)}">${_esc(agent.name)}</a></td>
                <td>${_esc(agent.category || '—')}</td>
                <td>${_esc(latestVersion)}</td>
                <td>${statusBadge}</td>
                <td>
                    <div class="action-group">
                        <button class="btn-secondary" data-action="edit"   data-id="${_esc(agent.id)}">Edit</button>
                        <button class="btn-danger"    data-action="delete" data-id="${_esc(agent.id)}" data-name="${_esc(agent.name)}">Delete</button>
                    </div>
                </td>`;
            tbody.appendChild(tr);
        });

        // Wire action buttons
        tbody.querySelectorAll('[data-action="edit"]').forEach(btn => {
            btn.addEventListener('click', () => _openEditDialog(btn.dataset.id, agents));
        });
        tbody.querySelectorAll('[data-action="delete"]').forEach(btn => {
            btn.addEventListener('click', () => _confirmDelete(btn.dataset.id, btn.dataset.name));
        });
    }

    function _renderTableError(tbody, message) {
        tbody.innerHTML = `<tr><td colspan="5" style="color:#c0392b;text-align:center;padding:1.5rem;">${_esc(message)}</td></tr>`;
    }

    // -------------------------------------------------------------------------
    // Edit dialog
    // -------------------------------------------------------------------------
    async function _loadEditDialog() {
        const container = document.getElementById('editDialogContainer');
        if (!container) return;
        try {
            const html = await fetch('../components/edit-dialog.html').then(r => r.text());
            container.innerHTML = html;
            _attachEditDialogListeners();
        } catch {
            // non-fatal — edit dialog just won't open
        }
    }

    function _attachEditDialogListeners() {
        const closeBtn = document.getElementById('editDialogClose');
        const cancelBtn = document.getElementById('editCancelBtn');
        const form = document.getElementById('editForm');

        if (closeBtn) closeBtn.addEventListener('click', _closeEditDialog);
        if (cancelBtn) cancelBtn.addEventListener('click', _closeEditDialog);
        if (form) form.addEventListener('submit', _handleEditSubmit);

        // Close on backdrop click
        const dialog = document.getElementById('editDialog');
        if (dialog) {
            dialog.addEventListener('click', (e) => {
                if (e.target === dialog) _closeEditDialog();
            });
        }
    }

    function _openEditDialog(agentId, agents) {
        const agent = agents.find(a => a.id === agentId);
        if (!agent) return;

        document.getElementById('editAgentId').value = agent.id;
        document.getElementById('editName').value = agent.name || '';
        document.getElementById('editCategory').value = agent.category || '';
        document.getElementById('editDescription').value = agent.description || '';
        document.getElementById('editRepoUrl').value = agent.repository_url || '';

        const formError = document.getElementById('editFormError');
        if (formError) formError.style.display = 'none';

        const dialog = document.getElementById('editDialog');
        if (dialog) {
            dialog.style.display = 'flex';
            document.getElementById('editName').focus();
        }
    }

    function _closeEditDialog() {
        const dialog = document.getElementById('editDialog');
        if (dialog) dialog.style.display = 'none';
    }

    async function _handleEditSubmit(e) {
        e.preventDefault();
        const agentId = document.getElementById('editAgentId').value;
        const saveBtn = document.getElementById('editSaveBtn');
        const formError = document.getElementById('editFormError');

        const payload = {
            name: document.getElementById('editName').value.trim() || undefined,
            category: document.getElementById('editCategory').value || undefined,
            description: document.getElementById('editDescription').value.trim() || undefined,
            repository_url: document.getElementById('editRepoUrl').value.trim() || undefined,
        };

        _setButtonState(saveBtn, true, 'Saving…');
        if (formError) formError.style.display = 'none';

        try {
            const token = _readTokenFromStorage();
            const response = await fetch(`${API_BASE}/${agentId}`, {
                method: 'PUT',
                headers: {
                    'Content-Type': 'application/json',
                    'Authorization': `Bearer ${token}`,
                },
                body: JSON.stringify(payload),
            });

            if (!response.ok) {
                const err = await response.json().catch(() => ({}));
                const msg = err.detail || err.error || 'Save failed.';
                if (formError) {
                    formError.textContent = msg;
                    formError.style.display = 'block';
                }
                return;
            }

            _closeEditDialog();
            _notify('Agent updated.', 'success');
            await loadAgents();
        } catch {
            if (formError) {
                formError.textContent = 'Network error. Please try again.';
                formError.style.display = 'block';
            }
        } finally {
            _setButtonState(saveBtn, false, 'Save Changes');
        }
    }

    // -------------------------------------------------------------------------
    // Delete
    // -------------------------------------------------------------------------
    async function _confirmDelete(agentId, agentName) {
        // Simple confirm dialog — replace with custom modal for production
        const confirmed = window.confirm(`Delete "${agentName}"? This cannot be undone.`);
        if (!confirmed) return;

        const token = _readTokenFromStorage();

        try {
            const response = await fetch(`${API_BASE}/${agentId}`, {
                method: 'DELETE',
                headers: { 'Authorization': `Bearer ${token}` },
            });

            if (response.status === 204 || response.ok) {
                _notify(`"${agentName}" deleted.`, 'success');
                await loadAgents();
            } else if (response.status === 403) {
                _notify('You are not the author of this agent.', 'error');
            } else {
                _notify('Delete failed. Please try again.', 'error');
            }
        } catch {
            _notify('Network error. Could not delete agent.', 'error');
        }
    }

    // -------------------------------------------------------------------------
    // Utilities
    // -------------------------------------------------------------------------
    function _esc(str) {
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function _setButtonState(btn, disabled, text) {
        if (!btn) return;
        btn.disabled = disabled;
        btn.textContent = text;
    }

    function _notify(message, type) {
        const container = document.getElementById('notify');
        if (!container) return;
        const el = document.createElement('div');
        el.className = `notification notification-${type}`;
        el.textContent = message;
        container.appendChild(el);
        setTimeout(() => el.remove(), 5000);
    }

}());
