/**
 * pagination.js — renders pagination controls for the agent list.
 *
 * Exported API:
 *   initPagination()              — called once on page load
 *   renderPagination(page, total, limit) — build and inject controls
 *   resetPage()                   — set current page back to 1
 *   getCurrentPage()              — returns current page number
 */

(function (window) {
    'use strict';

    let _currentPage = 1;

    function getCurrentPage() {
        return _currentPage;
    }

    function resetPage() {
        _currentPage = 1;
    }

    /** Go to a specific page and reload agents. */
    function _goToPage(page) {
        _currentPage = page;
        if (window.AgentApp && window.AgentApp.loadAgents) {
            window.AgentApp.loadAgents();
        }
        // Scroll back to results
        const results = document.getElementById('agentsGrid');
        if (results) {
            results.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }
    }

    /**
     * Build pagination HTML and inject into #paginationControls.
     * @param {number} page    - current page (1-based)
     * @param {number} total   - total number of agents
     * @param {number} limit   - page size
     */
    function renderPagination(page, total, limit) {
        const container = document.getElementById('paginationControls');
        if (!container) return;

        const totalPages = Math.ceil(total / limit);

        // Hide if only one page or no results
        if (totalPages <= 1) {
            container.innerHTML = '';
            container.style.display = 'none';
            return;
        }
        container.style.display = 'flex';

        const parts = [];

        // Previous
        if (page > 1) {
            parts.push(`<button class="page-btn" data-page="${page - 1}" aria-label="Previous page">← Prev</button>`);
        } else {
            parts.push(`<button class="page-btn" disabled aria-disabled="true">← Prev</button>`);
        }

        // Page numbers (show up to 7, with ellipsis for large ranges)
        const pageNums = _buildPageNumbers(page, totalPages);
        for (const item of pageNums) {
            if (item === '…') {
                parts.push(`<span class="page-ellipsis">…</span>`);
            } else {
                const active = item === page ? ' active" aria-current="page' : '';
                parts.push(`<button class="page-btn${active}" data-page="${item}">${item}</button>`);
            }
        }

        // Next
        if (page < totalPages) {
            parts.push(`<button class="page-btn" data-page="${page + 1}" aria-label="Next page">Next →</button>`);
        } else {
            parts.push(`<button class="page-btn" disabled aria-disabled="true">Next →</button>`);
        }

        container.innerHTML = parts.join('');

        // Summary (e.g. "Showing 21–40 of 63")
        const start = (page - 1) * limit + 1;
        const end = Math.min(page * limit, total);
        const summary = container.parentElement && container.parentElement.querySelector('#paginationSummary');
        if (summary) {
            summary.textContent = `Showing ${start}–${end} of ${total}`;
        }

        // Attach click handlers
        container.querySelectorAll('.page-btn[data-page]').forEach(function (btn) {
            btn.addEventListener('click', function () {
                const p = parseInt(btn.getAttribute('data-page'), 10);
                if (!isNaN(p)) _goToPage(p);
            });
        });
    }

    /** Return array of page numbers / '…' for the page range display. */
    function _buildPageNumbers(current, total) {
        if (total <= 7) {
            return Array.from({ length: total }, function (_, i) { return i + 1; });
        }
        const pages = [];
        pages.push(1);
        if (current > 3) pages.push('…');
        const start = Math.max(2, current - 1);
        const end = Math.min(total - 1, current + 1);
        for (let i = start; i <= end; i++) pages.push(i);
        if (current < total - 2) pages.push('…');
        pages.push(total);
        return pages;
    }

    function initPagination() {
        // Nothing to wire at init time; renderPagination() sets up handlers each render.
    }

    window.AgentPagination = {
        initPagination,
        renderPagination,
        resetPage,
        getCurrentPage,
    };

}(window));
