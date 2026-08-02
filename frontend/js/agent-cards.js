/**
 * agent-cards.js — renders agent cards into #agentsGrid.
 *
 * Exported API:
 *   renderAgents(agents)           — render array of agent objects into the grid
 *   renderError(message)           — show error message in place of cards
 *   showLoading()                  — show spinner
 *   hideLoading()                  — hide spinner
 *   showEmptyState(hasSearch)      — show empty-state message
 */

(function (window) {
    'use strict';

    // Track which agents are in the user's collection
    let userCollectionIds = new Set();

    // Load user's collection (async)
    async function _loadCollection() {
        const token = _getToken();
        if (!token) {
            console.log('[Agent Cards] No token, skipping collection load');
            return;
        }

        try {
            console.log('[Agent Cards] Loading collection...');
            // Note: backend max limit is 100, must include page parameter
            const response = await fetch(`${_getAPIBase()}/agents/collection/my-agents?page=1&limit=100`, {
                headers: { 'Authorization': `Bearer ${token}` },
            });
            
            if (!response.ok) {
                console.warn('[Agent Cards] Collection API returned:', response.status);
                const text = await response.text();
                console.warn('[Agent Cards] Response body:', text);
                return;
            }

            const data = await response.json();
            if (data && data.agents) {
                userCollectionIds = new Set(data.agents.map(a => a.id));
                console.log('[Agent Cards] Loaded collection with', userCollectionIds.size, 'agents');
                console.log('[Agent Cards] Agent IDs:', Array.from(userCollectionIds));
            }
        } catch (err) {
            console.error('[Agent Cards] Failed to load collection:', err);
        }
    }

    // Public API to load collection
    window.loadCollectionData = _loadCollection;

    // Try to initialize when page loads
    document.addEventListener('DOMContentLoaded', () => {
        _loadCollection().catch(err => console.error('[Agent Cards] Init error:', err));
    });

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

    /** Build a single card's HTML string. */
    function _buildCard(agent) {
        const name = _esc(agent.name || 'Unnamed Agent');
        const description = _esc(agent.description || 'No description provided.');
        const category = _esc(agent.category || '');
        const version = _esc(agent.current_version || 'v01.01.01');
        const maturityTier = _esc(agent.maturity_tier || 'personal');
        const maturityStatus = _esc(agent.maturity_status || 'new');
        const likes = Number(agent.like_count) || 0;
        const comments = Number(agent.comment_count) || 0;
        const id = _esc(agent.id || '');

        // Contributors list — fall back to author username
        let contributorDisplay = '';
        if (Array.isArray(agent.contributors) && agent.contributors.length > 0) {
            contributorDisplay = agent.contributors.slice(0, 3).map(_esc).join(', ');
        } else if (agent.author) {
            contributorDisplay = _esc(agent.author.username || agent.author.email || '');
        }

        // Truncate description to 140 chars for card preview
        const shortDesc = description.length > 140 ? description.slice(0, 137) + '…' : description;

        // Check if current user owns this agent
        const currentUser = _getCurrentUser();
        const isOwner = currentUser && agent.author_id && currentUser.userId === agent.author_id;
        
        // Determine which buttons to show
        let actionButtons = '';
        if (isOwner && currentUser) {
            // Show edit/delete for owner
            actionButtons = `
            <button class="btn btn-sm btn-secondary" onclick="editAgent('${id}')">Edit</button>
            <button class="btn btn-sm btn-danger" onclick="deleteAgent('${id}', '${_esc(agent.name)}')">Delete</button>`;
        } else if (currentUser) {
            // Check if already in collection
            const isInCollection = userCollectionIds.has(agent.id);
            if (isInCollection) {
                // Show "Added" button (disabled)
                actionButtons = `<button class="btn btn-sm btn-success" disabled>✓ Added</button>`;
            } else {
                // Show "Add" button
                actionButtons = `<button class="btn btn-sm btn-primary" onclick="addAgentToCollection('${id}', '${_esc(agent.name)}')">+ Add</button>`;
            }
        }

        return `
<article class="agent-card card-status-${maturityStatus}" data-agent-id="${id}" onclick="showAgentDetail('${id}')" style="cursor:pointer;">
    <div class="agent-card-body">
        <div class="agent-card-top">
            <div class="card-meta-row">
                <div class="card-meta-left">
                    ${category ? `<span class="category badge">${category}</span>` : `<span class="category badge">general</span>`}
                    <span class="badge maturity-status badge-${maturityStatus}">${maturityStatus}</span>
                    <span class="badge version-badge">${version}</span>
                </div>
                <div class="card-meta-right">
                    <span class="badge maturity-tier badge-${maturityTier}">${maturityTier === 'certified' ? 'C' : (maturityTier === 'project' ? '📁' : 'P')}</span>
                </div>
            </div>
            <h3 class="agent-card-name">${name}</h3>
            ${contributorDisplay ? `<p class="agent-card-author">by ${contributorDisplay}</p>` : ''}
        </div>
        <p class="agent-card-desc">${shortDesc}</p>
    </div>
    <div class="agent-card-footer">
        <div class="card-stats">
            <button class="like-btn" data-id="${id}" data-liked="false" onclick="event.stopPropagation(); toggleLikeOnCard('${id}', this)" aria-label="${likes} likes">♡ ${likes}</button>
            <button class="comment-count-btn" onclick="event.stopPropagation(); openCommentsModal('${id}', '${name}')" aria-label="${comments} comments">💬 ${comments}</button>
        </div>
        <div class="card-actions" onclick="event.stopPropagation();">
            <button class="btn btn-sm btn-secondary" onclick="installAgent('${id}', '${name}')">Install</button>
            ${actionButtons}
        </div>
    </div>
</article>`.trim();
    }

    /** Get current authenticated user info from storage. */
    function _getCurrentUser() {
        if (typeof getAuthUser === 'function') {
            return getAuthUser();
        }
        // Fallback to reading from storage directly
        const raw = localStorage.getItem('auth_user') || sessionStorage.getItem('auth_user');
        if (!raw) return null;
        try { return JSON.parse(raw); } catch { return null; }
    }

    /**
     * Render an array of agent objects into #agentsGrid.
     * Hides loading and empty-state elements.
     */
    function renderAgents(agents) {
        const grid = document.getElementById('agentsGrid');
        const loading = document.getElementById('loadingSpinner');
        const emptyState = document.getElementById('emptyState');

        if (loading) loading.style.display = 'none';
        if (emptyState) emptyState.style.display = 'none';

        if (!grid) return;

        if (!agents || agents.length === 0) {
            grid.innerHTML = '';
            showEmptyState(true);
            return;
        }

        grid.innerHTML = agents.map(_buildCard).join('');
    }

    /** Show a spinner while loading. */
    function showLoading() {
        const loading = document.getElementById('loadingSpinner');
        const grid = document.getElementById('agentsGrid');
        const emptyState = document.getElementById('emptyState');
        if (loading) loading.style.display = 'flex';
        if (grid) grid.innerHTML = '';
        if (emptyState) emptyState.style.display = 'none';
    }

    /** Hide loading spinner. */
    function hideLoading() {
        const loading = document.getElementById('loadingSpinner');
        if (loading) loading.style.display = 'none';
    }

    /** Show empty state message. */
    function showEmptyState(hasSearch) {
        const emptyState = document.getElementById('emptyState');
        if (!emptyState) return;
        emptyState.style.display = 'block';
        const msg = emptyState.querySelector('p');
        if (msg) {
            msg.textContent = hasSearch
                ? 'No agents match your search. Try a different term or clear the filters.'
                : 'No agents available yet. Check back soon!';
        }
    }

    /** Show an error message in place of the grid. */
    function renderError(message) {
        const grid = document.getElementById('agentsGrid');
        const loading = document.getElementById('loadingSpinner');
        if (loading) loading.style.display = 'none';
        if (grid) {
            grid.innerHTML = `<p class="error-message" role="alert">${_esc(message)}</p>`;
        }
    }

    /** Add agent to user's collection (My Agents). */
    async function addAgentToCollection(agentId, agentName) {
        const token = _getToken();
        if (!token) {
            alert('Please sign in to add agents to your collection.');
            window.location.href = '/pages/login.html';
            return;
        }

        try {
            const response = await fetch(`${_getAPIBase()}/agents/${agentId}/add`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'Authorization': `Bearer ${token}`,
                },
            });

            if (response.ok) {
                // Add to local collection tracking
                userCollectionIds.add(agentId);
                console.log('[Agent Cards] Added to collection. Total:', userCollectionIds.size);

                // Update the button on the card immediately
                const card = document.querySelector(`[data-agent-id="${agentId}"]`);
                if (card) {
                    const btn = card.querySelector('.btn-primary, .btn-success');
                    if (btn) {
                        btn.className = 'btn btn-sm btn-success';
                        btn.textContent = '✓ Added';
                        btn.disabled = true;
                        btn.onclick = null;
                    }
                }

                alert(`✓ "${agentName}" added to your collection!\n\nGo to "My Agents" to see it.`);
                
                // Refresh manager page if it's open in the background
                if (typeof window.AgentListManager !== 'undefined' && window.AgentListManager.refresh) {
                    window.AgentListManager.refresh();
                }
            } else {
                const error = await response.json();
                alert(`Error: ${error.detail || 'Failed to add agent'}`);
            }
        } catch (err) {
            alert(`Error: ${err.message}`);
        }
    }

    /** Edit agent (only available on manager page, but stub here). */
    function editAgent(agentId) {
        // This is called from manager.html, not from discovery page
        console.warn('editAgent() called from discovery page context');
    }

    /** Delete agent (only available on manager page, but stub here). */
    function deleteAgent(agentId, agentName) {
        // This is called from manager.html, not from discovery page
        console.warn('deleteAgent() called from discovery page context');
    }

    function _getToken() {
        return localStorage.getItem('auth_token') || sessionStorage.getItem('auth_token');
    }

    function _getAPIBase() {
        return `http://${window.location.hostname}:8001/api`;
    }

    window.AgentCards = {
        renderAgents,
        renderError,
        showLoading,
        hideLoading,
        showEmptyState,
    };

    // Expose functions globally for inline onclick handlers
    window.addAgentToCollection = addAgentToCollection;
    window.editAgent = editAgent;
    window.deleteAgent = deleteAgent;

}(window));
