/**
 * Like / favorite button (T088).
 * Wires up #likeBtn on the agent-detail page.
 */
(function (global) {
    'use strict';

    const API_BASE = `http://${window.location.hostname}:8001/api/agents`;

    function init(agentId, initialLikeCount, isFavorite) {
        const btn = document.getElementById('likeBtn');
        if (!btn) return;

        _updateButton(btn, isFavorite, initialLikeCount);

        btn.addEventListener('click', async () => {
            const token = localStorage.getItem('auth_token');
            if (!token) {
                alert('Sign in to like agents.');
                return;
            }

            const currentlyLiked = btn.dataset.liked === 'true';
            const action = currentlyLiked ? 'unlike' : 'like';

            try {
                const r = await fetch(`${API_BASE}/${agentId}/like`, {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'Authorization': `Bearer ${token}`,
                    },
                    body: JSON.stringify({ action }),
                });

                if (r.ok) {
                    const data = await r.json();
                    _updateButton(btn, data.is_favorite, data.like_count);
                } else if (r.status === 401) {
                    alert('Session expired. Please sign in again.');
                }
            } catch {
                console.warn('Like request failed');
            }
        });
    }

    function _updateButton(btn, isFavorite, likeCount) {
        btn.dataset.liked = isFavorite ? 'true' : 'false';
        btn.textContent = isFavorite
            ? `♥ Liked (${likeCount})`
            : `♡ Like (${likeCount})`;
        btn.style.color = isFavorite ? '#e74c3c' : '';
    }

    global.LikeButton = { init };

}(window));
