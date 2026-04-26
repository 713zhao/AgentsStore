/**
 * Authentication module (T033, T034, T036)
 * Handles: login form, register form, logout, session timeout, token storage
 */

const AUTH_TOKEN_KEY = "agent_mgr_token";
const AUTH_USER_KEY = "agent_mgr_user";
const SESSION_TIMEOUT_HOURS = 24;
const SESSION_WARNING_MINUTES = 30;

// ============================================================
// Token Storage
// ============================================================

export function saveAuth(token, userId, expiresIn, remember = false) {
    const storage = remember ? localStorage : sessionStorage;
    const expiresAt = Date.now() + expiresIn * 1000;
    storage.setItem(AUTH_TOKEN_KEY, token);
    storage.setItem(AUTH_USER_KEY, JSON.stringify({ userId, expiresAt }));
}

export function getToken() {
    return localStorage.getItem(AUTH_TOKEN_KEY) || sessionStorage.getItem(AUTH_TOKEN_KEY);
}

export function getUserInfo() {
    const raw = localStorage.getItem(AUTH_USER_KEY) || sessionStorage.getItem(AUTH_USER_KEY);
    if (!raw) return null;
    try {
        return JSON.parse(raw);
    } catch {
        return null;
    }
}

export function isAuthenticated() {
    const token = getToken();
    const info = getUserInfo();
    if (!token || !info) return false;
    if (info.expiresAt && Date.now() > info.expiresAt) {
        clearAuth();
        return false;
    }
    return true;
}

export function clearAuth() {
    localStorage.removeItem(AUTH_TOKEN_KEY);
    localStorage.removeItem(AUTH_USER_KEY);
    sessionStorage.removeItem(AUTH_TOKEN_KEY);
    sessionStorage.removeItem(AUTH_USER_KEY);
}

// ============================================================
// API Calls
// ============================================================

const API_BASE = "/api";

async function apiPost(endpoint, body) {
    const res = await fetch(`${API_BASE}${endpoint}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
        throw new Error(data.detail || data.error || `Request failed: ${res.status}`);
    }
    return data;
}

// ============================================================
// Login
// ============================================================

export async function login(email, password, remember = false) {
    const data = await apiPost("/auth/login", { email, password });
    saveAuth(data.token, data.user_id, data.expires_in, remember);
    return data;
}

// ============================================================
// Register
// ============================================================

export async function register(email, password, username = "") {
    const body = { email, password };
    if (username) body.username = username;
    const data = await apiPost("/auth/register", body);
    saveAuth(data.token, data.user_id, data.expires_in, false);
    return data;
}

// ============================================================
// Logout (T034)
// ============================================================

export async function logout() {
    const token = getToken();
    if (token) {
        try {
            await fetch(`${API_BASE}/auth/logout`, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "Authorization": `Bearer ${token}`,
                },
                body: JSON.stringify({ token }),
            });
        } catch {
            // Swallow network errors — always clear local state
        }
    }
    clearAuth();
    window.location.href = "/pages/login.html";
}

// ============================================================
// Session Timeout Check (T036)
// ============================================================

let _warningShown = false;
let _timeoutInterval = null;

export function startSessionWatch() {
    if (_timeoutInterval) return;

    _timeoutInterval = setInterval(() => {
        if (!isAuthenticated()) {
            stopSessionWatch();
            _handleExpiredSession();
            return;
        }

        const info = getUserInfo();
        if (!info?.expiresAt) return;

        const remainingMs = info.expiresAt - Date.now();
        const warningThresholdMs = SESSION_WARNING_MINUTES * 60 * 1000;

        if (remainingMs <= 0) {
            stopSessionWatch();
            _handleExpiredSession();
        } else if (remainingMs <= warningThresholdMs && !_warningShown) {
            _warningShown = true;
            _showSessionWarning(Math.ceil(remainingMs / 60000));
        }
    }, 60_000); // check every minute
}

export function stopSessionWatch() {
    if (_timeoutInterval) {
        clearInterval(_timeoutInterval);
        _timeoutInterval = null;
    }
}

function _handleExpiredSession() {
    clearAuth();
    alert("Your session has expired. Please sign in again.");
    window.location.href = "/pages/login.html?reason=expired";
}

function _showSessionWarning(minutesLeft) {
    const confirmed = confirm(
        `Your session will expire in ${minutesLeft} minute${minutesLeft > 1 ? "s" : ""}.\n\nClick OK to stay signed in, or Cancel to sign out.`
    );
    if (confirmed) {
        _refreshToken().then(() => { _warningShown = false; }).catch(() => logout());
    } else {
        logout();
    }
}

async function _refreshToken() {
    const token = getToken();
    if (!token) return;

    const res = await fetch(`${API_BASE}/auth/refresh`, {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            "Authorization": `Bearer ${token}`,
        },
    });

    if (res.ok) {
        const data = await res.json();
        const info = getUserInfo();
        saveAuth(data.token, data.user_id, data.expires_in, Boolean(localStorage.getItem(AUTH_TOKEN_KEY)));
    } else {
        clearAuth();
        window.location.href = "/pages/login.html?reason=refresh_failed";
    }
}

// ============================================================
// Form Validation
// ============================================================

export function validateEmail(email) {
    return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email);
}

export function validatePassword(password) {
    const errors = [];
    if (password.length < 8) errors.push("At least 8 characters");
    if (!/[A-Z]/.test(password)) errors.push("At least one uppercase letter");
    if (!/[a-z]/.test(password)) errors.push("At least one lowercase letter");
    if (!/[0-9]/.test(password)) errors.push("At least one digit");
    return errors;
}

export function getPasswordStrength(password) {
    const errors = validatePassword(password);
    if (errors.length === 0) return { level: "strong", label: "Strong" };
    if (errors.length <= 1) return { level: "medium", label: "Medium" };
    return { level: "weak", label: "Weak" };
}

// ============================================================
// Login Page Initialization
// ============================================================

function initLoginPage() {
    const loginForm = document.getElementById("loginForm");
    const registerForm = document.getElementById("registerForm");
    const switchToRegister = document.getElementById("switchToRegister");
    const switchToLogin = document.getElementById("switchToLogin");
    const switchWrap = document.getElementById("switchToLoginWrap");
    const authHeader = document.querySelector(".auth-header p");

    // If already authenticated, redirect to home
    if (isAuthenticated()) {
        window.location.href = "/";
        return;
    }

    // Check URL params for messages
    const params = new URLSearchParams(window.location.search);
    if (params.get("reason") === "expired") {
        showFormError("loginForm", "Your session expired. Please sign in again.");
    }

    // Toggle password visibility
    document.querySelectorAll(".toggle-password").forEach((btn) => {
        btn.addEventListener("click", () => {
            const input = btn.previousElementSibling;
            input.type = input.type === "password" ? "text" : "password";
        });
    });

    // Switch to register form
    switchToRegister?.addEventListener("click", (e) => {
        e.preventDefault();
        loginForm.style.display = "none";
        registerForm.style.display = "block";
        switchWrap.style.display = "block";
        if (authHeader) authHeader.style.display = "none";
        document.querySelector("h1").textContent = "Create Account";
    });

    // Switch back to login
    switchToLogin?.addEventListener("click", (e) => {
        e.preventDefault();
        registerForm.style.display = "none";
        loginForm.style.display = "block";
        switchWrap.style.display = "none";
        if (authHeader) authHeader.style.display = "block";
        document.querySelector("h1").textContent = "Sign In";
    });

    // Password strength indicator
    document.getElementById("regPassword")?.addEventListener("input", (e) => {
        const strength = getPasswordStrength(e.target.value);
        const indicator = document.getElementById("passwordStrength");
        if (indicator) {
            indicator.textContent = e.target.value ? `Strength: ${strength.label}` : "";
            indicator.className = `password-strength strength-${strength.level}`;
        }
    });

    // Login form submission
    loginForm?.addEventListener("submit", async (e) => {
        e.preventDefault();
        clearErrors();
        const email = document.getElementById("email").value.trim();
        const password = document.getElementById("password").value;
        const remember = document.getElementById("rememberMe").checked;

        if (!validateEmail(email)) {
            showFieldError("emailError", "Please enter a valid email address");
            return;
        }
        if (!password) {
            showFieldError("passwordError", "Password is required");
            return;
        }

        setSubmitting("submitBtn", true);
        try {
            await login(email, password, remember);
            window.location.href = "/";
        } catch (err) {
            showFormError("formError", err.message || "Sign in failed. Please try again.");
        } finally {
            setSubmitting("submitBtn", false);
        }
    });

    // Register form submission
    registerForm?.addEventListener("submit", async (e) => {
        e.preventDefault();
        clearErrors();
        const username = document.getElementById("regUsername").value.trim();
        const email = document.getElementById("regEmail").value.trim();
        const password = document.getElementById("regPassword").value;

        if (!validateEmail(email)) {
            showFieldError("regEmailError", "Please enter a valid email address");
            return;
        }
        const pwErrors = validatePassword(password);
        if (pwErrors.length > 0) {
            showFieldError("regPasswordError", pwErrors.join(", "));
            return;
        }

        setSubmitting("regSubmitBtn", true);
        try {
            await register(email, password, username);
            window.location.href = "/";
        } catch (err) {
            showFormError("regFormError", err.message || "Registration failed. Please try again.");
        } finally {
            setSubmitting("regSubmitBtn", false);
        }
    });
}

// ============================================================
// UI Helpers
// ============================================================

function showFieldError(elementId, message) {
    const el = document.getElementById(elementId);
    if (el) { el.textContent = message; el.style.display = "block"; }
}

function showFormError(formId, message) {
    const el = document.getElementById(formId) || document.getElementById(formId.replace("Form", "FormError"));
    const errEl = document.getElementById(
        formId === "loginForm" ? "formError" : "regFormError"
    ) || document.getElementById(formId);
    if (errEl) { errEl.textContent = message; errEl.style.display = "block"; }
}

function clearErrors() {
    document.querySelectorAll(".field-error").forEach((el) => {
        el.textContent = "";
        el.style.display = "none";
    });
    document.querySelectorAll(".form-error").forEach((el) => {
        el.textContent = "";
        el.style.display = "none";
    });
}

function setSubmitting(btnId, submitting) {
    const btn = document.getElementById(btnId);
    if (!btn) return;
    btn.disabled = submitting;
    btn.textContent = submitting ? "Please wait..." : btn.dataset.label || btn.textContent;
    if (!btn.dataset.label && !submitting) {
        btn.textContent = btnId === "submitBtn" ? "Sign In" : "Create Account";
    }
}

// Auto-initialize when on the login page
if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initLoginPage);
} else {
    initLoginPage();
}
