param(
    [ValidateSet('usb', 'live')]
    [string]$Mode = 'usb',
    [string]$ApiOrigin = 'http://127.0.0.1:8000'
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$issues = @()

foreach ($command in @('node', 'npm')) {
    if (Get-Command $command -ErrorAction SilentlyContinue) {
        Write-Output "$command available"
    } else {
        $issues += "$command is missing from PATH"
    }
}

if (!(Test-Path -LiteralPath (Join-Path $projectRoot 'frontend/node_modules'))) {
    $issues += 'Frontend dependencies missing. Run npm ci inside frontend.'
}

if ($Mode -eq 'live') {
    $api = $null
    if (![Uri]::TryCreate($ApiOrigin, [UriKind]::Absolute, [ref]$api) -or
        $api.Scheme -notin @('http', 'https') -or $api.UserInfo -or
        $api.AbsolutePath -ne '/' -or $api.Query -or $api.Fragment) {
        throw 'ApiOrigin must be an HTTP(S) origin without credentials, path or query.'
    }
    try {
        $response = Invoke-WebRequest -Uri ($ApiOrigin.TrimEnd('/') + '/api/v1/ready') -TimeoutSec 5
        if ($response.StatusCode -eq 200) { Write-Output 'API and database readiness passed' }
        else { $issues += 'API readiness did not return HTTP 200' }
    } catch {
        $issues += 'API/database readiness failed. Start the configured API and PostgreSQL service.'
    }
    foreach ($setting in @('IOTSENSE_DEVICE_KEY', 'IOTSENSE_SERIAL_PORT', 'IOTSENSE_FIRMWARE_VERSION')) {
        if (![Environment]::GetEnvironmentVariable($setting)) {
            $issues += "$setting must be configured in the gateway terminal"
        }
    }
    Write-Output 'Serial owner for integrated live mode is the Python gateway.'
} else {
    $ports = @([System.IO.Ports.SerialPort]::GetPortNames())
    if ($ports.Count) { Write-Output ('Detected serial ports: ' + ($ports -join ', ')) }
    else { Write-Output 'No serial port detected. Browser USB readings need a connected device.' }
    Write-Output 'Serial owner for USB mode is the browser. Close other serial readers.'
}

if ($issues.Count) {
    $issues | ForEach-Object { Write-Output "CHECK REQUIRED: $_" }
    exit 1
}
Write-Output 'Software preflight passed. Sensor accuracy and serial ownership require separate verification.'
