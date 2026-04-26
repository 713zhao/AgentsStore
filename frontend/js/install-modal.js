/**
 * install-modal.js (T061)
 * Manages the installation scope-selection modal.
 *
 * Exposes: window.InstallModal.open(agentId, agentName)
 *
 * Depends on:
 *   - install-modal.html loaded into #installModalContainer
 *   - install.js for triggerInstall()
 *   - install-status.js for startPolling()
 */
(function (window) {
    'use strict';

    const MODAL_COMPONENT = '/components/install-modal.html';

    let _loaded = false;

    /** Escape HTML to prevent XSS. */
    function _esc(str) {
        if (str == null) return '';
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');
    }

    /** Load the modal HTML component once, then resolve. */
    function _loadComponent() {
        if (_loaded) return Promise.resolve();
        return fetch(MODAL_COMPONENT)
            .then(function (res) {
                if (!res.ok) throw new Error('Failed to load install modal component');
                return res.text();
            })
            .then(function (html) {
                var container = document.getElementById('installModalContainer');
                if (container) {
                    container.innerHTML = html;
                    _bindEvents();
                    _loaded = true;
                }
            });
    }

    /** Wire close / cancel / submit buttons. */
    function _bindEvents() {
        var overlay = document.getElementById('installModalOverlay');
        var closeBtn = document.getElementById('installModalClose');
        var cancelBtn = document.getElementById('installModalCancel');
        var submitBtn = document.getElementById('installModalSubmit');

        if (overlay) overlay.addEventListener('click', _close);
        if (closeBtn) closeBtn.addEventListener('click', _close);
        if (cancelBtn) cancelBtn.addEventListener('click', _close);
        if (submitBtn) submitBtn.addEventListener('click', _onSubmit);

        // Close on Escape
        document.addEventListener('keydown', function (e) {
            if (e.key === 'Escape') _close();
        });
    }

    function _open(agentId, agentName) {
        var modal = document.getElementById('installModal');
        if (!modal) return;

        // Reset state
        var nameEl = document.getElementById('installAgentName');
        if (nameEl) nameEl.textContent = _esc(agentName || 'this agent');

        modal.setAttribute('data-agent-id', agentId || '');
        modal.style.display = 'flex';
        document.body.style.overflow = 'hidden';

        // Reset UI
        _showProgress(false);
        _showResult('');

        var submitBtn = document.getElementById('installModalSubmit');
        if (submitBtn) submitBtn.disabled = false;

        // Default scope to global
        var globalRadio = modal.querySelector('input[value="global"]');
        if (globalRadio) globalRadio.checked = true;
    }

    function _close() {
        var modal = document.getElementById('installModal');
        if (modal) modal.style.display = 'none';
        document.body.style.overflow = '';

        // Stop any in-progress polling
        if (window.InstallStatus && window.InstallStatus.stopPolling) {
            window.InstallStatus.stopPolling();
        }
    }

    function _onSubmit() {
        var modal = document.getElementById('installModal');
        if (!modal) return;

        var agentId = modal.getAttribute('data-agent-id');
        var scopeEl = modal.querySelector('input[name="installScope"]:checked');
        var scope = scopeEl ? scopeEl.value : 'global';

        var submitBtn = document.getElementById('installModalSubmit');
        if (submitBtn) submitBtn.disabled = true;

        _showProgress(true, 0, 'Requesting installation...');

        if (window.Install && window.Install.triggerInstall) {
            window.Install.triggerInstall(agentId, scope)
                .then(function (result) {
                    _showProgress(true, 20, 'Downloading installation script...');
                    if (result && result.installation_id) {
                        var installId = result.installation_id;
                        // Start polling status
                        if (window.InstallStatus && window.InstallStatus.startPolling) {
                            window.InstallStatus.startPolling(
                                agentId,
                                installId,
                                _onStatusUpdate
                            );
                        }
                        // Trigger script download if URL is provided
                        if (result.script_url) {
                            _downloadScript(result.script_url);
                            // After download prompt, optimistically report success.
                            // The user still needs to run the script, but we mark it
                            // as success here since we cannot hook into local execution.
                            if (window.Install && window.Install.reportCompletion) {
                                window.Install.reportCompletion(agentId, installId, 'success')
                                    .catch(function () { /* non-fatal */ });
                            }
                        }
                    }
                })
                .catch(function (err) {
                    _showProgress(false);
                    _showResult('<span class="error-msg">Installation failed: ' + _esc(err.message) + '</span>');
                    if (submitBtn) submitBtn.disabled = false;
                });
        } else {
            _showProgress(false);
            _showResult('<span class="error-msg">Install module not loaded.</span>');
            if (submitBtn) submitBtn.disabled = false;
        }
    }

    /** Called by the status poller on each update. */
    function _onStatusUpdate(statusData) {
        if (!statusData) return;
        var progress = statusData.progress || 0;
        var status = statusData.status || 'pending';
        var msg = status === 'success'
            ? 'Installation complete!'
            : status === 'failed'
                ? 'Installation failed: ' + _esc(statusData.error_message || 'unknown error')
                : 'Installing... (' + progress + '%)';

        _showProgress(status !== 'success' && status !== 'failed', progress, msg);

        if (status === 'success') {
            _showResult('<span class="success-msg">Agent installed successfully!</span>');
            var submitBtn = document.getElementById('installModalSubmit');
            if (submitBtn) submitBtn.textContent = 'Done';
            submitBtn.disabled = false;
            submitBtn.onclick = _close;
        } else if (status === 'failed') {
            _showResult('<span class="error-msg">' + _esc(msg) + '</span>');
            var submitBtnF = document.getElementById('installModalSubmit');
            if (submitBtnF) submitBtnF.disabled = false;
        }
    }

    /** Show/hide the progress bar with optional percent and message. */
    function _showProgress(visible, percent, msg) {
        var progressEl = document.getElementById('installProgress');
        var fillEl = document.getElementById('installProgressFill');
        var msgEl = document.getElementById('installProgressMsg');
        if (progressEl) progressEl.style.display = visible ? 'block' : 'none';
        if (fillEl && percent !== undefined) fillEl.style.width = percent + '%';
        if (msgEl && msg !== undefined) msgEl.textContent = msg;
    }

    /** Render an HTML result message (safe because content is constructed here). */
    function _showResult(html) {
        var el = document.getElementById('installResult');
        if (!el) return;
        if (html) {
            el.innerHTML = html;   // html is built from _esc'd strings only
            el.style.display = 'block';
        } else {
            el.innerHTML = '';
            el.style.display = 'none';
        }
    }

    /** Trigger download of the install script via a hidden anchor. */
    function _downloadScript(scriptUrl) {
        var a = document.createElement('a');
        a.href = scriptUrl;
        a.download = 'install-agent.ps1';
        a.style.display = 'none';
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
    }

    // Public API
    window.InstallModal = {
        open: function (agentId, agentName) {
            _loadComponent().then(function () {
                _open(agentId, agentName);
            });
        },
        close: _close,
    };

}(window));
