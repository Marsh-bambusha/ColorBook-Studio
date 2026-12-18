param(
    [Parameter(Mandatory=$true)][string]$Python,
    [Parameter(Mandatory=$true)][string]$BuildRoot
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot -Parent
$target = New-Item -ItemType Directory -Path $BuildRoot -Force
$version = '0.1.0'
$staging = Join-Path $target "release-$version"
New-Item -ItemType Directory -Path $staging -Force | Out-Null
$env:PYINSTALLER_CONFIG_DIR = Join-Path $target 'pyinstaller-cache'
$source = Join-Path $target 'source'
$modules = New-Item -ItemType Directory -Path (Join-Path $source 'studio') -Force
Get-ChildItem -LiteralPath (Join-Path $repo 'studio') -File | Where-Object Extension -in '.py','.json' |
    Copy-Item -Destination $modules.FullName
Copy-Item -LiteralPath (Join-Path $repo 'run_studio.py') -Destination $source
Push-Location $source
try {
    & $Python -m PyInstaller --noconfirm --windowed --onedir --name 'ColorBook Studio' `
        --workpath (Join-Path $target 'build') --distpath $staging --specpath $target `
        --add-data "${source}/studio/kdp.json:studio" --collect-data reportlab `
        --copy-metadata Pillow --copy-metadata reportlab --copy-metadata pypdf --copy-metadata psutil `
        --exclude-module torch --exclude-module diffusers --exclude-module transformers `
        --exclude-module accelerate --exclude-module numpy --exclude-module scipy run_studio.py
    if ($LASTEXITCODE) { throw 'Windows packaging failed.' }
    $portable = Join-Path $staging 'ColorBook Studio'
    foreach ($file in @('README.md','LICENSE','THIRD_PARTY.md','Launch-ColorBook-Studio.cmd')) {
        Copy-Item -LiteralPath (Join-Path $repo $file) -Destination $portable
    }
    Copy-Item -LiteralPath $modules.FullName -Destination $portable -Recurse -Force
    $docs = New-Item -ItemType Directory -Path (Join-Path $portable 'docs') -Force
    $screenshot = Join-Path $repo 'docs/dashboard.png'
    if (Test-Path -LiteralPath $screenshot) {
        Copy-Item -LiteralPath $screenshot -Destination $docs.FullName
    }
    $scripts = New-Item -ItemType Directory -Path (Join-Path $portable 'scripts') -Force
    Copy-Item -LiteralPath (Join-Path $repo 'scripts/setup_inference.ps1') -Destination $scripts.FullName
    Copy-Item -LiteralPath (Join-Path $repo 'requirements.txt'),(Join-Path $repo 'requirements-ai.txt') -Destination $portable
    $licenses = New-Item -ItemType Directory -Path (Join-Path $portable 'licenses') -Force
    & $Python -c 'import sysconfig; print(sysconfig.get_path("stdlib"))' | ForEach-Object {
        $pythonLicense = Join-Path (Split-Path $_ -Parent) 'LICENSE.txt'
        if (Test-Path -LiteralPath $pythonLicense) {
            Copy-Item -LiteralPath $pythonLicense -Destination (Join-Path $licenses 'Python.txt')
        }
    }
    $archive = Join-Path $target "ColorBook-Studio-$version-windows-x64.zip"
    Compress-Archive -LiteralPath $portable -DestinationPath $archive -Force
    $digest = (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant()
    "$digest  $(Split-Path $archive -Leaf)" | Set-Content -Encoding ascii "${archive}.sha256"
    Get-Item $archive, "${archive}.sha256"
}
finally {
    Pop-Location
}
