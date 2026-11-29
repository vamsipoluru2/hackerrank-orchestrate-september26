# Run interactively from PowerShell. Saved credentials use Windows-user encryption.
[CmdletBinding()]
param([switch]$Configure, [switch]$ConfigureMail)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'LocalAuthSettings.ps1')
$settingsPath = Join-Path $PSScriptRoot '.local/auth-settings.clixml'
$authVariableNames = @('GMAIL_USERNAME', 'GMAIL_APP_PASSWORD', 'GOOGLE_CLIENT_ID', 'GOOGLE_CLIENT_SECRET')
$settingSources = @{}
$variableNames = @(
    'GMAIL_USERNAME', 'GMAIL_APP_PASSWORD', 'GOOGLE_CLIENT_ID', 'GOOGLE_CLIENT_SECRET',
    'APP_FRONTEND_URL', 'GOOGLE_REDIRECT_URI', 'SERVER_PORT',
    'SPRING_DATASOURCE_URL', 'SPRING_DATASOURCE_USERNAME', 'SPRING_DATASOURCE_PASSWORD'
)
$previousValues = @{}
foreach ($name in $variableNames) {
    $previousValues[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
}

function Read-RequiredSetting([string]$Name, [string]$Prompt, [switch]$Secret) {
    if (-not [string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($Name, 'Process'))) {
        if (-not $settingSources.ContainsKey($Name)) { $settingSources[$Name] = 'inherited process environment' }
        return
    }
    if ($Secret) {
        $secureValue = Read-Host $Prompt -AsSecureString
        try {
            $value = [Net.NetworkCredential]::new('', $secureValue).Password
        } finally {
            $secureValue.Dispose()
        }
    } else {
        $value = Read-Host $Prompt
    }
    if ([string]::IsNullOrWhiteSpace($value)) {
        throw "$Name is required. No backend was started."
    }
    [Environment]::SetEnvironmentVariable($Name, $value, 'Process')
    $settingSources[$Name] = 'local interactive prompt'
}

Push-Location $PSScriptRoot
try {
    if (Get-NetTCPConnection -State Listen -LocalPort 8080 -ErrorAction SilentlyContinue) {
        throw 'Port 8080 is already in use. Stop the existing backend in its terminal with Ctrl+C, then retry.'
    }

    # Resolve existing Compose settings privately; do not print the JSON or passwords.
    $composeJson = & docker compose -f ../compose.yaml -f ../compose.local.yaml config --format json
    if ($LASTEXITCODE -ne 0) { throw 'Could not read the local Compose configuration.' }
    $database = ($composeJson | ConvertFrom-Json).services.db
    $publishedPort = @($database.ports | Where-Object { $_.target -eq 5432 -and $_.host_ip -eq '127.0.0.1' })
    if ($publishedPort.Count -ne 1) { throw 'Expected one loopback PostgreSQL port in compose.local.yaml.' }
    $env:SPRING_DATASOURCE_URL = "jdbc:postgresql://127.0.0.1:$($publishedPort[0].published)/$($database.environment.POSTGRES_DB)"
    $env:SPRING_DATASOURCE_USERNAME = $database.environment.POSTGRES_USER
    $env:SPRING_DATASOURCE_PASSWORD = $database.environment.POSTGRES_PASSWORD

    if ($env:SPRING_PROFILES_ACTIVE -eq 'local-preview') {
        Write-Host 'Starting the loopback backend with password-only preview sign-in.'
        & .\mvnw.cmd spring-boot:run
        if ($LASTEXITCODE -ne 0) { throw 'Preview backend stopped with an error. Check the startup output.' }
        return
    }

    if ($Configure) {
        foreach ($name in $authVariableNames) { [Environment]::SetEnvironmentVariable($name, $null, 'Process') }
    } else {
        $savedSettings = Read-LocalAuthSettings $settingsPath
        foreach ($name in $authVariableNames) {
            if ([string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($name, 'Process')) -and $savedSettings.ContainsKey($name)) {
                [Environment]::SetEnvironmentVariable($name, $savedSettings[$name], 'Process')
                $settingSources[$name] = 'encrypted local settings'
            }
        }
        if ($ConfigureMail) {
            foreach ($name in @('GMAIL_USERNAME', 'GMAIL_APP_PASSWORD')) {
                [Environment]::SetEnvironmentVariable($name, $null, 'Process')
                $settingSources.Remove($name)
            }
        }
    }
    Write-Host 'Developer setup: these settings send application email and enable Google login.'
    Write-Host 'Website users will only enter their own email, password, and emailed code.'
    Write-Host 'Missing settings are prompted once and saved encrypted for your Windows user. Secret inputs are hidden.'
    Read-RequiredSetting 'GMAIL_USERNAME' 'Gmail sender address'
    Read-RequiredSetting 'GMAIL_APP_PASSWORD' 'Gmail app password (not your normal password)' -Secret
    # Google displays app passwords in groups separated by spaces.
    $env:GMAIL_APP_PASSWORD = $env:GMAIL_APP_PASSWORD -replace '\s', ''
    if ($env:GMAIL_APP_PASSWORD.Length -ne 16) {
        throw 'Gmail needs a 16-character Google-generated app password, not a normal password or OAuth secret. Run .\start-local.ps1 -ConfigureMail to correct the saved sender settings.'
    }
    Read-RequiredSetting 'GOOGLE_CLIENT_ID' 'Google OAuth Web application client ID'
    Read-RequiredSetting 'GOOGLE_CLIENT_SECRET' 'Google OAuth client secret' -Secret

    $settings = @{}
    foreach ($name in $authVariableNames) { $settings[$name] = [Environment]::GetEnvironmentVariable($name, 'Process') }
    Save-LocalAuthSettings $settingsPath $settings
    Write-Host 'Local auth settings saved with Windows encryption. Use -ConfigureMail for Gmail or -Configure for all settings.'
    foreach ($name in @('GMAIL_USERNAME', 'GMAIL_APP_PASSWORD')) {
        # Presence/source only: never output addresses, passwords or secret fragments.
        Write-Host "${name}: present (source: $($settingSources[$name]))"
    }

    $env:APP_FRONTEND_URL = 'http://127.0.0.1:5173'
    $env:GOOGLE_REDIRECT_URI = 'http://127.0.0.1:5173/api/login/oauth2/code/google'
    $env:SERVER_PORT = '8080'
    Write-Host 'Starting backend with Gmail and Google settings. Open http://127.0.0.1:5173 after startup.'
    & .\mvnw.cmd spring-boot:run
    if ($LASTEXITCODE -ne 0) { throw 'Backend stopped with an error. Check the startup output.' }
} finally {
    foreach ($name in $variableNames) {
        [Environment]::SetEnvironmentVariable($name, $previousValues[$name], 'Process')
    }
    Pop-Location
}
