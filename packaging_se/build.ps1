$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

$pyArgs = @(
    '-m', 'PyInstaller',
    '--noconfirm',
    '--onefile',
    '--windowed',
    '--name', 'SubtitleEditing',
    '--add-data', 'i18n\ko.json;i18n',
    '--hidden-import', 'pyttsx3.drivers',
    '--hidden-import', 'pyttsx3.drivers.sapi5',
    '--collect-all', 'faster_whisper',
    '--collect-all', 'ctranslate2',
    '--copy-metadata', 'faster-whisper',
    '--exclude-module', 'torch',
    '--exclude-module', 'torchaudio',
    '--exclude-module', 'torchvision',
    '--exclude-module', 'matplotlib',
    '--exclude-module', 'pandas',
    '--exclude-module', 'IPython',
    '--exclude-module', 'pytest',
    'app.py'
)

& python @pyArgs
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

$exe = Get-Item (Join-Path $root 'dist\SubtitleEditing.exe')
Write-Output ("Built: {0} ({1:N0} bytes)" -f $exe.FullName, $exe.Length)
