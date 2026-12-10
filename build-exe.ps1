#requires -Version 5.1
[CmdletBinding()]
param(
    [ValidateNotNullOrEmpty()][string]$IconPath
)

$ErrorActionPreference = 'Stop'
if ([Environment]::OSVersion.Platform -ne 'Win32NT') {
    throw 'Build the Windows executable on Windows.'
}
if (-not $PSBoundParameters.ContainsKey('IconPath')) {
    $IconPath = Join-Path $PSScriptRoot 'foreverairp\assets\ForeverAIRP.png'
}
if (-not (Test-Path -LiteralPath $IconPath -PathType Leaf)) {
    throw "Icon file not found: $IconPath"
}
$icon = Get-Item -LiteralPath $IconPath
if ($icon.Extension -notin '.png', '.ico') {
    throw 'Choose a PNG or ICO file for -IconPath.'
}

Push-Location -LiteralPath $PSScriptRoot
try {
    $buildDir = Join-Path $PSScriptRoot 'build'
    $venv = Join-Path $buildDir 'venv'
    $python = Join-Path $venv 'Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $python)) {
        if (Test-Path -LiteralPath '.venv\Scripts\python.exe') {
            & .\.venv\Scripts\python.exe -m venv $venv
        } elseif (Get-Command py.exe -ErrorAction SilentlyContinue) {
            & py.exe -3 -m venv $venv
        } else {
            & python.exe -m venv $venv
        }
        if ($LASTEXITCODE -ne 0) { throw 'Could not create the build environment.' }
    }
    & $python -I -c "import sys, tkinter; sys.exit(0 if sys.version_info >= (3, 11) else 1)"
    if ($LASTEXITCODE -ne 0) {
        throw "Building ForeverAIRP requires Python 3.11+ with the 'tcl/tk and IDLE' installer component."
    }
    & $python -m pip --disable-pip-version-check install '.[build,voice]'
    if ($LASTEXITCODE -ne 0) { throw 'Could not install the build dependencies.' }

    $staging = Join-Path $buildDir 'bundle'
    $built = Join-Path $staging 'ForeverAIRP.exe'
    $options = @(
        '--clean', '--onefile', '--windowed', '--noupx', '--name', 'ForeverAIRP',
        '--icon', $icon.FullName, '--paths', $PSScriptRoot,
        '--collect-data', 'foreverairp', '--collect-data', 'faster_whisper',
        '--collect-binaries', 'ctranslate2',
        '--specpath', $buildDir, '--workpath', (Join-Path $buildDir 'pyinstaller'),
        '--distpath', $staging, (Join-Path $PSScriptRoot 'foreverairp\__main__.py')
    )
    & $python -I (Join-Path $PSScriptRoot 'scripts\build_windows.py') $built @options
    if ($LASTEXITCODE -ne 0) { throw 'ForeverAIRP failed to build or start. See the error above.' }

    & $python -I (Join-Path $PSScriptRoot 'tools\check_exe.py') $built
    if ($LASTEXITCODE -ne 0) { throw 'The standalone ForeverAIRP startup check failed.' }

    $dist = New-Item -ItemType Directory -Force -Path (Join-Path $PSScriptRoot 'dist')
    $exe = Join-Path $dist.FullName 'ForeverAIRP.exe'
    if ([IO.File]::Exists($exe)) {
        [IO.File]::Replace($built, $exe, [System.Management.Automation.Language.NullString]::Value)
    } else {
        [IO.File]::Move($built, $exe)
    }
    Write-Output "Built $exe"
} finally {
    Pop-Location
}
