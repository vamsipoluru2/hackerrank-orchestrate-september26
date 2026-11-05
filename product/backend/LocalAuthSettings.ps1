# Windows DPAPI protects every saved value for the current Windows user/machine.
function Save-LocalAuthSettings([string]$Path, [hashtable]$Settings) {
    if ($env:OS -ne 'Windows_NT') { throw 'Encrypted local auth settings require Windows.' }
    $encrypted = @{}
    try {
        foreach ($name in $Settings.Keys) {
            $encrypted[$name] = ConvertTo-SecureString $Settings[$name] -AsPlainText -Force
        }
        $null = New-Item -ItemType Directory -Path (Split-Path -Parent $Path) -Force
        $encrypted | Export-Clixml -LiteralPath $Path -Encoding UTF8 -Force
    } finally {
        foreach ($value in $encrypted.Values) { $value.Dispose() }
    }
}

function Read-LocalAuthSettings([string]$Path) {
    $settings = @{}
    if (-not (Test-Path -LiteralPath $Path)) { return $settings }
    try {
        $encrypted = Import-Clixml -LiteralPath $Path
        if ($encrypted -isnot [System.Collections.IDictionary]) { throw 'Invalid settings format.' }
        foreach ($name in $encrypted.Keys) {
            if ($encrypted[$name] -isnot [Security.SecureString]) { throw 'Expected encrypted settings.' }
            $settings[$name] = [Net.NetworkCredential]::new('', $encrypted[$name]).Password
            $encrypted[$name].Dispose()
        }
    } catch {
        # Never surface imported file contents or decryption internals.
        throw 'Cannot read encrypted local auth settings. Run .\start-local.ps1 -Configure to replace them.'
    }
    return $settings
}
