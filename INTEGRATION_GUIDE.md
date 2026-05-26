# Quick Integration Guide - New Installation Modal

This guide shows exactly what to change in your HTML and JavaScript files to use the new two-method installation system.

## Step 1: Check Current HTML

Find `frontend/index.html` and look for the install modal container. It probably looks like:

```html
<!-- Current (OLD) -->
<div id="installModal"></div>
```

Or it might not exist at all.

## Step 2: Update HTML

**Replace the line above with:**

```html
<!-- NEW - Container for enhanced install modal -->
<div id="installModalContainer"></div>
```

That's it! The JavaScript will inject the modal HTML dynamically.

## Step 3: Update Script References

Find the `<script>` tags in your HTML (usually at the bottom of `<body>`).

**Look for:** 
```html
<script src="js/install-modal.js"></script>
```

**Replace with:**
```html
<script src="js/install-modal-v2.js"></script>
```

## Step 4: Verify Other Scripts Still Work

Make sure you still have these scripts:

```html
<!-- These should all still be present -->
<script src="js/app.js"></script>
<script src="js/install.js"></script>
<script src="js/auth.js"></script>
<!-- ... other scripts ... -->
```

## Step 5: No Code Changes Needed!

All your existing JavaScript code stays the same:

```javascript
// This code continues to work exactly as before:
window.InstallModal.open(agentId, agentName);

// The modal will now have two tabs instead of just one download option
```

## Full Example HTML Changes

### Before (Old)
```html
<!DOCTYPE html>
<html>
<head>
    <title>Agent Manager</title>
    <link rel="stylesheet" href="styles.css">
</head>
<body>
    <div id="app"></div>
    
    <!-- Old modal reference -->
    <div id="installModal"></div>
    
    <script src="js/install-modal.js"></script>
    <script src="js/app.js"></script>
</body>
</html>
```

### After (New) ✨
```html
<!DOCTYPE html>
<html>
<head>
    <title>Agent Manager</title>
    <link rel="stylesheet" href="styles.css">
</head>
<body>
    <div id="app"></div>
    
    <!-- NEW: Container for enhanced install modal -->
    <div id="installModalContainer"></div>
    
    <script src="js/install-modal-v2.js"></script>
    <script src="js/app.js"></script>
</body>
</html>
```

## What Changes for Users?

### Before: Download Only
```
1. Click Install
   ↓
2. Click Download
   ↓
3. Double-click downloaded file
   ↓
4. Click OK
   ↓
5. Restart VS Code
```

### After: Two Options Available ⭐

**Option 1 (Recommended):**
```
1. Click Install
   ↓
2. Click "Copy Command" tab (default)
   ↓
3. Click Copy
   ↓
4. Paste in PowerShell
   ↓
5. Press Enter
   ↓
6. Restart VS Code
```

**Option 2 (Traditional):**
```
1. Click Install
   ↓
2. Click "Download Script" tab
   ↓
3. Click Download
   ↓
4. Double-click file
   ↓
5. Click OK
   ↓
6. Restart VS Code
```

## Testing the Integration

1. **Update HTML file** as shown above
2. **Copy these two new files to frontend/:**
   - `frontend/components/install-modal-enhanced.html`
   - `frontend/js/install-modal-v2.js`

3. **Start servers:**
   ```powershell
   .\start-servers.ps1
   ```

4. **Test in browser:**
   ```
   http://localhost:3000
   ```

5. **Click Install on any agent** - You should see:
   - Two tabs: "📋 Copy Command" and "⬇️ Download Script"
   - "Copy Command" tab is selected by default
   - Copy button shows the PowerShell one-liner

6. **Test copy-paste method:**
   - Click Copy button
   - Open PowerShell
   - Paste the command
   - Press Enter
   - Wait for success message
   - Restart VS Code

7. **Test download method:**
   - Click "Download Script" tab
   - Click Download button
   - File downloads to Downloads folder
   - Double-click the .vbs file
   - Success popup appears

## Common Issues

### Issue: Modal doesn't appear when clicking Install
**Solution:**
1. Check browser console (F12) for errors
2. Verify `install-modal-enhanced.html` is in `frontend/components/`
3. Verify `install-modal-v2.js` is in `frontend/js/`
4. Check network tab to see if files are loading
5. Hard refresh (Ctrl+Shift+R)

### Issue: Copy button doesn't work
**Solution:**
1. Verify browser has clipboard permissions
2. Check console for JavaScript errors
3. Verify backend is running on port 8001
4. Try accessing http://localhost:8001/api/agents to verify backend

### Issue: PowerShell command fails
**Solution:**
1. Verify PowerShell 5.0+ (built into Windows 10+)
2. Try running `pwsh` instead of `powershell` (new version)
3. Check that backend is accessible from your machine
4. Verify agent ID is correct

### Issue: Backend returns 404 for install-command endpoint
**Solution:**
1. Verify you updated `backend/src/api/routes/agents.py` with new endpoints
2. Restart backend server
3. Test endpoint directly: `http://localhost:8001/api/agents/{agentId}/install-command`

## Files to Have in Frontend

After integration, you should have:

```
frontend/
├── index.html (UPDATED)
├── styles.css
├── serve.py
├── components/
│   ├── ...existing components...
│   └── install-modal-enhanced.html (NEW)
├── js/
│   ├── app.js
│   ├── install-modal-v2.js (NEW) ← Replace old install-modal.js
│   ├── install.js
│   ├── auth.js
│   └── ...other scripts...
└── pages/
    └── ...
```

## Rollback Plan

If you need to revert to the old system:

1. **Restore old HTML:**
   ```html
   <div id="installModal"></div>
   ```

2. **Restore old script:**
   ```html
   <script src="js/install-modal.js"></script>
   ```

3. **Remove new files:**
   - Delete `frontend/components/install-modal-enhanced.html`
   - Delete `frontend/js/install-modal-v2.js`

4. **Remove backend endpoints:**
   - Remove the two new GET endpoints from `backend/src/api/routes/agents.py`

Users can still use the old download method which is unchanged.

## Summary

| Step | What to Do | File |
|------|-----------|------|
| 1 | Replace `<div id="installModal">` with `<div id="installModalContainer">` | `index.html` |
| 2 | Replace `install-modal.js` with `install-modal-v2.js` reference | `index.html` |
| 3 | Copy new component HTML file | `components/install-modal-enhanced.html` |
| 4 | Copy new modal script file | `js/install-modal-v2.js` |
| 5 | Restart servers | Terminal |
| 6 | Test in browser | `http://localhost:3000` |

That's it! The installation modal now has automatic copy-paste support while keeping the traditional download method as a fallback.

---

**For detailed info:** See [INSTALLATION_METHODS.md](INSTALLATION_METHODS.md)
**For implementation details:** See [INSTALLATION_IMPLEMENTATION.md](INSTALLATION_IMPLEMENTATION.md)
