/**
 * search.js — debounce-based search for the agent discovery home page.
 *
 * Exported API (consumed by app.js):
 *   initSearch()   — wire up the search input
 *   getSearchTerm() — returns current trimmed search value
 */

(function (window) {
    'use strict';

    const DEBOUNCE_MS = 300;

    let _debounceTimer = null;

    /** Trigger a full page-1 search with the current UI state. */
    function _triggerSearch() {
        if (window.AgentFilters && window.AgentPagination) {
            window.AgentPagination.resetPage();
        }
        if (window.AgentApp && window.AgentApp.loadAgents) {
            window.AgentApp.loadAgents();
        }
    }

    /** Return current (trimmed) search string from the input. */
    function getSearchTerm() {
        const el = document.getElementById('searchInput');
        return el ? el.value.trim() : '';
    }

    /** Wire the search input with debounce. */
    function initSearch() {
        const input = document.getElementById('searchInput');
        const clearBtn = document.getElementById('clearSearch');

        if (!input) return;

        input.addEventListener('input', function () {
            clearTimeout(_debounceTimer);
            // Show / hide the clear button
            if (clearBtn) {
                clearBtn.style.display = input.value ? 'inline-flex' : 'none';
            }
            _debounceTimer = setTimeout(_triggerSearch, DEBOUNCE_MS);
        });

        // Allow pressing Enter to search immediately
        input.addEventListener('keydown', function (e) {
            if (e.key === 'Enter') {
                clearTimeout(_debounceTimer);
                _triggerSearch();
            }
        });

        if (clearBtn) {
            clearBtn.addEventListener('click', function () {
                input.value = '';
                clearBtn.style.display = 'none';
                input.focus();
                clearTimeout(_debounceTimer);
                _triggerSearch();
            });
        }
    }

    // Expose
    window.AgentSearch = {
        initSearch,
        getSearchTerm,
    };

}(window));
