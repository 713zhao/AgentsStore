# AgentsStore Security Setup - Option 3

## Quick Setup (Subnet Restricted Access)

### Step 1: Run Firewall Setup Script as Administrator

```powershell
# 1. Right-click PowerShell 
# 2. Select "Run as Administrator"
# 3. Navigate to project directory
cd C:\Projects\AgentsStore

# 4. Run the firewall setup script
.\setup-firewall.ps1

# 5. Type 'yes' when prompted
```

### Step 2: Verify Firewall Rules

```powershell
Get-NetFirewallRule -DisplayName "AgentsStore*" | Format-Table DisplayName, Action
```

**Expected output:**
```
DisplayName                      Action
-----------                      ------
AgentsStore Frontend             Allow
AgentsStore Backend              Allow
Block AgentsStore Frontend       Block
Block AgentsStore Backend        Block
```

### Step 3: Start the Servers

Once rules are configured, start the servers:

```powershell
.\start-servers.ps1
```

---

## What This Does (Option 3)

✅ **Frontend (port 3000)** - Accessible only from `10.221.26.0/23` subnet
✅ **Backend (port 8001)** - Accessible only from `10.221.26.0/23` subnet
✅ **Block all other access** - Requests from outside subnet are blocked by firewall

---

## Access After Setup

| From | Access |
|------|--------|
| Your PC (10.221.26.57) | ✅ YES |
| Your Subnet (10.221.26.x) | ✅ YES |
| Other Subnets | ❌ NO (firewall blocks) |
| Internet/External | ❌ NO (firewall blocks) |

---

## Manual Firewall Rules (If Script Fails)

Run these commands in Administrator PowerShell:

```powershell
# Frontend - Allow from subnet
New-NetFirewallRule -DisplayName "AgentsStore Frontend" `
  -Direction Inbound -LocalPort 3000 -Protocol TCP `
  -RemoteAddress "10.221.26.0/23" -Action Allow

# Backend - Allow from subnet  
New-NetFirewallRule -DisplayName "AgentsStore Backend" `
  -Direction Inbound -LocalPort 8001 -Protocol TCP `
  -RemoteAddress "10.221.26.0/23" -Action Allow

# Block Frontend - Deny all others
New-NetFirewallRule -DisplayName "Block AgentsStore Frontend" `
  -Direction Inbound -LocalPort 3000 -Protocol TCP `
  -Action Block

# Block Backend - Deny all others
New-NetFirewallRule -DisplayName "Block AgentsStore Backend" `
  -Direction Inbound -LocalPort 8001 -Protocol TCP `
  -Action Block
```

---

## Remove Rules (If Needed)

```powershell
Get-NetFirewallRule -DisplayName "AgentsStore*" | Remove-NetFirewallRule -Confirm:$false
```

---

## Notes

- **Servers still bind to `0.0.0.0`** - Firewall handles the restriction
- **Corporate subnet only** - 10.221.26.0/23 is your network segment
- **Defense in depth** - Block rules ensure explicit denial
- **No impact on localhost** - You can always access from this PC
