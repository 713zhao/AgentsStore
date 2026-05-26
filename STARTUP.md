# 🚀 AgentsStore Development Startup

## Quick Start

### Option 1: PowerShell (Recommended)
```powershell
cd c:\Projects\AgentsStore
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\start-servers.ps1
```

### Option 2: Batch File
```
c:\Projects\AgentsStore\start-servers.bat
```

### Option 3: Manual (Terminal 1 - Backend)
```powershell
cd c:\Projects\AgentsStore
.venv\Scripts\python -m uvicorn backend.src.main:app --host 0.0.0.0 --port 8001
```

### Option 3: Manual (Terminal 2 - Frontend)
```powershell
cd c:\Projects\AgentsStore\frontend
C:\Projects\AgentsStore\.venv\Scripts\python serve.py 3000
```

## URLs
- **Frontend**: http://localhost:3000 (or http://<your-ip>:3000)
- **Backend API**: http://localhost:8001 (or http://<your-ip>:8001)
- **API Documentation**: http://localhost:8001/docs (or http://<your-ip>:8001/docs)

## Test Account
- **Username**: `jianbo.zhao`
- **Password**: `password123`

## Troubleshooting

### Login Error (501 Unsupported Method)
1. Check browser console (F12) for the actual POST URL
2. Make sure backend is running on port 8001
3. Make sure frontend is running on port 3000
4. Hard refresh frontend (Ctrl+Shift+R)

### Agents Not Loading
1. Check browser console for API errors
2. Verify `/api/agents` responds with JSON at http://localhost:8001/api/agents?limit=5
3. Look for CORS errors in console

### Port Already in Use
```powershell
# Kill existing Python processes
Get-Process -Name python -ErrorAction SilentlyContinue | Stop-Process -Force
```

### Accessing via IP Address
The servers are now configured to listen on all network interfaces (`0.0.0.0`). You can access:
- Frontend: http://<your-machine-ip>:3000
- Backend API: http://<your-machine-ip>:8001
- The frontend will automatically detect the IP and connect to the correct backend port

## Agent Installation Methods

We now support **two installation methods** for agents:

### Method 1: Copy-Paste Command (Recommended) ⭐ **NEW**
The fastest way - copy a one-liner command and paste it into PowerShell. No downloads needed!

**Steps:**
1. Click "Install" on any agent
2. Click "Copy" button on the command
3. Open PowerShell (Win+R → "powershell")
4. Paste (Ctrl+V) and press Enter
5. Wait for "Installation complete!"
6. Restart VS Code

**Example Command:**
```powershell
irm 'http://localhost:8001/api/agents/{agentId}/install-script' | iex
```

**Advantages:**
- No file downloads
- No file manager navigation
- No double-clicking required
- One copy-paste operation
- Automatic script generation

### Method 2: Download Script ⬇️
Download a `.vbs` file and double-click to install. Good for offline installations.

**Steps:**
1. Click "Install" on any agent
2. Switch to "Download Script" tab
3. Click "Download"
4. Double-click the downloaded `.vbs` file
5. Click OK on success popup
6. Restart VS Code

**When to use:**
- Offline installation (download once, install later)
- Users who prefer clicking files
- Troubleshooting installation issues

### API Endpoints

New endpoints for automatic installation:

- **GET `/api/agents/{agent_id}/install-command`** 
  - Returns the PowerShell one-liner command
  - Format: `irm 'http://....:8001/api/agents/{id}/install-script' | iex`

- **GET `/api/agents/{agent_id}/install-script`**
  - Returns PowerShell script (for piping to `iex`)
  - Creates agent directories and installs agent
  - No authentication required
  - Works with `| iex` pipeline

### Testing Installation Methods

**Via localhost:**
```bash
http://localhost:3000
```

**Via IP address:**
```bash
# Get your machine IP (Windows)
ipconfig  # Look for IPv4 Address

# Access via IP
http://<your-ip>:3000
```

**Verify backend endpoints:**
```bash
# Test command endpoint
curl http://localhost:8001/api/agents/{agent_id}/install-command

# Should return: irm 'http://localhost:8001/api/agents/{id}/install-script' | iex
```

For full details, see [INSTALLATION_METHODS.md](INSTALLATION_METHODS.md).
