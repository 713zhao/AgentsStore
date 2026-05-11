/**
 * install-status.js (T063)
 * Polls GET /api/agents/{agentId}/install/{installationId} every 2 s
 * until the status transitions out of "pending".
 *
 * Exposes:
 *   window.InstallStatus.startPolling(agentId, installationId, onUpdate)
 *   window.InstallStatus.stopPolling()
 */
(function (window) {
    'use strict';

    var API_BASE = ['localhost', '127.0.0.1'].includes(window.location.hostname)
        ? 'http://localhost:8001/api'
        : '/api';
    var POLL_INTERVAL_MS = 2000;
    var MAX_POLLS = 60;  // stop after 2 minutes to avoid runaway polling

    var _timerId = null;
    var _pollCount = 0;

    /**
     * Start polling installation status.
     *
     * @param {string}   agentId        UUID of the agent.
     * @param {string}   installationId UUID of the installation record.
     * @param {function} onUpdate       Called with the status object on each poll.
     */
    function startPolling(agentId, installationId, onUpdate) {
        stopPolling();  // clear any existing poller
        _pollCount = 0;
        _poll(agentId, installationId, onUpdate);
    }

    /** Stop any active polling. */
    function stopPolling() {
        if (_timerId !== null) {
            clearTimeout(_timerId);
            _timerId = null;
        }
    }

    function _poll(agentId, installationId, onUpdate) {
        _pollCount++;
        if (_pollCount > MAX_POLLS) {
            stopPolling();
            onUpdate({ status: 'failed', progress: 0, error_message: 'Polling timed out.' });
            return;
        }

        var token = localStorage.getItem('auth_token');
        var url = (
            API_BASE +
            '/agents/' + encodeURIComponent(agentId) +
            '/install/' + encodeURIComponent(installationId)
        );

        fetch(url, {
            method: 'GET',
            headers: token ? { 'Authorization': 'Bearer ' + token } : {},
        })
            .then(function (res) {
                if (!res.ok) {
                    return res.json().catch(function () { return {}; }).then(function (body) {
                        throw new Error(body.detail || ('Status check failed: ' + res.status));
                    });
                }
                return res.json();
            })
            .then(function (data) {
                onUpdate(data);

                // Keep polling only while status is pending
                if (data.status === 'pending') {
                    _timerId = setTimeout(function () {
                        _poll(agentId, installationId, onUpdate);
                    }, POLL_INTERVAL_MS);
                } else {
                    stopPolling();
                }
            })
            .catch(function (err) {
                stopPolling();
                onUpdate({ status: 'failed', progress: 0, error_message: err.message });
            });
    }

    // Public API
    window.InstallStatus = {
        startPolling: startPolling,
        stopPolling: stopPolling,
    };

}(window));
