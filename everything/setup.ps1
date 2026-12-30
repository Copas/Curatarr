# Sets up everything on Windows: Jellyfin, Sonarr, Radarr, SABnzbd and Curatarr.
# Needs Docker Desktop, running. Asks where to keep your films and shows, then
# starts it all. Run it again to change the answer; nothing is deleted.
# How to use it: docs/EVERYTHING.md
param(
    [string]$Folder = (Join-Path $env:USERPROFILE 'Curatarr'),
    [string]$Media,          # answers the question without asking it
    [switch]$OnlyWrite       # write the settings, start nothing
)
$ErrorActionPreference = 'Stop'
$source = 'https://raw.githubusercontent.com/Copas/Curatarr/main/everything/compose.yaml'

function Quoted([string]$text) {
    # Single quotes keep a $ in a password as it is.
    "'" + $text.Replace("'", "\'") + "'"
}

if (-not $OnlyWrite) {
    $running = $false
    # Docker's warnings aren't failures: Windows PowerShell would stop at one.
    $ErrorActionPreference = 'Continue'
    try { docker info *> $null; $running = ($LASTEXITCODE -eq 0) } catch { }
    $ErrorActionPreference = 'Stop'
    if (-not $running) {
        Write-Host "Docker Desktop isn't running." -ForegroundColor Yellow
        Write-Host 'Install it from https://www.docker.com/products/docker-desktop, start it,'
        Write-Host "wait until it says Engine running, and run this again."
        exit 1
    }
}

New-Item -ItemType Directory -Force -Path $Folder | Out-Null
$settings = Join-Path $Folder '.env'

if (-not $Media) {
    Write-Host ''
    Write-Host 'Where should films and shows be kept? They need a lot of room.'
    Write-Host ''
    [System.IO.DriveInfo]::GetDrives() |
        Where-Object { $_.IsReady -and $_.DriveType -in 'Fixed', 'Removable' } |
        ForEach-Object { Write-Host ('  {0}  {1:N0} GB free' -f $_.Name, ($_.AvailableFreeSpace / 1GB)) }
    Write-Host ''
    Write-Host 'Type a folder, such as D:\Media, or a network folder, such as \\nas\media.'
    $Media = Read-Host 'Folder'
}
$Media = $Media.Trim().Trim('"').TrimEnd('\', '/')
# A letter such as Z: can stand for a network folder, which Docker can't see
# by its letter: use the folder's own address.
if ($Media -match '^([A-Za-z]):' -and $env:OS -eq 'Windows_NT') {
    $mapped = Get-CimInstance Win32_LogicalDisk -Filter "DeviceID='$($Matches[1]):'" -ErrorAction SilentlyContinue
    if ($mapped -and $mapped.DriveType -eq 4) {
        $Media = $mapped.ProviderName.TrimEnd('\') + $Media.Substring(2)
    }
}
if ($Media -match '^[A-Za-z]:$') { $Media = "$Media\Media" }   # a whole drive: use a folder on it

$lines = @()
if ($Media -match '^(\\\\|//)[^\\/]+[\\/][^\\/]+') {
    $user = $env:SHARE_USER
    $password = $env:SHARE_PASSWORD
    if (-not $user) {
        Write-Host ''
        Write-Host 'The name and password that open this network folder. They are kept in'
        Write-Host "$settings on this computer."
        $user = Read-Host 'Name'
        $secret = Read-Host 'Password' -AsSecureString
        $password = [System.Net.NetworkCredential]::new('', $secret).Password
    }
    # Docker often can't find a network drive by its name, only by its number.
    $server = $Media.TrimStart('\', '/').Split('\/'.ToCharArray())[0]
    try {
        $number = [System.Net.Dns]::GetHostAddresses($server) |
            Where-Object { $_.AddressFamily -eq 'InterNetwork' } | Select-Object -First 1
        if ($number) { $Media = '//' + $number + $Media.TrimStart('\', '/').Substring($server.Length) }
    }
    catch { }
    if ("$user$password".Contains(',')) {
        Write-Host "A name or password with a comma can't be used here. Change it on the network drive first." -ForegroundColor Yellow
        exit 1
    }
    $lines += 'MEDIA=share'
    $lines += 'SHARE=' + (Quoted $Media.Replace('\', '/'))
    $lines += 'SHARE_USER=' + (Quoted $user)
    $lines += 'SHARE_PASSWORD=' + (Quoted $password)
}
elseif ($Media -match '^[A-Za-z]:[\\/]') {
    if (-not $OnlyWrite) { New-Item -ItemType Directory -Force -Path $Media | Out-Null }
    $lines += 'MEDIA=' + (Quoted $Media.Replace('\', '/'))
}
else {
    Write-Host "That isn't a whole address. It should look like D:\Media or \\nas\media." -ForegroundColor Yellow
    exit 1
}

# The time zone, in the way the apps name it.
$zone = ''
try {
    $id = [System.TimeZoneInfo]::Local.Id
    if ($id -match '/') { $zone = $id }
    else { [void][System.TimeZoneInfo]::TryConvertWindowsIdToIanaId($id, [ref]$zone) }
}
catch { }   # Windows PowerShell 5 can't tell
if (-not $zone) {
    $zone = @{
        'Eastern Standard Time'  = 'America/New_York'
        'Central Standard Time'  = 'America/Chicago'
        'Mountain Standard Time' = 'America/Denver'
        'Pacific Standard Time'  = 'America/Los_Angeles'
        'GMT Standard Time'      = 'Europe/London'
        'W. Europe Standard Time' = 'Europe/Berlin'
        'Romance Standard Time'  = 'Europe/Paris'
    }[[System.TimeZoneInfo]::Local.Id]
}
if ($zone) { $lines += "TZ=$zone" }

# Anything else in there was added by hand: keep it.
if (Test-Path $settings) {
    $ours = 'MEDIA|SHARE|SHARE_USER|SHARE_PASSWORD'
    if ($zone) { $ours += '|TZ' }
    $lines += @([System.IO.File]::ReadAllLines($settings) | Where-Object { $_.Trim() -and $_ -notmatch "^\s*($ours)\s*=" })
}

# Without the mark Windows PowerShell would put at the start of the file.
[System.IO.File]::WriteAllLines($settings, [string[]]$lines)
Write-Host "Saved your answers in $settings"
if ($OnlyWrite) { exit 0 }

Set-Location $Folder
[Net.ServicePointManager]::SecurityProtocol = 'Tls12'
Invoke-WebRequest -UseBasicParsing $source -OutFile (Join-Path $Folder 'compose.yaml')

# A network folder remembers its first address and password until it's made
# again. Only that note is removed: what's in the folder isn't touched.
$ErrorActionPreference = 'Continue'
docker compose down
docker volume rm curatarr-everything_share *> $null

Write-Host ''
Write-Host 'Fetching and starting everything. The first time takes a while.'
docker compose up -d --build
if ($LASTEXITCODE -ne 0) {
    Write-Host ''
    Write-Host "It didn't start. The lines above say why." -ForegroundColor Yellow
    Write-Host 'With a network folder it is usually its address, name or password: run this again to change them.'
    exit 1
}
$port = 8787
Write-Host ''
Write-Host "Ready. Curatarr opens at http://localhost:$port"
Start-Process "http://localhost:$port"
