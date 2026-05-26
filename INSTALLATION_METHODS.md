# Agent Installation - Two Methods

This guide explains the two installation methods now available for agents:

## Method 1: Copy-Paste Command (Recommended) ⭐

**What it is:** The fastest way to install agents - copy a one-liner command and paste it into PowerShell. Installation runs automatically!

**Steps:**
1. Click "Install" on any agent
2. First tab appears: "📋 Copy Command"  
3. Click "Copy" button - command is copied to clipboard
4. Open PowerShell on your computer (Win+R → "powershell" → Enter)
5. Paste the command (Ctrl+V)
6. Press Enter
7. Wait for "Installation complete!" message
8. Restart VS Code

**Command Format:**
```powershell
irm 'http://your-server:8001/api/agents/{agentId}/install-script' | iex
```

**Why it's better:**
- ✅ No file downloads needed
- ✅ No file manager navigation 
- ✅ No double-clicking
- ✅ Automatic script generation on backend
- ✅ Works with any server address (localhost, IP, domain)
- ✅ One copy-paste operation

**Backend Endpoints:**
- `GET /api/agents/{agent_id}/install-command` → Returns the command
- `GET /api/agents/{agent_id}/install-script` → Returns the PowerShell script

## Method 2: Download Script (Traditional) ⬇️

**What it is:** Download a `.vbs` (VBScript) file, then double-click to install. Good for offline installations or users who prefer traditional downloads.

**Steps:**
1. Click "Install" on any agent
2. Switch to "⬇️ Download Script" tab
3. Click "Download" button
4. Go to your Downloads folder
5. Double-click the `.vbs` file
6. Click OK on the success popup
7. Restart VS Code

**Why use it:**
- ✅ Download visible in file manager
- ✅ Can save for later
- ✅ Works fully offline (no network needed after download)
- ✅ Familiar for users who like clicking files

**Existing Endpoint:**
- `GET /api/agents/{agent_id}/download` → Returns VBS script as download

## Implementation Details

### Frontend Components

**Enhanced Install Modal** (`frontend/components/install-modal-enhanced.html`):
- Two-tab interface: "Copy Command" and "Download Script"
- Tab switching for method selection
- Command display with copy button
- Download button with progress tracking

**Modal Script v2** (`frontend/js/install-modal-v2.js`):
- Load modal component
- Handle tab switching
- Copy-to-clipboard functionality
- Fetch command from backend
- Integrate with existing install.js for downloads

### Backend Endpoints

All endpoints in `backend/src/api/routes/agents.py`:

**1. Get Installation Command**
```python
@router.get("/{agent_id}/install-command")
# Returns: irm 'http://....:8001/api/agents/{id}/install-script' | iex
```

**2. Get Installation Script**
```python
@router.get("/{agent_id}/install-script")
# Returns: PowerShell script (plain text)
# Contains agent content, creates directories, installs agent
```

**3. Download VBS Script** (existing)
```python
@router.get("/{agent_id}/download")
# Returns: VBS script as file download
```

## Migration from Old Install Modal

If you're currently using the old install-modal.js, here's how to update:

### Step 1: Update HTML Components
Replace the modal container in `frontend/index.html`:
```html
<!-- OLD -->
<div id="installModal"></div>

<!-- NEW -->
<div id="installModalContainer"></div>
```

### Step 2: Update Script Reference
In your HTML, replace:
```html
<!-- OLD -->
<script src="js/install-modal.js"></script>

<!-- NEW -->
<script src="js/install-modal-v2.js"></script>
```

### Step 3: API Base URL Detection
The new modal automatically detects:
```javascript
API_BASE = `http://${window.location.hostname}:8001/api`
```

This works with:
- `localhost:3000` → backend: `localhost:8001`
- `172.23.96.1:3000` → backend: `172.23.96.1:8001`
- `example.com:3000` → backend: `example.com:8001`

### Step 4: Usage (No changes needed!)
Code calling the modal stays the same:
```javascript
window.InstallModal.open(agentId, agentName);
```

## Testing

### Test Copy-Paste Method:
```bash
# 1. Start servers
./start-servers.ps1

# 2. Navigate to http://localhost:3000
# 3. Click Install on any agent
# 4. Click Copy on the command
# 5. Open PowerShell
# 6. Paste and press Enter
# 7. Should see "Installation complete!"
```

### Test Download Method:
```bash
# 1. Start servers  
# 2. Navigate to http://localhost:3000
# 3. Click Install → switch to Download tab
# 4. Click Download
# 5. Check Downloads folder for .vbs file
# 6. Double-click the file
# 7. Should see success popup
```

### Test with Different Addresses:
```bash
# Get container IP
docker ps  # Find container ID
docker inspect <container_id> | grep IPAddress

# Test via IP
# http://172.23.96.1:3000 → should work
# Copy-paste command should use 172.23.96.1:8001
```

## PowerShell Script Execution Details

When user pastes and runs the copy-paste command:

```powershell
irm 'http://your-server:8001/api/agents/{agentId}/install-script' | iex
```

Breaking this down:
- `irm` = Invoke-RestMethod (Downloads the script)
- `http://your-server:8001/api/agents/{agentId}/install-script` = Gets the PS script from backend
- `|` = Pipe operator (passes script content to next command)
- `iex` = Invoke-Expression (Executes the downloaded script)

**The downloaded script:**
1. Creates `$env:USERPROFILE\.copilot\agents` directory
2. Creates `$env:USERPROFILE\.copilot\tools` directory  
3. Writes agent markdown content to `.agent.md` file
4. Shows "Installation complete!" message
5. Instructs user to restart VS Code

## Advantages Over Traditional Download

| Feature | Copy-Paste | Download |
|---------|-----------|----------|
| Steps | 5 | 7 |
| Files to manage | 0 | 1 |
| Manual double-click | ❌ No | ✅ Yes |
| Network required | During copy | During copy |
| Offline after download | ❌ No | ✅ Yes |
| Works with any server | ✅ Yes | ✅ Yes |
| User confusion risk | ❌ Low | ⚠️ Medium |

## Troubleshooting

**"Command not found" error:**
- Ensure PowerShell is open (cmd.exe won't work)
- Use PowerShell 5.0 or higher

**"Access Denied" error:**
- Make sure `.copilot` directory exists
- Run PowerShell as Administrator if needed

**"Agent not found" error:**
- Verify agent ID is correct
- Check backend is running: `curl http://localhost:8001/api/agents`

**Server address not updating:**
- Clear browser cache (Ctrl+Shift+Delete)
- Hard refresh (Ctrl+F5)
- Check that serve.py is running (not http.server)

## Future Enhancements

1. **One-Click VS Code Extension**
   - Listener for installation requests
   - Automatic agent detection
   - No terminal interaction needed

2. **Installation Status Tracking**
   - Real-time progress in UI
   - Error notifications
   - Installation history

3. **Batch Installation**
   - Select multiple agents
   - One command installs all
   - Progress bar for all

4. **Installation Verification**
   - Verify agent installed correctly
   - Check VS Code extensions folder
   - Suggest restart if needed

## See Also

- [STARTUP.md](../STARTUP.md) - Development server setup
- [API.md](../docs/API.md) - Full API documentation
- [DEVELOPMENT.md](../docs/DEVELOPMENT.md) - Development guide
