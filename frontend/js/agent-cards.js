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

        return `
<article class="agent-card" data-agent-id="${id}">
    <div class="agent-card-body">
        <div class="agent-card-top">
            ${category ? `<span class="category badge">${category}</span>` : ''}
            <h3 class="agent-card-name">${name}</h3>
            ${contributorDisplay ? `<p class="agent-card-author">by ${contributorDisplay}</p>` : ''}
        </div>
        <p class="agent-card-desc">${shortDesc}</p>
    </div>
    <div class="agent-card-footer">
        <div class="card-stats">
            <button class="like-btn" data-id="${id}" data-liked="false" onclick="toggleLikeOnCard('${id}', this)" aria-label="${likes} likes">♡ ${likes}</button>
            <button class="comment-count-btn" onclick="openCommentsModal('${id}', '${name}')" aria-label="${comments} comments">💬 ${comments}</button>
        </div>
        <div class="card-actions">
            <button class="btn btn-sm btn-secondary" onclick="installAgent('${id}', '${name}')">Install</button>
            <button class="btn btn-sm btn-primary" onclick="showAgentDetail('${id}')">Details</button>
        </div>
    </div>
</article>`.trim();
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

    window.AgentCards = {
        renderAgents,
        renderError,
        showLoading,
        hideLoading,
        showEmptyState,
    };

}(window));
