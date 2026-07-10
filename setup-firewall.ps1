# ============================================================================
# AgentsStore Firewall Configuration - Option 3 (Subnet Restricted Access)
# Allows only your corporate subnet (10.221.26.0/23) to access the services
# Run as Administrator
# ============================================================================

# Check if running as Administrator
$isAdmin = ([Security.Principal.WindowsPrincipal] [Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole] "Administrator")
if (-not $isAdmin) {
    Write-Host "❌ ERROR: This script must be run as Administrator!" -ForegroundColor Red
    Write-Host "   Right-click PowerShell and select 'Run as Administrator'" -ForegroundColor Yellow
    exit 1
}

Write-Host "🛡️  Configuring Windows Firewall for AgentsStore" -ForegroundColor Cyan
Write-Host "=================================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "This will:"
Write-Host "  ✅ Allow access from your subnet only: 10.221.26.0/23"
Write-Host "  ✅ Frontend (port 3000) - corporate network only"
Write-Host "  ✅ Backend (port 8001) - corporate network only"
Write-Host ""
$proceed = Read-Host "Proceed? (yes/no)"
if ($proceed -ne "yes") {
    Write-Host "Cancelled." -ForegroundColor Yellow
    exit 0
}

Write-Host ""
Write-Host "⏳ Configuring firewall rules..." -ForegroundColor Cyan

# Frontend Rule - Allow from subnet
Write-Host "  • Creating Frontend rule (port 3000)..." -ForegroundColor Gray
$feRule = Get-NetFirewallRule -DisplayName "AgentsStore Frontend" -ErrorAction SilentlyContinue
if ($feRule) {
    Remove-NetFirewallRule -DisplayName "AgentsStore Frontend" -Force
}
New-NetFirewallRule -DisplayName "AgentsStore Frontend" `
    -Direction Inbound -LocalPort 3000 -Protocol TCP `
    -RemoteAddress "10.221.26.0/23" -Action Allow `
    -Description "Allow AgentsStore Frontend from corporate subnet only" | Out-Null

# Backend Rule - Allow from subnet
Write-Host "  • Creating Backend rule (port 8001)..." -ForegroundColor Gray
$beRule = Get-NetFirewallRule -DisplayName "AgentsStore Backend" -ErrorAction SilentlyContinue
if ($beRule) {
    Remove-NetFirewallRule -DisplayName "AgentsStore Backend" -Force
}
New-NetFirewallRule -DisplayName "AgentsStore Backend" `
    -Direction Inbound -LocalPort 8001 -Protocol TCP `
    -RemoteAddress "10.221.26.0/23" -Action Allow `
    -Description "Allow AgentsStore Backend from corporate subnet only" | Out-Null

# Block Rule - Deny everything else (optional but recommended)
Write-Host "  • Creating block rules (deny all other access)..." -ForegroundColor Gray
$blockFeRule = Get-NetFirewallRule -DisplayName "Block AgentsStore Frontend" -ErrorAction SilentlyContinue
if ($blockFeRule) {
    Remove-NetFirewallRule -DisplayName "Block AgentsStore Frontend" -Force
}
New-NetFirewallRule -DisplayName "Block AgentsStore Frontend" `
    -Direction Inbound -LocalPort 3000 -Protocol TCP `
    -Action Block `
    -Description "Block all non-subnet access to AgentsStore Frontend" | Out-Null

$blockBeRule = Get-NetFirewallRule -DisplayName "Block AgentsStore Backend" -ErrorAction SilentlyContinue
if ($blockBeRule) {
    Remove-NetFirewallRule -DisplayName "Block AgentsStore Backend" -Force
}
New-NetFirewallRule -DisplayName "Block AgentsStore Backend" `
    -Direction Inbound -LocalPort 8001 -Protocol TCP `
    -Action Block `
    -Description "Block all non-subnet access to AgentsStore Backend" | Out-Null

Write-Host ""
Write-Host "✅ Firewall Configuration Complete!" -ForegroundColor Green
Write-Host "=================================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "Access Rules:" -ForegroundColor Cyan
Write-Host "  ✅ Frontend (port 3000):  10.221.26.0/23 ALLOWED (others BLOCKED)" -ForegroundColor Green
Write-Host "  ✅ Backend (port 8001):   10.221.26.0/23 ALLOWED (others BLOCKED)" -ForegroundColor Green
Write-Host ""
Write-Host "You can now start the servers with:" -ForegroundColor Yellow
Write-Host "  .\start-servers.ps1" -ForegroundColor Cyan
Write-Host ""
Write-Host "To verify rules, run:" -ForegroundColor Yellow
Write-Host "  Get-NetFirewallRule -DisplayName 'AgentsStore*' | Format-Table DisplayName, Action" -ForegroundColor Cyan
Write-Host ""
