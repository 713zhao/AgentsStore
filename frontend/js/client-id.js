// Generates (once) and persists an anonymous per-browser id in localStorage,
// used to de-duplicate "unique downloads" server-side without requiring login.
function getAapClientId() {
    const KEY = 'aap_client_id';
    let id = localStorage.getItem(KEY);
    if (!id) {
        id = (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
        localStorage.setItem(KEY, id);
    }
    return id;
}
