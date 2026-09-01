# 文件路径：tools/windows/ai_trading_user_environment.ps1
# 文件名：ai_trading_user_environment.ps1
# 文件职责：为 AI SYSTEM runner 只读解析来源用户环境，并在未登录冷启动时临时挂载后立即卸载用户 hive。

function Get-AiTradingUserEnvironmentValue {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][string]$Name,
        [AllowEmptyString()][string]$UserSid = "",
        [AllowEmptyString()][string]$UserProfilePath = ""
    )

    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    if (-not $identity.IsSystem) {
        foreach ($scope in @("Process", "User")) {
            $value = [Environment]::GetEnvironmentVariable($Name, $scope)
            if (-not [string]::IsNullOrWhiteSpace($value)) {
                return $value
            }
        }
        throw "ai_trading_user_environment_value_missing"
    }

    if (-not $UserSid) {
        throw "ai_trading_user_environment_sid_missing"
    }
    if (-not $UserProfilePath) {
        throw "ai_trading_user_environment_profile_missing"
    }

    $environmentPath = "Registry::HKEY_USERS\$UserSid\Environment"
    $temporaryHiveName = ""
    $temporaryHiveLoaded = $false
    $reg = Join-Path $env:SystemRoot "System32\reg.exe"
    try {
        if (-not (Test-Path -LiteralPath $environmentPath)) {
            $hivePath = Join-Path $UserProfilePath "NTUSER.DAT"
            if (-not (Test-Path -LiteralPath $hivePath -PathType Leaf)) {
                throw "ai_trading_user_environment_hive_missing"
            }
            $temporaryHiveName = "trad_ai_env_$PID`_$([Guid]::NewGuid().ToString('N'))"
            & $reg load "HKU\$temporaryHiveName" $hivePath *> $null
            if ($LASTEXITCODE -ne 0) {
                throw "ai_trading_user_environment_hive_load_failed"
            }
            $temporaryHiveLoaded = $true
            $environmentPath = "Registry::HKEY_USERS\$temporaryHiveName\Environment"
        }

        $properties = Get-ItemProperty -LiteralPath $environmentPath -ErrorAction Stop
        $property = $properties.PSObject.Properties[$Name]
        if ($null -eq $property -or [string]::IsNullOrWhiteSpace([string]$property.Value)) {
            throw "ai_trading_user_environment_value_missing"
        }
        $resolvedValue = [string]$property.Value
    } finally {
        if ($temporaryHiveLoaded) {
            & $reg unload "HKU\$temporaryHiveName" *> $null
            if ($LASTEXITCODE -ne 0) {
                Start-Sleep -Milliseconds 100
                & $reg unload "HKU\$temporaryHiveName" *> $null
            }
            if ($LASTEXITCODE -ne 0) {
                throw "ai_trading_user_environment_hive_unload_failed"
            }
        }
    }

    return $resolvedValue
}
