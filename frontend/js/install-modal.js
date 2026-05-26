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
                if (!res.ok) {
                    console.error('Failed to load install modal component: ' + res.status + ' ' + res.statusText);
                    throw new Error('Failed to load install modal component: HTTP ' + res.status);
                }
                return res.text();
            })
            .then(function (html) {
                var container = document.getElementById('installModalContainer');
                if (!container) {
                    console.error('installModalContainer not found in DOM');
                    throw new Error('installModalContainer not found');
                }
                container.innerHTML = html;
                _bindEvents();
                _loaded = true;
                console.log('Install modal component loaded successfully');
            })
            .catch(function (err) {
                console.error('Error loading install modal:', err.message);
                throw err;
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
        var submitBtn = document.getElementById('installModalSubmit');
        if (submitBtn) submitBtn.disabled = true;

        _showProgress(true, 10, 'Downloading agent package...');

        if (window.Install && window.Install.triggerInstall) {
            window.Install.triggerInstall(agentId, 'global')
                .then(function (result) {
                    console.log('Install success:', result);
                    _showProgress(true, 100, 'Download complete!');
                    var instructions = '<span class="success-msg"><strong>✓ Installation script ready!</strong></span>' +
                        '<p>Your one-click installation file has been downloaded.</p>' +
                        '<p><strong>Installation (one click!):</strong></p>' +
                        '<ul style="text-align: left; margin: 10px 0;">' +
                        '<li><strong>Find</strong> the <code style="background:#f0f0f0;padding:2px 6px;border-radius:3px;color:#000">Install-*.vbs</code> file in your Downloads folder</li>' +
                        '<li><strong>Double-click</strong> it to run (that\'s it!)</li>' +
                        '<li><strong>Click OK</strong> on the success message</li>' +
                        '<li><strong>Restart VS Code</strong> to load the new agent</li>' +
                        '</ul>' +
                        '<p style="font-size:0.9em;color:#666;margin-top:10px">No PowerShell prompts, no execution policies to configure. The script automatically creates the .copilot/agents folder and installs your agent.</p>';
                    setTimeout(function () {
                        _showProgress(false);
                        _showResult(instructions);
                        if (submitBtn) {
                            submitBtn.textContent = 'Close';
                            submitBtn.disabled = false;
                            submitBtn.onclick = _close;
                        }
                    }, 500);
                })
                .catch(function (err) {
                    console.error('Install failed:', err);
                    _showProgress(false);
                    _showResult('<span class="error-msg"><strong>Download failed:</strong> ' + _esc(err.message) + '</span>');
                    if (submitBtn) submitBtn.disabled = false;
                });
        } else {
            console.error('Install module not available. window.Install:', window.Install);
            _showProgress(false);
            _showResult('<span class="error-msg">Install module not loaded.</span>');
            if (submitBtn) submitBtn.disabled = false;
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
