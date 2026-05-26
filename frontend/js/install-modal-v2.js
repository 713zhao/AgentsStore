/**
 * install-modal-v2.js - Enhanced installation modal with two methods:
 * 1. Copy-Paste Command (automatic)
 * 2. Download Script (traditional)
 */
(function (window) {
    'use strict';

    // Detect API base URL using same hostname as frontend but with backend port 8001
    var API_BASE = `http://${window.location.hostname}:8001/api`;
    const MODAL_COMPONENT = '/components/install-modal-enhanced.html';

    let _loaded = false;
    let _currentAgentId = null;
    let _currentAgentName = null;

    function _esc(str) {
        if (str == null) return '';
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');
    }

    function _loadComponent() {
        if (_loaded) return Promise.resolve();
        return fetch(MODAL_COMPONENT)
            .then(function (res) {
                if (!res.ok) {
                    console.error('Failed to load install modal component: ' + res.status);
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
                console.log('Enhanced install modal loaded');
            })
            .catch(function (err) {
                console.error('Error loading install modal:', err.message);
                throw err;
            });
    }

    function _bindEvents() {
        var modal = document.getElementById('installModal');
        if (!modal) return;

        // Tab switching
        var tabs = modal.querySelectorAll('.install-tab');
        tabs.forEach(function (tab) {
            tab.addEventListener('click', function () {
                _switchMethod(this.getAttribute('data-method'));
            });
        });

        // Copy command button
        var copyBtn = document.getElementById('copyCommandBtn');
        if (copyBtn) {
            copyBtn.addEventListener('click', function () {
                _copyCommand();
            });
        }

        // Command method button (tracks successful copy)
        var cmdBtn = document.getElementById('installCommandBtn');
        if (cmdBtn) {
            cmdBtn.addEventListener('click', function () {
                _copyCommand();
            });
        }

        // Download method button
        var dlBtn = document.getElementById('installModalSubmit');
        if (dlBtn) {
            dlBtn.addEventListener('click', function () {
                if (window.Install && window.Install.triggerInstall) {
                    window.Install.triggerInstall(_currentAgentId, 'global')
                        .then(function () {
                            _showSuccess('download');
                        })
                        .catch(function (err) {
                            alert('Download failed: ' + err.message);
                        });
                }
            });
        }

        // Close button
        var closeBtn = document.getElementById('installModalClose');
        if (closeBtn) closeBtn.addEventListener('click', _close);

        var cancelBtn = document.getElementById('installModalCancel');
        if (cancelBtn) cancelBtn.addEventListener('click', _close);

        // Close on overlay click
        var overlay = document.getElementById('installModalOverlay');
        if (overlay) overlay.addEventListener('click', _close);

        // Close on Escape
        document.addEventListener('keydown', function (e) {
            if (e.key === 'Escape') _close();
        });
    }

    function _switchMethod(method) {
        var modal = document.getElementById('installModal');
        if (!modal) return;

        // Hide all methods
        var methods = modal.querySelectorAll('.install-method');
        methods.forEach(function (m) {
            m.style.display = 'none';
        });

        // Show selected method
        var selected = modal.querySelector('.install-method.' + method);
        if (selected) selected.style.display = 'block';

        // Update tab styling
        var tabs = modal.querySelectorAll('.install-tab');
        tabs.forEach(function (tab) {
            if (tab.getAttribute('data-method') === method) {
                tab.style.borderBottomColor = '#007acc';
                tab.style.color = '#007acc';
            } else {
                tab.style.borderBottomColor = 'transparent';
                tab.style.color = '#666';
            }
        });

        // Show/hide buttons
        var cmdBtn = document.getElementById('installCommandBtn');
        var dlBtn = document.getElementById('installModalSubmit');
        if (method === 'command') {
            if (cmdBtn) cmdBtn.style.display = 'flex';
            if (dlBtn) dlBtn.style.display = 'none';
        } else {
            if (cmdBtn) cmdBtn.style.display = 'none';
            if (dlBtn) dlBtn.style.display = 'block';
        }
    }

    function _copyCommand() {
        var cmdEl = document.getElementById('installCommand');
        if (!cmdEl) return;

        var command = cmdEl.textContent;
        // Replace placeholder with actual hostname:port
        command = command.replace(
            '{agentId}',
            _currentAgentId
        );

        navigator.clipboard.writeText(command).then(function () {
            var copyBtn = document.getElementById('copyCommandBtn');
            if (copyBtn) {
                var originalText = copyBtn.textContent;
                copyBtn.textContent = '✓ Copied!';
                copyBtn.disabled = true;
                setTimeout(function () {
                    copyBtn.textContent = originalText;
                    copyBtn.disabled = false;
                }, 2000);
            }

            var cmdBtn = document.getElementById('installCommandBtn');
            if (cmdBtn) {
                cmdBtn.textContent = '✓ Copied! Paste in PowerShell';
                var originalText = cmdBtn.textContent;
                setTimeout(function () {
                    cmdBtn.innerHTML = '📋 Copy Command';
                }, 3000);
            }
        }).catch(function (err) {
            alert('Failed to copy: ' + err.message);
        });
    }

    function _showSuccess(method) {
        if (method === 'command') {
            var successDiv = document.getElementById('commandSuccess');
            if (successDiv) successDiv.style.display = 'block';
        }
    }

    function _open(agentId, agentName) {
        _currentAgentId = agentId;
        _currentAgentName = agentName;

        var modal = document.getElementById('installModal');
        if (!modal) return;

        var nameEl = document.getElementById('installAgentName');
        if (nameEl) nameEl.textContent = _esc(agentName || 'this agent');

        // Default to copy-paste method
        _switchMethod('command');

        modal.style.display = 'flex';
        document.body.style.overflow = 'hidden';

        // Fetch and display the command
        _updateCommand();
    }

    function _updateCommand() {
        var cmdEl = document.getElementById('installCommand');
        if (!cmdEl) return;

        // Fetch the command from backend
        fetch(API_BASE + '/agents/' + _currentAgentId + '/install-command')
            .then(function (res) {
                if (!res.ok) throw new Error('Failed to fetch command');
                return res.text();
            })
            .then(function (command) {
                // Display command with actual backend URL
                var displayCommand = command
                    .replace('${window.location.hostname}:8001', window.location.hostname + ':8001')
                    .replace('$', 'irm');
                cmdEl.textContent = displayCommand;
                console.log('Command updated for agent:', _currentAgentId);
            })
            .catch(function (err) {
                console.error('Failed to fetch install command:', err);
                cmdEl.textContent = 'Error loading command. Please try again.';
            });
    }

    function _close() {
        var modal = document.getElementById('installModal');
        if (modal) modal.style.display = 'none';
        document.body.style.overflow = '';

        if (window.InstallStatus && window.InstallStatus.stopPolling) {
            window.InstallStatus.stopPolling();
        }
    }

    // Public API
    window.InstallModal = {
        open: function (agentId, agentName) {
            _loadComponent().then(function () {
                _open(agentId, agentName);
            });
        }
    };

    console.log('install-modal-v2 loaded');
})(window);
