# Build dist\pcless-sound-manager-windows-x64.exe: one file with ffmpeg inside.
#   python -m pip install pyinstaller imageio-ffmpeg
#   powershell -ExecutionPolicy Bypass -File packaging\windows\build_exe.ps1 [-Python python.exe]
param([string]$Python = "python")
$ErrorActionPreference = "Stop"
$Root = (Resolve-Path "$PSScriptRoot\..\..").Path
$Work = Join-Path ([IO.Path]::GetTempPath()) ("pcless-sound-build-" + [guid]::NewGuid())
try {
    & $Python -m PyInstaller --noconfirm --clean --onefile --windowed `
        --name pcless-sound-manager-windows-x64 `
        --paths $Root --collect-all imageio_ffmpeg `
        --distpath "$Root\dist" --workpath "$Work\build" --specpath $Work `
        "$Root\packaging\entry.py"
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
} finally {
    if (Test-Path $Work) { Remove-Item -Recurse -Force $Work }
}
Write-Output "built $Root\dist\pcless-sound-manager-windows-x64.exe"
