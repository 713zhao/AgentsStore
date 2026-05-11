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

    // Detect API base URL: on localhost, point to backend port 8001; otherwise use relative /api
    var API_BASE = window.location.hostname === "localhost"
        ? "http://localhost:8001/api"
        : "/api";

    /**
     * Trigger an installation by downloading the agent ZIP.
     *
     * @param {string} agentId  UUID of the agent to install.
     * @param {string} scope    'global' | 'project' (scope param preserved for modal compatibility)
     * @returns {Promise<{agent_id: string, download_filename: string, message: string}>}
     */
    function triggerInstall(agentId, scope) {
        console.log('triggerInstall called with agentId:', agentId, 'scope:', scope);
        var token = localStorage.getItem('auth_token');
        console.log('Auth token available:', !!token);

        var url = API_BASE + '/agents/' + encodeURIComponent(agentId) + '/download';
        console.log('Download URL:', url);

        var headers = {
            'Accept': 'application/zip',
        };
        // Include auth token if available (but don't require it)
        if (token) {
            headers['Authorization'] = 'Bearer ' + token;
        }

        return fetch(url, {
            method: 'GET',
            headers: headers,
        }).then(function (res) {
            console.log('Response status:', res.status);
            if (res.status === 401) {
                return Promise.reject(new Error('Session expired. Please sign in again.'));
            }
            if (res.status === 404) {
                return Promise.reject(new Error('Agent not found.'));
            }
            if (!res.ok) {
                return res.text().catch(function () { return 'Unknown error'; }).then(function (body) {
                    console.error('Fetch error response:', body);
                    throw new Error(body || ('Request failed: ' + res.status));
                });
            }
            // Get filename from Content-Disposition header
            var contentDisposition = res.headers.get('content-disposition');
            console.log('Content-Disposition header:', contentDisposition);
            var filename = 'agent.zip';
            if (contentDisposition) {
                var matches = /filename="?([^"]+)"?/.exec(contentDisposition);
                if (matches && matches[1]) {
                    filename = matches[1];
                    console.log('Extracted filename:', filename);
                }
            }
            return res.blob().then(function (blob) {
                console.log('Blob created, size:', blob.size);
                return { blob: blob, filename: filename };
            });
        }).then(function (result) {
            console.log('Blob received, size:', result.blob.size, 'filename:', result.filename);
            // Trigger browser download
            var url = window.URL.createObjectURL(result.blob);
            console.log('Object URL created:', url);
            var a = document.createElement('a');
            a.href = url;
            a.download = result.filename;
            document.body.appendChild(a);
            console.log('Triggering download click...');
            a.click();
            window.URL.revokeObjectURL(url);
            document.body.removeChild(a);
            console.log('Download triggered');

            // Return result for modal feedback
            return {
                agent_id: agentId,
                download_filename: result.filename,
                message: 'Download started. Extract to your .copilot folder.'
            };
        }).catch(function (err) {
            console.error('Install error:', err);
            throw err;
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
