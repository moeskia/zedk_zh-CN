param(
    [string]$QemuPath,
    [string]$OvmfDirectory,
    [switch]$OemForms,
    [string]$BiosPath
)
$ErrorActionPreference = 'Stop'
$work = $null
$process = $null
try {
    $source = $PSScriptRoot
    if (-not (Test-Path -LiteralPath (Join-Path $source 'ZedkLauncher.efi'))) {
        $source = Join-Path (Split-Path $PSScriptRoot -Parent) 'target/suite'
    }
    if ($BiosPath -and -not $OemForms) { throw '-BiosPath 仅用于 -OemForms。' }
    $manifest = Join-Path $source 'SHA256SUMS.txt'
    if (-not (Test-Path -LiteralPath $manifest)) { throw '请先构建完整套件，缺少 target/suite/SHA256SUMS.txt。' }
    $source = (Resolve-Path -LiteralPath $source).Path
    $sourcePrefix = $source.TrimEnd([IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar) + [IO.Path]::DirectorySeparatorChar
    foreach ($line in Get-Content -LiteralPath $manifest) {
        if ($line -notmatch '^([0-9a-fA-F]{64})  (.+)$') { throw 'SHA256SUMS.txt 格式错误。' }
        $expected = $Matches[1]
        $relative = $Matches[2]
        $path = [IO.Path]::GetFullPath((Join-Path $source $relative))
        if (-not $path.StartsWith($sourcePrefix, [StringComparison]::OrdinalIgnoreCase)) { throw '哈希清单包含越界路径。' }
        if (-not (Test-Path -LiteralPath $path -PathType Leaf) -or (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -ne $expected) { throw "文件缺失或 SHA-256 不符：$relative" }
    }
    foreach ($name in @('ZedkLauncher.efi', 'UiApp.efi', 'DisplayEngine.efi', 'SetupBrowser.efi', 'Shell.efi', 'EFI/BOOT/BOOTX64.EFI')) {
        if (-not (Test-Path -LiteralPath (Join-Path $source $name))) { throw "套件缺少 $name" }
    }
    if (-not $QemuPath) {
        $qemu = Get-Command qemu-system-x86_64w.exe, qemu-system-x86_64.exe -ErrorAction SilentlyContinue | Select-Object -First 1
        if (-not $qemu) { throw '未找到 QEMU，请使用 -QemuPath 指定程序。' }
        $QemuPath = $qemu.Source
    }
    $QemuPath = (Resolve-Path -LiteralPath $QemuPath).Path
    if (-not $OvmfDirectory) { $OvmfDirectory = Join-Path (Split-Path (Split-Path $QemuPath -Parent) -Parent) 'share/qemu' }
    $code = Join-Path $OvmfDirectory 'OVMF_CODE_4M.fd'
    $vars = Join-Path $OvmfDirectory 'OVMF_VARS_4M.fd'
    if (-not (Test-Path -LiteralPath $code) -or -not (Test-Path -LiteralPath $vars)) { throw '未找到 OVMF_CODE_4M.fd / OVMF_VARS_4M.fd，请使用 -OvmfDirectory。' }
    $work = Join-Path $env:TEMP ('Zedk_Preview_' + [guid]::NewGuid().ToString('N'))
    $fat = Join-Path $work 'fat'
    New-Item -ItemType Directory -Path $work | Out-Null
    Copy-Item -LiteralPath $source -Destination $fat -Recurse
    New-Item -ItemType File -Path (Join-Path $fat 'ZEDK_PREVIEW') | Out-Null
    if ($OemForms) {
        if (-not $BiosPath) {
            Add-Type -AssemblyName System.Windows.Forms
            $dialog = New-Object System.Windows.Forms.OpenFileDialog
            try {
                $dialog.Title = '选择原版 M6501RMAS.313（校验 SHA-256）'
                if ($dialog.ShowDialog() -ne 'OK') { throw '已取消 BIOS 选择。' }
                $BiosPath = $dialog.FileName
            } finally { $dialog.Dispose() }
        }
        $BiosPath = (Resolve-Path -LiteralPath $BiosPath).Path
        $python = Get-Command python.exe, python -ErrorAction SilentlyContinue | Select-Object -First 1
        if (-not $python) { throw 'OEM 预览需要 Python 3 和 uefi_firmware==1.17。' }
        & $python.Source -B (Join-Path $source 'extract_oem_preview.py') --bios $BiosPath --out (Join-Path $fat 'oem-preview.bin') *> (Join-Path $work 'extract.log')
        if ($LASTEXITCODE -ne 0) { throw "OEM 数据提取失败，见 $work/extract.log。" }
        New-Item -ItemType File -Path (Join-Path $fat 'ZEDK_OEM_PREVIEW') | Out-Null
        Write-Host '原 BIOS CBS/PBS 表单只读回放：数值为模拟值，不运行 OEM 驱动或硬件回调。' -ForegroundColor Yellow
    }
    Copy-Item -LiteralPath $vars -Destination (Join-Path $work 'OVMF_VARS.fd')
    $listener = New-Object Net.Sockets.TcpListener([Net.IPAddress]::Loopback, 0)
    $listener.Start()
    $port = $listener.LocalEndpoint.Port
    $listener.Stop()
    $title = 'Zedk_zh-CN_Preview'
    if ($OemForms) { $title = 'Zedk_OEM_READ_ONLY_SIMULATED_VALUES' }
    $arguments = @(
        '-name', $title, '-machine', 'q35', '-m', '1024', '-smp', '2',
        '-drive', "if=pflash,format=raw,unit=0,readonly=on,file=$code",
        '-drive', "if=pflash,format=raw,unit=1,file=$work/OVMF_VARS.fd",
        '-drive', "file=fat:rw:$fat,format=raw,media=disk",
        '-boot', 'order=d,menu=on', '-vga', 'std', '-display', 'gtk',
        '-monitor', 'none', '-qmp', "tcp:127.0.0.1:$port,server=on,wait=off",
        '-nic', 'none', '-serial', "file:$work/serial.log",
        '-debugcon', "file:$work/debug.log", '-global', 'isa-debugcon.iobase=0xe9', '-no-reboot'
    )
    # Start-Process joins arrays without escaping argument boundaries on Windows.
    $quoted = ($arguments | ForEach-Object { '"' + $_ + '"' }) -join ' '
    $process = Start-Process -FilePath $QemuPath -ArgumentList $quoted -WindowStyle Normal -PassThru -RedirectStandardOutput (Join-Path $work 'stdout.log') -RedirectStandardError (Join-Path $work 'stderr.log')
    [ordered]@{
        mode = $(if ($OemForms) { 'oem-forms-read-only' } else { 'zedk' })
        pid = $process.Id; qmpPort = $port; work = $work; arguments = $arguments
        bios = $(if ($OemForms) { $BiosPath } else { $null })
        launcherSha256 = (Get-FileHash -LiteralPath (Join-Path $fat 'EFI/BOOT/BOOTX64.EFI')).Hash
    } | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $work 'session.json') -Encoding UTF8
    Start-Sleep -Milliseconds 1500
    if ($process.HasExited) { throw "QEMU 已退出（$($process.ExitCode)），见 $work/stderr.log。" }
    Write-Host "预览已启动，诊断目录：$work"
} catch {
    if ($process -and -not $process.HasExited) { Stop-Process -Id $process.Id -ErrorAction SilentlyContinue }
    Write-Host $_.Exception.Message -ForegroundColor Red
    if ($work) { Write-Host "诊断目录：$work" }
    exit 1
}
