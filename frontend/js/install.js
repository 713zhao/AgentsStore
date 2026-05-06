/**
 * install.js (T062)
 * Downloads agent ZIP file and triggers browser download.
 *
 * Exposes: window.Install.triggerInstall(agentId, scope) → Promise<result>
 *          (scope param preserved for compatibility but not used for direct ZIP download)
 *
 * Requires the user to be signed in (auth_token in localStorage).
 */
(function (window) {
    'use strict';

    var API_BASE = '/api';

    /**
     * Trigger an installation by downloading the agent ZIP.
     *
     * @param {string} agentId  UUID of the agent to install.
     * @param {string} scope    'global' | 'project' (scope param preserved for modal compatibility)
     * @returns {Promise<{agent_id: string, download_filename: string, message: string}>}
     */
    function triggerInstall(agentId, scope) {
        var token = localStorage.getItem('auth_token');
        if (!token) {
            return Promise.reject(new Error('You must be signed in to install agents.'));
        }

        var url = API_BASE + '/agents/' + encodeURIComponent(agentId) + '/download';

        return fetch(url, {
            method: 'GET',
            headers: {
                'Authorization': 'Bearer ' + token,
            },
        }).then(function (res) {
            if (res.status === 401) {
                return Promise.reject(new Error('Session expired. Please sign in again.'));
            }
            if (res.status === 404) {
                return Promise.reject(new Error('Agent not found.'));
            }
            if (!res.ok) {
                return res.text().catch(function () { return 'Unknown error'; }).then(function (body) {
                    throw new Error(body || ('Request failed: ' + res.status));
                });
            }
            // Get filename from Content-Disposition header
            var contentDisposition = res.headers.get('content-disposition');
            var filename = 'agent.zip';
            if (contentDisposition) {
                var matches = /filename="?([^"]+)"?/.exec(contentDisposition);
                if (matches && matches[1]) {
                    filename = matches[1];
                }
            }
            return res.blob().then(function (blob) {
                return { blob: blob, filename: filename };
            });
        }).then(function (result) {
            // Trigger browser download
            var url = window.URL.createObjectURL(result.blob);
            var a = document.createElement('a');
            a.href = url;
            a.download = result.filename;
            document.body.appendChild(a);
            a.click();
            window.URL.revokeObjectURL(url);
            document.body.removeChild(a);

            // Return result for modal feedback
            return {
                agent_id: agentId,
                download_filename: result.filename,
                message: 'Download started. Extract to your .copilot folder.'
            };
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
