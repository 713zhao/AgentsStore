/**
 * Authentication module
 * Handles: login, register, logout, session timeout, token storage
 *
 * Loaded as a plain <script> (no ES modules) so functions are global.
 * Token key "auth_token" matches app.js storage conventions.
 */

// ─── Constants ───────────────────────────────────────────────────────────────

const _AUTH_TOKEN_KEY = "auth_token";
const _AUTH_USER_KEY  = "auth_user";
const _SESSION_WARN_MINUTES = 30;

// Detect backend URL the same way app.js does
const _API_BASE = ['localhost', '127.0.0.1'].includes(window.location.hostname)
    ? "http://localhost:8001/api"
    : "/api";

console.log("[Auth] API Base URL:", _API_BASE);

// ─── Token Storage ───────────────────────────────────────────────────────────

function saveAuth(token, userId, username, expiresIn, remember) {
    const storage = remember ? localStorage : sessionStorage;
    const expiresAt = Date.now() + expiresIn * 1000;
    storage.setItem(_AUTH_TOKEN_KEY, token);
    storage.setItem(_AUTH_USER_KEY, JSON.stringify({ userId, username, expiresAt }));
    // Keep app.js compatible keys
    storage.setItem("user_id", userId);
    storage.setItem("auth_username", username);
}

function getToken() {
    return localStorage.getItem(_AUTH_TOKEN_KEY) || sessionStorage.getItem(_AUTH_TOKEN_KEY);
}

function getAuthUser() {
    const raw = localStorage.getItem(_AUTH_USER_KEY) || sessionStorage.getItem(_AUTH_USER_KEY);
    if (!raw) return null;
    try { return JSON.parse(raw); } catch { return null; }
}

function isAuthenticated() {
    const token = getToken();
    const info  = getAuthUser();
    if (!token || !info) return false;
    if (info.expiresAt && Date.now() > info.expiresAt) { clearAuth(); return false; }
    return true;
}

function clearAuth() {
    [localStorage, sessionStorage].forEach(s => {
        s.removeItem(_AUTH_TOKEN_KEY);
        s.removeItem(_AUTH_USER_KEY);
        s.removeItem("auth_token");
        s.removeItem("user_id");
        s.removeItem("auth_username");
    });
}

// ─── API helpers ─────────────────────────────────────────────────────────────

async function _apiPost(endpoint, body) {
    const url = `${_API_BASE}${endpoint}`;
    console.log("[Auth] POST request to:", url);
    const res = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
        console.error("[Auth] Request failed:", res.status, data);
        const err = new Error(data.detail || data.error || `Request failed: ${res.status}`);
        err.status = res.status;
        err.detail = data.detail;
        throw err;
    }
    return data;
}

// ─── Auth Actions ─────────────────────────────────────────────────────────────

async function authLogin(identifier, password, remember) {
    const data = await _apiPost("/auth/login", { identifier, password });
    saveAuth(data.token, data.user_id, data.username, data.expires_in, !!remember);
    return data;
}

async function authRegister(email, password, username) {
    const body = { email, password };
    if (username) body.username = username;
    const data = await _apiPost("/auth/register", body);
    saveAuth(data.token, data.user_id, data.username, data.expires_in, false);
    return data;
}

async function authLogout() {
    const token = getToken();
    if (token) {
        try {
            await fetch(`${_API_BASE}/auth/logout`, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "Authorization": `Bearer ${token}`,
                },
                body: JSON.stringify({ token }),
            });
        } catch { /* swallow — always clear local state */ }
    }
    clearAuth();
    window.location.href = "/pages/login.html";
}

// ─── Validation ───────────────────────────────────────────────────────────────

function validateEmail(email) {
    return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email);
}

/** Must be a valid email from @aumovio.com */
function validateAumovioEmail(email) {
    return /^[^\s@]+@aumovio\.com$/i.test(email);
}

function validatePassword(password) {
    const errors = [];
    if (password.length < 8)     errors.push("at least 8 characters");
    if (!/[A-Z]/.test(password)) errors.push("one uppercase letter");
    if (!/[a-z]/.test(password)) errors.push("one lowercase letter");
    if (!/[0-9]/.test(password)) errors.push("one digit");
    return errors;
}

function getPasswordStrength(password) {
    const e = validatePassword(password);
    if (e.length === 0) return { level: "strong", label: "Strong ✓" };
    if (e.length <= 1)  return { level: "medium", label: "Medium" };
    return { level: "weak", label: "Weak" };
}

// ─── Session Watch ────────────────────────────────────────────────────────────

let _sessionInterval = null;

function startSessionWatch() {
    if (_sessionInterval) return;
    _sessionInterval = setInterval(() => {
        if (!isAuthenticated()) { stopSessionWatch(); _onSessionExpired(); }
    }, 60_000);
}

function stopSessionWatch() {
    clearInterval(_sessionInterval);
    _sessionInterval = null;
}

function _onSessionExpired() {
    clearAuth();
    alert("Your session has expired. Please sign in again.");
    window.location.href = "/pages/login.html?reason=expired";
}

// ─── UI helpers ───────────────────────────────────────────────────────────────

function _showFieldError(id, msg) {
    const el = document.getElementById(id);
    if (el) { el.textContent = msg; el.style.display = "block"; }
}

function _clearFieldError(id) {
    const el = document.getElementById(id);
    if (el) { el.textContent = ""; el.style.display = "none"; }
}

function _clearAllErrors() {
    document.querySelectorAll(".field-error").forEach(el => {
        el.textContent = ""; el.style.display = "none";
    });
    document.querySelectorAll(".form-error").forEach(el => {
        el.textContent = ""; el.style.display = "none";
    });
}

function _showFormError(id, msg) {
    const el = document.getElementById(id);
    if (el) { el.textContent = msg; el.style.display = "block"; }
}

function _setBusy(btnId, busy, defaultLabel) {
    const btn = document.getElementById(btnId);
    if (!btn) return;
    btn.disabled = busy;
    btn.textContent = busy ? "Please wait…" : defaultLabel;
}

// ─── Login Page Init ──────────────────────────────────────────────────────────

function _initLoginPage() {
    const loginForm    = document.getElementById("loginForm");
    const registerForm = document.getElementById("registerForm");
    if (!loginForm && !registerForm) return; // not on auth page

    if (isAuthenticated()) { window.location.href = "/"; return; }

    const params = new URLSearchParams(window.location.search);
    if (params.get("reason") === "expired") {
        _showFormError("formError", "Your session expired. Please sign in again.");
    }

    // Toggle password visibility
    document.querySelectorAll(".toggle-password").forEach(btn => {
        btn.addEventListener("click", () => {
            const input = btn.previousElementSibling;
            if (input && input.tagName === "INPUT") {
                input.type = input.type === "password" ? "text" : "password";
                btn.textContent = input.type === "password" ? "👁" : "🙈";
            }
        });
    });

    // ── Signup: reveal extra fields when email is a valid @aumovio.com ───────
    const regEmailInput         = document.getElementById("regEmail");
    const regUsernameGroup      = document.getElementById("regUsernameGroup");
    const regPasswordGroup      = document.getElementById("regPasswordGroup");
    const regPasswordConfirmGrp = document.getElementById("regPasswordConfirmGroup");
    const regUsernameInput      = document.getElementById("regUsername");
    const regSubmitBtn          = document.getElementById("regSubmitBtn");
    let   _usernameManuallyChanged = false;

    function _evaluateRegEmail() {
        const email = regEmailInput ? regEmailInput.value.trim() : "";
        _clearFieldError("regEmailError");
        if (!email)                    { _hideRegExtras(); return; }
        if (!validateEmail(email))     { _showFieldError("regEmailError", "Please enter a valid email address."); _hideRegExtras(); return; }
        if (!validateAumovioEmail(email)) { _showFieldError("regEmailError", "Only @aumovio.com email addresses are accepted."); _hideRegExtras(); return; }
        // Valid — show username and password fields
        [regUsernameGroup, regPasswordGroup, regPasswordConfirmGrp].forEach(g => { if (g) g.style.display = "block"; });
        if (regSubmitBtn) regSubmitBtn.disabled = false;
        if (regUsernameInput && !_usernameManuallyChanged) {
            regUsernameInput.value = email.split("@")[0];
        }
    }

    function _hideRegExtras() {
        [regUsernameGroup, regPasswordGroup, regPasswordConfirmGrp].forEach(g => { if (g) g.style.display = "none"; });
        if (regSubmitBtn) regSubmitBtn.disabled = true;
    }

    if (regEmailInput) {
        regEmailInput.addEventListener("input",  _evaluateRegEmail);
        regEmailInput.addEventListener("change", _evaluateRegEmail);
    }
    if (regUsernameInput) {
        regUsernameInput.addEventListener("input", () => { _usernameManuallyChanged = true; });
    }

    // Password strength indicator
    const regPasswordInput = document.getElementById("regPassword");
    if (regPasswordInput) {
        regPasswordInput.addEventListener("input", () => {
            const strength  = getPasswordStrength(regPasswordInput.value);
            const indicator = document.getElementById("passwordStrength");
            if (indicator) {
                indicator.textContent = regPasswordInput.value ? `Strength: ${strength.label}` : "";
                indicator.className   = `password-strength strength-${strength.level}`;
            }
        });
    }

    // ── Switch helpers ────────────────────────────────────────────────────────
    function _switchToRegister(prefillEmail, prefillUsername) {
        if (loginForm)    loginForm.style.display    = "none";
        if (registerForm) registerForm.style.display = "block";
        const wrap   = document.getElementById("switchToLoginWrap");
        const hdrP   = document.querySelector(".auth-header p");
        const h1     = document.querySelector("h1");
        if (wrap) wrap.style.display  = "block";
        if (hdrP) hdrP.style.display  = "none";
        if (h1)   h1.textContent      = "Create Account";
        _usernameManuallyChanged = false;

        if (prefillEmail && regEmailInput) {
            regEmailInput.value = prefillEmail;
            _evaluateRegEmail();
            if (prefillUsername && regUsernameInput) {
                regUsernameInput.value = prefillUsername;
                _usernameManuallyChanged = true;
            }
        }
    }

    function _switchToLogin() {
        if (registerForm) registerForm.style.display = "none";
        if (loginForm)    loginForm.style.display    = "block";
        const wrap = document.getElementById("switchToLoginWrap");
        const hdrP = document.querySelector(".auth-header p");
        const h1   = document.querySelector("h1");
        if (wrap) wrap.style.display = "none";
        if (hdrP) hdrP.style.display = "block";
        if (h1)   h1.textContent     = "Sign In";
    }

    document.getElementById("switchToRegister")?.addEventListener("click", e => { e.preventDefault(); _switchToRegister(); });
    document.getElementById("switchToLogin")?.addEventListener("click",    e => { e.preventDefault(); _switchToLogin(); });

    // ── Login form submission ─────────────────────────────────────────────────
    loginForm?.addEventListener("submit", async e => {
        e.preventDefault();
        _clearAllErrors();

        const identifier = (document.getElementById("loginId")?.value || "").trim();
        const password   = (document.getElementById("password")?.value || "");
        const remember   = document.getElementById("rememberMe")?.checked || false;

        if (!identifier) { _showFieldError("loginIdError", "Please enter your email or username."); return; }
        if (!password)   { _showFieldError("passwordError", "Password is required."); return; }

        _setBusy("submitBtn", true, "Sign In");
        try {
            await authLogin(identifier, password, remember);
            window.location.href = "/pages/manager.html";
        } catch (err) {
            if (err.status === 404 && err.detail === "USER_NOT_FOUND") {
                const isEmail   = identifier.includes("@");
                const emailHint = isEmail ? identifier : "";
                const userHint  = !isEmail ? identifier : "";
                _showFormError("formError", `No account found for "${identifier}". Switching to Sign Up…`);
                setTimeout(() => { _clearAllErrors(); _switchToRegister(emailHint, userHint); }, 1400);
            } else {
                _showFormError("formError", err.message || "Sign in failed. Please try again.");
            }
        } finally {
            _setBusy("submitBtn", false, "Sign In");
        }
    });

    // ── Register form submission ──────────────────────────────────────────────
    registerForm?.addEventListener("submit", async e => {
        e.preventDefault();
        _clearAllErrors();

        const email    = (regEmailInput?.value    || "").trim();
        const username = (regUsernameInput?.value || "").trim();
        const password = regPasswordInput?.value  || "";
        const confirm  = (document.getElementById("regPasswordConfirm")?.value || "");

        if (!validateAumovioEmail(email)) {
            _showFieldError("regEmailError", "Only @aumovio.com email addresses are accepted.");
            return;
        }
        const pwErrors = validatePassword(password);
        if (pwErrors.length > 0) {
            _showFieldError("regPasswordError", `Password must have: ${pwErrors.join(", ")}.`);
            return;
        }
        if (password !== confirm) {
            _showFieldError("regPasswordConfirmError", "Passwords do not match.");
            return;
        }

        _setBusy("regSubmitBtn", true, "Create Account");
        try {
            await authRegister(email, password, username);
            // Token stored — redirect to home (auto-login)
            window.location.href = "/";
        } catch (err) {
            _showFormError("regFormError", err.message || "Registration failed. Please try again.");
        } finally {
            _setBusy("regSubmitBtn", false, "Create Account");
        }
    });

    // Open register mode if URL requests it
    if (params.get("mode") === "register") {
        _switchToRegister(params.get("email") || "", params.get("username") || "");
    }
}

// ─── Nav Bar Init (runs on every page that has #authNavBtn / #managerLink) ───

function _initNavBar() {
    const authNavBtn  = document.getElementById('authNavBtn');
    const managerLink = document.getElementById('managerLink');
    if (!authNavBtn && !managerLink) return;

    const loggedIn = isAuthenticated();
    const user     = getAuthUser();
    const username = (user && user.username) ? user.username : '';
    const initial  = username ? username[0].toUpperCase() : '?';

    if (authNavBtn) {
        if (loggedIn) {
            authNavBtn.innerHTML = `<span class="user-avatar" title="${_escHtml(username)}">${initial}</span>`;
            authNavBtn.onclick = (e) => { e.preventDefault(); clearAuth(); window.location.href = '/pages/login.html'; };
        } else {
            authNavBtn.textContent = 'Sign In';
            authNavBtn.onclick = (e) => { e.preventDefault(); window.location.href = '/pages/login.html'; };
        }
    }
    if (managerLink) {
        managerLink.style.display = loggedIn ? 'inline' : 'none';
    }
}

function _escHtml(s) {
    return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

// ─── Public AuthService (consumed by agent-list.js and other modules) ────────

window.AuthService = {
    getToken,
    getAuthUser,
    isAuthenticated,
    clearAuth,
    saveAuth,
    authLogin,
    authRegister,
    authLogout,
};

// Auto-initialize when DOM is ready
if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => {
        _initNavBar();
        _initLoginPage();
    });
} else {
    _initNavBar();
    _initLoginPage();
}

