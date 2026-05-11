/**
 * Version history UI (T085).
 * Populates #versionSelect dropdown and #versionTableBody,
 * and wires up rollback buttons for agent authors.
 */
(function (global) {
    'use strict';

    const API_BASE = ['localhost', '127.0.0.1'].includes(window.location.hostname)
        ? 'http://localhost:8001/api/agents'
        : '/api/agents';

    async function loadVersionHistory(agentId) {
        if (!agentId) return;

        try {
            const token = localStorage.getItem('auth_token');
            const headers = token ? { 'Authorization': `Bearer ${token}` } : {};
            const r = await fetch(`${API_BASE}/${agentId}/versions?limit=50`, { headers });
            if (!r.ok) return;

            const data = await r.json();
            const versions = data.versions || [];

            _populateSelect(versions);
            _populateTable(versions, agentId);
        } catch (e) {
            console.warn('Version history unavailable', e);
        }
    }

    function _populateSelect(versions) {
        const sel = document.getElementById('versionSelect');
        if (!sel) return;
        sel.innerHTML = '';
        versions.forEach(v => {
            const opt = document.createElement('option');
            opt.value = v.version_number;
            opt.textContent = `v${v.version_number}${v.is_active ? ' (active)' : ''}`;
            if (v.is_active) opt.selected = true;
            sel.appendChild(opt);
        });
    }

    function _populateTable(versions, agentId) {
        const tbody = document.getElementById('versionTableBody');
        if (!tbody) return;
        tbody.innerHTML = '';

        const token = localStorage.getItem('auth_token');

        versions.forEach(v => {
            const tr = document.createElement('tr');
            const releaseDate = v.created_at
                ? new Date(v.created_at).toLocaleDateString()
                : '—';
            const statusBadge = v.is_active
                ? '<span style="color:#155724;font-weight:600">Active</span>'
                : '<span style="color:#888">Archived</span>';

            const rollbackCell = token && !v.is_active
                ? `<button class="btn btn-secondary" onclick="VersionHistory.rollback('${agentId}','${v.version_number}')" style="font-size:0.8rem;padding:0.25rem 0.6rem">Rollback</button>`
                : '';

            tr.innerHTML = `
                <td>v${_esc(v.version_number)}</td>
                <td>${_esc(releaseDate)}</td>
                <td>${statusBadge} ${rollbackCell}</td>`;
            tbody.appendChild(tr);
        });
    }

    async function rollback(agentId, version) {
        const token = localStorage.getItem('auth_token');
        if (!token) return;

        if (!confirm(`Roll back to version ${version}?`)) return;

        try {
            const r = await fetch(`${API_BASE}/${agentId}/version/${version}/rollback`, {
                method: 'POST',
                headers: { 'Authorization': `Bearer ${token}` },
            });
            if (r.ok) {
                alert(`Rolled back to v${version}.`);
                await loadVersionHistory(agentId);
            } else {
                const err = await r.json().catch(() => ({}));
                alert(err.detail || 'Rollback failed.');
            }
        } catch {
            alert('Network error during rollback.');
        }
    }

    function _esc(str) {
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;');
    }

    global.VersionHistory = { loadVersionHistory, rollback };

}(window));
