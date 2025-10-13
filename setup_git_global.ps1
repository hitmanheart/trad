# Git全局安全配置脚本
# setup_git_global.ps1
# 一劳永逸解决Windows下Git编码问题

Write-Host "=== Git全局安全配置设置 ===" -ForegroundColor Green

Write-Host "`n检查当前全局配置..." -ForegroundColor Yellow
$current_config = @{
    "core.autocrlf" = git config --global core.autocrlf
    "core.safecrlf" = git config --global core.safecrlf
    "core.quotepath" = git config --global core.quotepath
    "i18n.commitencoding" = git config --global i18n.commitencoding
    "i18n.logoutputencoding" = git config --global i18n.logoutputencoding
}

Write-Host "当前配置:" -ForegroundColor Cyan
foreach ($key in $current_config.Keys) {
    $value = $current_config[$key]
    if ([string]::IsNullOrEmpty($value)) { $value = "(未设置)" }
    Write-Host "  $key = $value"
}

Write-Host "`n设置安全的全局配置..." -ForegroundColor Yellow

# 设置核心配置
git config --global core.autocrlf false
git config --global core.safecrlf false
git config --global core.quotepath false

# 设置编码配置
git config --global i18n.commitencoding utf-8
git config --global i18n.logoutputencoding utf-8

# 额外的安全配置
git config --global core.filemode false  # Windows下禁用文件权限检查
git config --global core.ignorecase true # Windows下忽略大小写

Write-Host "`n验证新配置..." -ForegroundColor Yellow
$new_config = @{
    "core.autocrlf" = git config --global core.autocrlf
    "core.safecrlf" = git config --global core.safecrlf
    "core.quotepath" = git config --global core.quotepath
    "core.filemode" = git config --global core.filemode
    "core.ignorecase" = git config --global core.ignorecase
    "i18n.commitencoding" = git config --global i18n.commitencoding
    "i18n.logoutputencoding" = git config --global i18n.logoutputencoding
}

Write-Host "新配置:" -ForegroundColor Green
foreach ($key in $new_config.Keys) {
    $value = $new_config[$key]
    Write-Host "  $key = $value"
}

Write-Host "`n🎉 Git全局配置已优化！" -ForegroundColor Green
Write-Host "这些设置将应用到所有新的Git仓库" -ForegroundColor Cyan
Write-Host "现有仓库如需应用，请在仓库目录下运行相同的本地配置命令" -ForegroundColor Yellow

# 提供本地配置命令
Write-Host "`n对于现有仓库，可运行以下命令应用本地配置:" -ForegroundColor Yellow
Write-Host "git config core.autocrlf false" -ForegroundColor Gray
Write-Host "git config core.safecrlf false" -ForegroundColor Gray
Write-Host "git config core.quotepath false" -ForegroundColor Gray
Write-Host "git config i18n.commitencoding utf-8" -ForegroundColor Gray
Write-Host "git config i18n.logoutputencoding utf-8" -ForegroundColor Gray

Write-Host "`n✅ 配置完成！Windows下的Git编码隐患已一劳永逸解决。" -ForegroundColor Green