/**
 * Upload handler (T076).
 * Manages the upload panel: loading the form component, form validation, and API calls.
 */
(function () {
    'use strict';

    const API_BASE = ['localhost', '127.0.0.1'].includes(window.location.hostname)
        ? 'http://localhost:8001/api/agents'
        : '/api/agents';

    // -------------------------------------------------------------------------
    // Initialise upload panel when the page is ready
    // -------------------------------------------------------------------------
    document.addEventListener('DOMContentLoaded', () => {
        _loadUploadForm();
        _attachToggleButton();
    });

    function _loadUploadForm() {
        const panel = document.getElementById('uploadPanel');
        if (!panel) return;

        fetch('../components/upload-form.html')
            .then(r => r.text())
            .then(html => {
                panel.innerHTML = html;
                _attachFormListeners();
            })
            .catch(() => {
                panel.innerHTML = '<p style="color:#c0392b">Failed to load upload form.</p>';
            });
    }

    function _attachToggleButton() {
        const btn = document.getElementById('uploadToggleBtn');
        if (!btn) return;

        btn.addEventListener('click', () => {
            const panel = document.getElementById('uploadPanel');
            if (!panel) return;
            const isHidden = panel.style.display === 'none' || !panel.style.display;
            panel.style.display = isHidden ? 'block' : 'none';
            btn.textContent = isHidden ? '✕ Close' : '+ Upload Agent';
        });
    }

    function _attachFormListeners() {
        const form = document.getElementById('uploadForm');
        const cancelBtn = document.getElementById('uploadCancelBtn');
        if (!form) return;

        if (cancelBtn) {
            cancelBtn.addEventListener('click', _hideUploadPanel);
        }

        form.addEventListener('submit', async (e) => {
            e.preventDefault();
            if (!_validateUploadForm(form)) return;
            await _submitUpload(form);
        });
    }

    function _validateUploadForm(form) {
        const nameInput = form.querySelector('#agentName');
        const fileInput = form.querySelector('#agentFile');
        let valid = true;

        _clearError('agentNameError');
        _clearError('agentFileError');

        if (!nameInput || !nameInput.value.trim()) {
            _showError('agentNameError', 'Agent name is required.');
            valid = false;
        }

        if (!fileInput || !fileInput.files || fileInput.files.length === 0) {
            _showError('agentFileError', 'Please select an agent file (.md, .txt, or .zip).');
            valid = false;
        } else {
            const file = fileInput.files[0];
            const MAX_SIZE = 5 * 1024 * 1024;
            if (file.size > MAX_SIZE) {
                _showError('agentFileError', `File is too large (${(file.size / 1024 / 1024).toFixed(1)} MB). Maximum 5 MB.`);
                valid = false;
            }
            const ext = file.name.split('.').pop().toLowerCase();
            if (!['md', 'txt', 'zip'].includes(ext)) {
                _showError('agentFileError', 'Only .md, .txt, or .zip files are allowed.');
                valid = false;
            }
        }

        return valid;
    }

    async function _submitUpload(form) {
        const submitBtn = document.getElementById('uploadSubmitBtn');
        const progressEl = document.getElementById('uploadProgress');
        const progressBar = document.getElementById('uploadProgressBar');

        _setButtonState(submitBtn, true, 'Uploading…');
        if (progressEl) {
            progressEl.style.display = 'block';
            _animateProgress(progressBar);
        }

        try {
            const token = window.AuthService && AuthService.getToken ? AuthService.getToken() : null;
            if (!token) {
                _notify('You must be signed in to upload agents.', 'error');
                return;
            }

            const formData = new FormData(form);

            const response = await fetch(API_BASE, {
                method: 'POST',
                headers: { 'Authorization': `Bearer ${token}` },
                body: formData,
            });

            if (response.status === 401) {
                _notify('Session expired. Please sign in again.', 'error');
                return;
            }

            if (!response.ok) {
                const err = await response.json().catch(() => ({}));
                const msg = err.detail || err.error || 'Upload failed.';
                _notify(msg, 'error');
                return;
            }

            const data = await response.json();
            _notify(`Agent created (version ${data.version || '1.0.0'}).`, 'success');
            form.reset();
            _hideUploadPanel();

            // Refresh the agent list
            if (window.AgentListManager && AgentListManager.refresh) {
                AgentListManager.refresh();
            }
        } catch (err) {
            _notify('Network error. Please try again.', 'error');
        } finally {
            _setButtonState(submitBtn, false, 'Upload & Analyse');
            if (progressEl) progressEl.style.display = 'none';
            if (progressBar) progressBar.style.width = '0%';
        }
    }

    // -------------------------------------------------------------------------
    // Utilities
    // -------------------------------------------------------------------------
    function _hideUploadPanel() {
        const panel = document.getElementById('uploadPanel');
        const btn = document.getElementById('uploadToggleBtn');
        if (panel) panel.style.display = 'none';
        if (btn) btn.textContent = '+ Upload Agent';
    }

    function _showError(id, message) {
        const el = document.getElementById(id);
        if (!el) return;
        el.textContent = message;
        el.style.display = 'block';
    }

    function _clearError(id) {
        const el = document.getElementById(id);
        if (!el) return;
        el.textContent = '';
        el.style.display = 'none';
    }

    function _setButtonState(btn, disabled, text) {
        if (!btn) return;
        btn.disabled = disabled;
        btn.textContent = text;
    }

    function _animateProgress(bar) {
        if (!bar) return;
        let pct = 0;
        const iv = setInterval(() => {
            pct = Math.min(pct + Math.random() * 12, 85);
            bar.style.width = pct + '%';
            if (pct >= 85) clearInterval(iv);
        }, 300);
    }

    function _notify(message, type) {
        const container = document.getElementById('notify');
        if (!container) return;
        const el = document.createElement('div');
        el.className = `notification notification-${type}`;
        el.textContent = message;
        container.appendChild(el);
        setTimeout(() => el.remove(), 5000);
    }

}());
