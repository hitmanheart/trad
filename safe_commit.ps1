# Windows下安全的Git提交脚本
# safe_commit.ps1

Write-Host "=== Git 安全提交检查 ===" -ForegroundColor Green

# 1. 检查Git配置
Write-Host "
1. 检查Git编码配置..." -ForegroundColor Yellow
git config core.autocrlf
git config core.safecrlf  
git config core.quotepath
git config i18n.commitencoding
git config i18n.logoutputencoding

# 2. 设置安全的Git配置
Write-Host "
2. 设置安全的Git配置..." -ForegroundColor Yellow
git config core.autocrlf false
git config core.safecrlf false
git config core.quotepath false
git config i18n.commitencoding utf-8
git config i18n.logoutputencoding utf-8

Write-Host " Git配置已优化" -ForegroundColor Green

# 3. 检查待提交文件的编码
Write-Host "
3. 检查待提交文件编码..." -ForegroundColor Yellow
$files = git diff --cached --name-only --diff-filter=AM | Where-Object { $_ -match '\.py$' }

if ($files) {
    foreach ($file in $files) {
        Write-Host "检查文件: $file" -ForegroundColor Cyan
        python scripts/check_encoding_clean.py $file
        if ($LASTEXITCODE -ne 0) {
            Write-Host " 文件编码检查失败: $file" -ForegroundColor Red
            exit 1
        }
    }
    Write-Host " 所有文件编码检查通过" -ForegroundColor Green
} else {
    Write-Host "ℹ 没有Python文件需要检查" -ForegroundColor Blue
}

# 4. 验证暂存区内容
Write-Host "
4. 验证暂存区内容..." -ForegroundColor Yellow
$staged_files = git diff --cached --name-only
if ($staged_files) {
    Write-Host "暂存区文件:" -ForegroundColor Cyan
    $staged_files | ForEach-Object { Write-Host "  $_" }
    
    # 检查是否有中文内容的文件
    foreach ($file in $staged_files) {
        if ($file -match '\.py$') {
            $diff = git diff --cached $file
            if ($diff -match '[^\x00-\x7F]') {
                Write-Host "  文件包含非ASCII字符: $file" -ForegroundColor Yellow
                Write-Host "建议手动验证暂存区内容是否正确" -ForegroundColor Yellow
            }
        }
    }
} else {
    Write-Host " 暂存区为空，没有文件可提交" -ForegroundColor Red
    exit 1
}

Write-Host "
 所有检查通过，可以安全提交！" -ForegroundColor Green
Write-Host "执行提交命令: git commit -m "你的提交信息"" -ForegroundColor Cyan
