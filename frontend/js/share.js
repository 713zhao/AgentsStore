/**
 * Share handler (T092).
 * Loads share-dialog.html, wires up #shareBtn.
 */
(function (global) {
    'use strict';

    const API_BASE = ['localhost', '127.0.0.1'].includes(window.location.hostname)
        ? 'http://localhost:8001/api/agents'
        : '/api/agents';

    async function init(agentId) {
        await _loadDialog();
        const shareBtn = document.getElementById('shareBtn');
        if (shareBtn) {
            shareBtn.addEventListener('click', () => _openDialog(agentId));
        }
    }

    async function _loadDialog() {
        const existing = document.getElementById('shareDialog');
        if (existing) return;  // already loaded

        try {
            const html = await fetch('../components/share-dialog.html').then(r => r.text());
            const container = document.createElement('div');
            container.innerHTML = html;
            document.body.appendChild(container);
            _attachListeners();
        } catch (e) {
            console.warn('Share dialog unavailable', e);
        }
    }

    function _attachListeners() {
        const closeBtn = document.getElementById('shareDialogClose');
        const cancelBtn = document.getElementById('shareCancelBtn');
        const form = document.getElementById('shareForm');
        const dialog = document.getElementById('shareDialog');

        if (closeBtn) closeBtn.addEventListener('click', _closeDialog);
        if (cancelBtn) cancelBtn.addEventListener('click', _closeDialog);
        if (form) form.addEventListener('submit', _handleSubmit);
        if (dialog) {
            dialog.addEventListener('click', (e) => {
                if (e.target === dialog) _closeDialog();
            });
        }
    }

    function _openDialog(agentId) {
        const token = localStorage.getItem('auth_token');
        if (!token) {
            alert('Sign in to share agents.');
            return;
        }
        const idInput = document.getElementById('shareAgentId');
        if (idInput) idInput.value = agentId;

        const form = document.getElementById('shareForm');
        if (form) form.reset();

        _hideMsg('shareFormError');
        _hideMsg('shareFormSuccess');

        const dialog = document.getElementById('shareDialog');
        if (dialog) {
            dialog.style.display = 'flex';
            document.getElementById('shareEmail').focus();
        }
    }

    function _closeDialog() {
        const dialog = document.getElementById('shareDialog');
        if (dialog) dialog.style.display = 'none';
    }

    async function _handleSubmit(e) {
        e.preventDefault();
        const agentId = document.getElementById('shareAgentId').value;
        const email = document.getElementById('shareEmail').value.trim();
        const message = document.getElementById('shareMessage').value.trim();
        const sendBtn = document.getElementById('shareSendBtn');

        _hideMsg('shareFormError');
        _hideMsg('shareFormSuccess');

        if (!email) {
            _showMsg('shareFormError', 'Recipient email is required.');
            return;
        }

        sendBtn.disabled = true;
        sendBtn.textContent = 'Sending…';

        try {
            const token = localStorage.getItem('auth_token');
            const r = await fetch(`${API_BASE}/${agentId}/share`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'Authorization': `Bearer ${token}`,
                },
                body: JSON.stringify({ recipient_email: email, message }),
            });

            if (r.ok) {
                _showMsg('shareFormSuccess', 'Agent shared successfully!');
                setTimeout(_closeDialog, 1800);
            } else {
                const err = await r.json().catch(() => ({}));
                _showMsg('shareFormError', err.detail || 'Share failed. Please try again.');
            }
        } catch {
            _showMsg('shareFormError', 'Network error. Please try again.');
        } finally {
            sendBtn.disabled = false;
            sendBtn.textContent = 'Send';
        }
    }

    function _showMsg(id, text) {
        const el = document.getElementById(id);
        if (!el) return;
        el.textContent = text;
        el.style.display = 'block';
    }

    function _hideMsg(id) {
        const el = document.getElementById(id);
        if (el) el.style.display = 'none';
    }

    global.ShareHandler = { init };

}(window));
