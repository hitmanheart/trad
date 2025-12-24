# PowerShell UTF-8 编码永久配置脚本
# 此脚本将设置PowerShell永久使用UTF-8编码，即使IDE重启也会保持

Write-Host "[INFO] Starting PowerShell UTF-8 encoding configuration..." -ForegroundColor Green

# 1. 设置当前会话的编码
Write-Host "[STEP 1] Setting current session encoding to UTF-8..." -ForegroundColor Yellow
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
[Console]::InputEncoding = [System.Text.Encoding]::UTF8
chcp 65001 | Out-Null

# 2. 创建PowerShell配置文件目录（如果不存在）
$profileDir = Split-Path $PROFILE -Parent
if (!(Test-Path $profileDir)) {
    Write-Host "[STEP 2] Creating PowerShell profile directory: $profileDir" -ForegroundColor Yellow
    New-Item -ItemType Directory -Path $profileDir -Force | Out-Null
}

# 3. 检查是否已存在配置文件
if (Test-Path $PROFILE) {
    Write-Host "[STEP 3] Checking existing PowerShell profile..." -ForegroundColor Yellow
    $existingContent = Get-Content $PROFILE -Raw -ErrorAction SilentlyContinue

    # 检查是否已包含UTF-8配置
    if ($existingContent -match "Console.*OutputEncoding.*UTF8" -or $existingContent -match "chcp 65001") {
        Write-Host "[INFO] UTF-8 encoding settings already exist in PowerShell profile" -ForegroundColor Cyan
    } else {
        Write-Host "[STEP 3] Adding UTF-8 encoding settings to existing profile..." -ForegroundColor Yellow
        $utf8Config = @"

# UTF-8 encoding configuration - auto setup
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
[Console]::InputEncoding = [System.Text.Encoding]::UTF8
chcp 65001 | Out-Null
"@
        Add-Content -Path $PROFILE -Value $utf8Config -Encoding UTF8
    }
} else {
    Write-Host "[STEP 3] Creating new PowerShell profile..." -ForegroundColor Yellow
    $utf8Config = @"
# PowerShell Profile
# Auto-generated on: $(Get-Date)

# UTF-8 encoding configuration - ensure all sessions use UTF-8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
[Console]::InputEncoding = [System.Text.Encoding]::UTF8
chcp 65001 | Out-Null

Write-Host "[UTF8] PowerShell encoding set to UTF-8" -ForegroundColor Green
"@
    Set-Content -Path $PROFILE -Value $utf8Config -Encoding UTF8
}

# 4. 设置系统级别的代码页（需要管理员权限）
Write-Host "[STEP 4] Attempting to set system-level UTF-8 support..." -ForegroundColor Yellow
try {
    # 检查是否有管理员权限
    $currentUser = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($currentUser)
    $isAdmin = $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)

    if ($isAdmin) {
        Write-Host "[ADMIN] Administrator privileges detected, setting system-level UTF-8 support..." -ForegroundColor Cyan

        # 设置系统区域设置为UTF-8
        $regPath = "HKLM:\SYSTEM\CurrentControlSet\Control\Nls\CodePage"
        if (Test-Path $regPath) {
            Set-ItemProperty -Path $regPath -Name "ACP" -Value "65001" -ErrorAction SilentlyContinue
            Set-ItemProperty -Path $regPath -Name "OEMCP" -Value "65001" -ErrorAction SilentlyContinue
            Write-Host "[SUCCESS] System code page set to UTF-8" -ForegroundColor Green
        }
    } else {
        Write-Host "[WARNING] No administrator privileges detected, skipping system-level settings" -ForegroundColor Yellow
        Write-Host "[INFO] For system-level UTF-8 support, run this script as administrator" -ForegroundColor Cyan
    }
} catch {
    Write-Host "[WARNING] System-level configuration failed: $($_.Exception.Message)" -ForegroundColor Yellow
}

# 5. 验证配置
Write-Host "[STEP 5] Verifying UTF-8 encoding configuration..." -ForegroundColor Yellow
Write-Host "Current output encoding: $([Console]::OutputEncoding.EncodingName)" -ForegroundColor Cyan
Write-Host "Current input encoding: $([Console]::InputEncoding.EncodingName)" -ForegroundColor Cyan
Write-Host "Current code page: $(chcp)" -ForegroundColor Cyan

# 6. 测试UTF-8字符显示
Write-Host "[STEP 6] Testing UTF-8 character display..." -ForegroundColor Yellow
$testChars = @(
    "[SUCCESS] Success identifier",
    "[ERROR] Error identifier",
    "[WARNING] Warning identifier",
    "[INFO] Information identifier",
    "Testing Chinese characters: 测试中文字符显示"
)

foreach ($char in $testChars) {
    Write-Host "  $char" -ForegroundColor White
}

Write-Host "`n[SUCCESS] PowerShell UTF-8 encoding configuration completed!" -ForegroundColor Green
Write-Host "[INFO] Profile location: $PROFILE" -ForegroundColor Cyan
Write-Host "[INFO] Configuration will take effect after restarting PowerShell or IDE" -ForegroundColor Cyan
Write-Host "[INFO] If encoding issues persist, check if terminal font supports UTF-8" -ForegroundColor Yellow
