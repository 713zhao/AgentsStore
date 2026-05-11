/**
 * agent-detail.js — Loads and renders agent detail page.
 *
 * Reads ?id=<uuid> from the URL, fetches GET /api/agents/{id},
 * and populates the #agentDetail article.
 */

(function (window) {
    'use strict';

    const API_BASE = ['localhost', '127.0.0.1'].includes(window.location.hostname)
        ? 'http://localhost:8001/api'
        : '/api';

    /** Extract a URL query parameter by name. */
    function _getParam(name) {
        const params = new URLSearchParams(window.location.search);
        return params.get(name) || '';
    }

    /** Escape HTML to prevent XSS from API data. */
    function _esc(str) {
        if (str == null) return '';
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');
    }

    /**
     * Minimal Markdown-to-HTML renderer for common patterns.
     * Only handles: headings (##, ###), bold, inline code, code blocks,
     * unordered lists, and paragraphs.
     * Does NOT use innerHTML on raw unsanitised text — strings go through _esc first.
     */
    function _renderMarkdown(md) {
        if (!md) return '<p>No documentation available.</p>';
        const lines = md.split('\n');
        const html = [];
        let inCode = false;
        let inList = false;

        for (let i = 0; i < lines.length; i++) {
            let line = lines[i];

            // Code block fence
            if (line.startsWith('```')) {
                if (inList) { html.push('</ul>'); inList = false; }
                if (inCode) {
                    html.push('</code></pre>');
                    inCode = false;
                } else {
                    const lang = _esc(line.slice(3).trim());
                    html.push(`<pre><code${lang ? ' class="language-' + lang + '"' : ''}>`);
                    inCode = true;
                }
                continue;
            }
            if (inCode) {
                html.push(_esc(line));
                continue;
            }

            // Headings
            if (line.startsWith('### ')) {
                if (inList) { html.push('</ul>'); inList = false; }
                html.push(`<h3>${_esc(line.slice(4))}</h3>`);
                continue;
            }
            if (line.startsWith('## ')) {
                if (inList) { html.push('</ul>'); inList = false; }
                html.push(`<h2>${_esc(line.slice(3))}</h2>`);
                continue;
            }
            if (line.startsWith('# ')) {
                if (inList) { html.push('</ul>'); inList = false; }
                html.push(`<h1>${_esc(line.slice(2))}</h1>`);
                continue;
            }

            // Unordered list item
            if (line.startsWith('- ') || line.startsWith('* ')) {
                if (!inList) { html.push('<ul>'); inList = true; }
                html.push(`<li>${_inlineFormat(_esc(line.slice(2)))}</li>`);
                continue;
            }

            // End list on blank or non-list line
            if (inList) { html.push('</ul>'); inList = false; }

            // Blank line = paragraph break
            if (line.trim() === '') {
                html.push('<br>');
                continue;
            }

            html.push(`<p>${_inlineFormat(_esc(line))}</p>`);
        }

        if (inList) html.push('</ul>');
        if (inCode) html.push('</code></pre>');

        return html.join('\n');
    }

    /** Apply **bold** and `code` inline formatting to an already-escaped string. */
    function _inlineFormat(str) {
        // Bold: **text**
        str = str.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
        // Code: `text`
        str = str.replace(/`([^`]+)`/g, '<code>$1</code>');
        return str;
    }

    /** Populate the version <select> and the version history table. */
    function _renderVersions(versions) {
        const select = document.getElementById('versionSelect');
        const tbody = document.getElementById('versionTableBody');

        if (!versions || versions.length === 0) {
            if (select) select.innerHTML = '<option>No versions</option>';
            if (tbody) tbody.innerHTML = '<tr><td colspan="3">No version history available.</td></tr>';
            return;
        }

        if (select) {
            select.innerHTML = versions.map(function (v) {
                return `<option value="${_esc(v.id)}">${_esc(v.version_number)}</option>`;
            }).join('');
        }

        if (tbody) {
            tbody.innerHTML = versions.map(function (v) {
                const date = v.created_at ? new Date(v.created_at).toLocaleDateString() : '—';
                const status = v.is_active ? '<span class="badge badge-green">Active</span>' : '<span class="badge">Inactive</span>';
                return `<tr>
                    <td>${_esc(v.version_number)}</td>
                    <td>${_esc(date)}</td>
                    <td>${status}</td>
                </tr>`;
            }).join('');
        }
    }

    /** Render the full agent detail into the DOM. */
    function _renderAgent(agent) {
        document.title = `${agent.name || 'Agent'} — UX Agents Store`;

        const set = function (id, value) {
            const el = document.getElementById(id);
            if (el) el.textContent = _esc(value);
        };
        const setHTML = function (id, html) {
            const el = document.getElementById(id);
            if (el) el.innerHTML = html;
        };

        set('detailName', agent.name || '');
        set('detailCategory', agent.category || '');
        set('detailLikes', `♡ ${Number(agent.like_count) || 0} likes`);

        const authorName = agent.author ? (agent.author.username || agent.author.email || '') : '';
        set('detailAuthor', authorName);

        // Repository link
        const repoLink = document.getElementById('detailRepoLink');
        if (repoLink) {
            if (agent.repository_url) {
                repoLink.href = agent.repository_url;
                repoLink.style.display = 'inline';
            } else {
                repoLink.style.display = 'none';
            }
        }

        set('detailDescription', agent.description || '');

        // Manual (rendered as safe markdown)
        setHTML('detailManual', _renderMarkdown(agent.manual || ''));

        _renderVersions(agent.versions || []);

        // Install button: wire up via install-modal if available
        const installBtn = document.getElementById('installBtn');
        if (installBtn) {
            installBtn.setAttribute('data-agent-id', _esc(agent.id || ''));
            installBtn.setAttribute('data-agent-name', _esc(agent.name || ''));
            installBtn.addEventListener('click', function () {
                console.log('Install button clicked for agent:', agent.name, 'ID:', agent.id);
                if (window.InstallModal && window.InstallModal.open) {
                    console.log('Opening install modal...');
                    window.InstallModal.open(agent.id, agent.name);
                } else {
                    console.error('InstallModal not available. window.InstallModal:', window.InstallModal);
                }
            });
        }

        // Like button
        const likeBtn = document.getElementById('likeBtn');
        if (likeBtn) {
            likeBtn.addEventListener('click', function () {
                // Like functionality will be wired in Phase 5+
                likeBtn.textContent = '♥ Liked';
                likeBtn.disabled = true;
            });
        }

        // Share button
        const shareBtn = document.getElementById('shareBtn');
        if (shareBtn) {
            shareBtn.addEventListener('click', function () {
                if (navigator.clipboard) {
                    navigator.clipboard.writeText(window.location.href).then(function () {
                        shareBtn.textContent = 'Copied!';
                        setTimeout(function () { shareBtn.textContent = 'Share'; }, 2000);
                    });
                }
            });
        }

        // Show detail, hide loading
        const loading = document.getElementById('loadingDetail');
        const detail = document.getElementById('agentDetail');
        if (loading) loading.style.display = 'none';
        if (detail) detail.style.display = 'block';
    }

    /** Show error state. */
    function _showError() {
        const loading = document.getElementById('loadingDetail');
        const error = document.getElementById('detailError');
        if (loading) loading.style.display = 'none';
        if (error) error.style.display = 'block';
    }

    /** Fetch agent data and render, or show error. */
    async function loadAgentDetail() {
        const agentId = _getParam('id');
        if (!agentId) {
            _showError();
            return;
        }

        try {
            const token = window.AuthService ? window.AuthService.getToken() : null;
            const headers = { 'Content-Type': 'application/json' };
            if (token) headers['Authorization'] = `Bearer ${token}`;

            const response = await fetch(`${API_BASE}/agents/${encodeURIComponent(agentId)}`, {
                method: 'GET',
                headers,
            });

            if (response.status === 404) {
                _showError();
                return;
            }

            if (!response.ok) {
                _showError();
                return;
            }

            const agent = await response.json();
            _renderAgent(agent);

        } catch (err) {
            console.error('Failed to load agent detail:', err);
            _showError();
        }
    }

    // Auto-load on DOMContentLoaded
    document.addEventListener('DOMContentLoaded', function () {
        loadAgentDetail();
    });

    window.AgentDetail = {
        loadAgentDetail,
    };

}(window));
