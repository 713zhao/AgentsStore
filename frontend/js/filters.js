/**
 * filters.js — category + sort filter controls for the agent discovery home page.
 *
 * Exported API (consumed by app.js):
 *   initFilters()     — wire up filter <select> elements
 *   getCategory()     — returns currently selected category string ('' = all)
 *   getSortOrder()    — returns currently selected sort string (e.g. 'newest')
 */

(function (window) {
    'use strict';

    function getCategory() {
        const el = document.getElementById('categoryFilter');
        return el ? el.value : '';
    }

    function getSortOrder() {
        const el = document.getElementById('sortFilter');
        return el ? el.value : 'newest';
    }

    /** Reset both selects to their defaults. */
    function resetFilters() {
        const cat = document.getElementById('categoryFilter');
        const sort = document.getElementById('sortFilter');
        if (cat) cat.value = '';
        if (sort) sort.value = 'newest';
    }

    /** Trigger a fresh page-1 load (calls into AgentApp). */
    function _triggerFilter() {
        if (window.AgentPagination) {
            window.AgentPagination.resetPage();
        }
        if (window.AgentApp && window.AgentApp.loadAgents) {
            window.AgentApp.loadAgents();
        }
    }

    function initFilters() {
        const categoryEl = document.getElementById('categoryFilter');
        const sortEl = document.getElementById('sortFilter');

        if (categoryEl) {
            categoryEl.addEventListener('change', _triggerFilter);
        }
        if (sortEl) {
            sortEl.addEventListener('change', _triggerFilter);
        }
    }

    window.AgentFilters = {
        initFilters,
        getCategory,
        getSortOrder,
        resetFilters,
    };

}(window));
