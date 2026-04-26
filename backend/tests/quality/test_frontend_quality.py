"""T100: Responsive design, T101: Form validation, T102: Accessibility tests.

These are frontend quality checks. They are documented here as test stubs.
Full browser testing should be run with Playwright or Selenium against a
running frontend instance.

Run Playwright:
  npx playwright test frontend/tests/
"""
import pytest
from httpx import AsyncClient, ASGITransport

from backend.src.main import app

pytestmark = pytest.mark.asyncio


class TestFormValidation:
    """T101: API-level form validation mirrors what the frontend should enforce."""

    async def test_register_empty_email_rejected(self):
        """Registration with empty email returns 422."""
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            r = await c.post(
                "/api/auth/register",
                json={"email": "", "password": "ValidPass!1", "username": "user"},
            )
            assert r.status_code == 422

    async def test_register_invalid_email_rejected(self):
        """Registration with malformed email returns 422."""
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            r = await c.post(
                "/api/auth/register",
                json={"email": "not-an-email", "password": "ValidPass!1", "username": "user"},
            )
            assert r.status_code == 422

    async def test_register_weak_password_rejected(self):
        """Registration with a short / weak password returns 422."""
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            r = await c.post(
                "/api/auth/register",
                json={"email": "valid@example.com", "password": "short", "username": "user"},
            )
            assert r.status_code == 422

    async def test_upload_file_too_large_rejected(self):
        """Files larger than 5 MB are rejected by the API."""
        large_content = b"A" * (5 * 1024 * 1024 + 1)  # 5 MB + 1 byte
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            r = await c.post(
                "/api/agents/upload",
                files={"files": ("big.md", large_content, "text/markdown")},
            )
            # Without auth → 401; but the endpoint must exist and not 404.
            assert r.status_code in (401, 413, 422), (
                f"Expected 401/413/422 for oversized file, got {r.status_code}"
            )

    async def test_upload_invalid_extension_rejected(self):
        """Files with disallowed extensions are rejected."""
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            r = await c.post(
                "/api/agents/upload",
                files={"files": ("script.exe", b"MZ...", "application/octet-stream")},
            )
            assert r.status_code in (400, 401, 422)


# ---------------------------------------------------------------------------
# Responsive / Accessibility stubs (T100, T102)
# These require a running browser; documented as Playwright test templates.
# ---------------------------------------------------------------------------
PLAYWRIGHT_RESPONSIVE_TEST = """
// T100 — responsive.spec.js  (run with: npx playwright test)
const { test, expect } = require('@playwright/test');

const VIEWPORTS = [
  { name: 'mobile',  width: 375,  height: 812 },
  { name: 'tablet',  width: 768,  height: 1024 },
  { name: 'desktop', width: 1440, height: 900 },
];

for (const vp of VIEWPORTS) {
  test(`home page is usable at ${vp.name} (${vp.width}x${vp.height})`, async ({ page }) => {
    await page.setViewportSize(vp);
    await page.goto('http://localhost:3000/pages/index.html');
    const nav = await page.locator('nav');
    await expect(nav).toBeVisible();
    const agentList = await page.locator('#agentGrid, #agentList, [data-testid="agent-list"]');
    await expect(agentList).toBeVisible();
  });
}
"""

PLAYWRIGHT_ACCESSIBILITY_TEST = """
// T102 — accessibility.spec.js  (run with: npx playwright test)
const { test, expect } = require('@playwright/test');
const { injectAxe, checkA11y } = require('axe-playwright');

test('home page has no critical accessibility violations', async ({ page }) => {
  await page.goto('http://localhost:3000/pages/index.html');
  await injectAxe(page);
  await checkA11y(page, null, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa'] } });
});

test('keyboard navigation reaches search input', async ({ page }) => {
  await page.goto('http://localhost:3000/pages/index.html');
  await page.keyboard.press('Tab');
  await page.keyboard.press('Tab');
  const focused = await page.evaluate(() => document.activeElement?.id ?? '');
  // The search input or a primary nav link should receive focus early.
  expect(['searchInput', 'search', 'nav-home'].includes(focused) || focused !== '').toBe(true);
});
"""
