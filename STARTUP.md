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
