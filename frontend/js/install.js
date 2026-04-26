/**
 * install.js (T062)
 * Sends POST /api/agents/{id}/install and returns the result.
 *
 * Exposes: window.Install.triggerInstall(agentId, scope) → Promise<result>
 *
 * Requires the user to be signed in (auth_token in localStorage).
 */
(function (window) {
    'use strict';

    var API_BASE = '/api';

    /**
     * Trigger an installation.
     *
     * @param {string} agentId  UUID of the agent to install.
     * @param {string} scope    'global' | 'project'
     * @returns {Promise<{installation_id: string, scope: string, status: string, script_url: string}>}
     */
    function triggerInstall(agentId, scope) {
        var token = localStorage.getItem('auth_token');
        if (!token) {
            return Promise.reject(new Error('You must be signed in to install agents.'));
        }

        var url = API_BASE + '/agents/' + encodeURIComponent(agentId) + '/install';

        return fetch(url, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': 'Bearer ' + token,
            },
            body: JSON.stringify({ scope: scope }),
        }).then(function (res) {
            if (res.status === 401) {
                return Promise.reject(new Error('Session expired. Please sign in again.'));
            }
            if (res.status === 404) {
                return Promise.reject(new Error('Agent not found.'));
            }
            if (!res.ok) {
                return res.json().catch(function () { return {}; }).then(function (body) {
                    throw new Error(body.detail || ('Request failed: ' + res.status));
                });
            }
            return res.json();
        });
    }

    /**
     * Report completion of a locally-executed install script back to the server.
     * Call this after the user has run the downloaded script.
     *
     * @param {string} agentId
     * @param {string} installationId
     * @param {string} resultStatus  'success' | 'failed'
     * @param {string} [errorMessage]
     * @returns {Promise<object>}
     */
    function reportCompletion(agentId, installationId, resultStatus, errorMessage) {
        var token = localStorage.getItem('auth_token');
        if (!token) {
            return Promise.reject(new Error('Not authenticated'));
        }
        var url = (
            API_BASE +
            '/agents/' + encodeURIComponent(agentId) +
            '/install/' + encodeURIComponent(installationId)
        );
        var body = { status: resultStatus };
        if (errorMessage) body.error_message = errorMessage;

        return fetch(url, {
            method: 'PATCH',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': 'Bearer ' + token,
            },
            body: JSON.stringify(body),
        }).then(function (res) {
            if (!res.ok) {
                return res.json().catch(function () { return {}; }).then(function (b) {
                    throw new Error(b.detail || ('Completion report failed: ' + res.status));
                });
            }
            return res.json();
        });
    }

    // Public API
    window.Install = {
        triggerInstall: triggerInstall,
        reportCompletion: reportCompletion,
    };

}(window));
