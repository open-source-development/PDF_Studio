# PDF Studio - a local-first desktop PDF workspace.
#
# Copyright (C) 2026 Sandeep Lohani
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

# Build Tesseract 5.5.1 and stage a portable Windows runtime for PDF Studio.
[CmdletBinding()]
param(
    [string]$OutputDir = (Join-Path $PSScriptRoot "stage"),
    [string]$SourceDir = (Join-Path $PSScriptRoot "..\..\tesseract-ocr-tesseract-0995615"),
    [Alias("tessdata-best")][string]$TessdataBestDir = $env:TESSDATA_BEST_DIR,
    [Alias("vcpkg-root")][string]$VcpkgRoot = $env:VCPKG_ROOT,
    [string]$Triplet = "x64-windows",
    [Alias("skip-dependency-install")][switch]$SkipDependencyInstall,
    [switch]$Help
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path

function Show-Usage {
    @"
Usage: build_tesseract.ps1 [--output DIR] [--source DIR] [--tessdata-best DIR]
                            [--vcpkg-root DIR] [--triplet TRIPLET] [--skip-dependency-install]

Build Tesseract 5.5.1 from source with MSVC and stage this layout:

  <output>\bin\tesseract.exe
  <output>\bin\<runtime DLLs>
  <output>\share\tessdata\eng.traineddata

Options:
  --output DIR          Staging directory (default: packaging\tesseract\stage).
  --source DIR          Extracted Tesseract 5.5.1 source tree (default:
                        ..\..\tesseract-ocr-tesseract-0995615).
  --tessdata-best DIR   Optional directory of *.traineddata files to copy to
                        <output>\share\tessdata_best.
  --vcpkg-root DIR      Existing vcpkg installation. If omitted, VCPKG_ROOT is
                        used, then a local build\vcpkg checkout is bootstrapped.
  --triplet TRIPLET     vcpkg triplet (default: x64-windows).
  --skip-dependency-install
                        Do not bootstrap vcpkg or install vcpkg packages.
  -h, --help            Show this help.
"@
}

if ($Help) {
    Show-Usage
    exit 0
}

function Resolve-ProjectPath {
    param([Parameter(Mandatory = $true)][string]$Path)

    if ([System.IO.Path]::IsPathRooted($Path)) {
        return [System.IO.Path]::GetFullPath($Path)
    }
    return [System.IO.Path]::GetFullPath((Join-Path $Root $Path))
}

function Invoke-Native {
    param(
        [Parameter(Mandatory = $true)][string]$Command,
        [Parameter(ValueFromRemainingArguments = $true)][string[]]$Arguments
    )

    Write-Host "==> $Command $($Arguments -join ' ')"
    & $Command @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Command failed with exit code $LASTEXITCODE."
    }
}

$SourceDir = Resolve-ProjectPath $SourceDir
$OutputDir = Resolve-ProjectPath $OutputDir
if (-not (Test-Path $SourceDir -PathType Container)) {
    throw "Tesseract source directory not found: $SourceDir. Pass --source or extract the 5.5.1 source."
}
if (-not (Test-Path (Join-Path $SourceDir "VERSION") -PathType Leaf)) {
    throw "Source directory is not a Tesseract source tree: $SourceDir"
}
$SourceVersion = (Get-Content (Join-Path $SourceDir "VERSION") -Raw).Trim()
if ($SourceVersion -ne "5.5.1") {
    throw "Expected Tesseract 5.5.1, found $SourceVersion in $SourceDir\VERSION."
}

if (-not (Get-Command cmake.exe -ErrorAction SilentlyContinue)) {
    throw "cmake.exe was not found. Install Visual Studio 2022 and CMake."
}
if (-not (Get-Command git.exe -ErrorAction SilentlyContinue)) {
    throw "git.exe was not found; it is required to bootstrap vcpkg."
}

New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null
$OutputDir = (Resolve-Path $OutputDir).Path
if ($OutputDir -eq [System.IO.Path]::GetPathRoot($OutputDir)) {
    throw "Refusing to use a drive root as the staging directory."
}

if (-not $VcpkgRoot) {
    $VcpkgCommand = Get-Command vcpkg.exe -ErrorAction SilentlyContinue
    if ($VcpkgCommand) {
        $VcpkgRoot = Split-Path $VcpkgCommand.Source -Parent
    } else {
        $VcpkgRoot = Join-Path $Root "build\vcpkg"
    }
}
$VcpkgRoot = Resolve-ProjectPath $VcpkgRoot
$VcpkgExe = Join-Path $VcpkgRoot "vcpkg.exe"
$VcpkgInstalled = Join-Path $VcpkgRoot "installed\$Triplet"

if (-not (Test-Path $VcpkgExe -PathType Leaf)) {
    if ($SkipDependencyInstall) {
        throw "vcpkg.exe was not found at $VcpkgExe and dependency installation is disabled."
    }
    Write-Host "==> Bootstrapping vcpkg in $VcpkgRoot"
    New-Item -ItemType Directory -Force -Path $VcpkgRoot | Out-Null
    if (-not (Get-ChildItem $VcpkgRoot -Force -ErrorAction SilentlyContinue)) {
        Invoke-Native git.exe clone --depth 1 https://github.com/microsoft/vcpkg.git $VcpkgRoot
    }
    Invoke-Native (Join-Path $VcpkgRoot "bootstrap-vcpkg.bat") -disableMetrics
}
if (-not (Test-Path $VcpkgExe -PathType Leaf)) {
    throw "vcpkg bootstrap did not produce $VcpkgExe."
}

if (-not $SkipDependencyInstall) {
    Write-Host "==> Installing native dependencies with vcpkg ($Triplet)"
    # Leptonica is requested with the tiff, jpeg and zlib features so the
    # resulting binary can read every image format the scanner produces.
    # Without TIFF support Tesseract prints "pixReadMemTiff: function not
    # present" and "bmfCreate: font pixa not made" on every run.
    Invoke-Native $VcpkgExe install `
        "leptonica[tiff,jpeg,zlib]" `
        libarchive `
        tiff `
        libpng `
        libjpeg-turbo `
        zlib `
        icu `
        --triplet $Triplet
}

$ToolchainFile = Join-Path $VcpkgRoot "scripts\buildsystems\vcpkg.cmake"
if (-not (Test-Path $ToolchainFile -PathType Leaf)) {
    throw "vcpkg toolchain file not found: $ToolchainFile"
}

$BuildRoot = Join-Path $Root "build\tesseract\5.5.1"
$BuildDir = Join-Path $BuildRoot "cmake"
$InstallRoot = Join-Path $BuildRoot "install"
Remove-Item -Recurse -Force $BuildRoot -ErrorAction SilentlyContinue
Remove-Item -Recurse -Force $OutputDir -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path $BuildDir, $InstallRoot, $OutputDir | Out-Null

Write-Host "==> Configuring Tesseract 5.5.1 with CMake and MSVC"
Invoke-Native cmake.exe `
    -S $SourceDir `
    -B $BuildDir `
    -G "Visual Studio 17 2022" `
    -A x64 `
    "-DCMAKE_TOOLCHAIN_FILE=$ToolchainFile" `
    "-DCMAKE_PREFIX_PATH=$VcpkgInstalled" `
    "-DCMAKE_INSTALL_PREFIX=$InstallRoot" `
    "-DCMAKE_BUILD_TYPE=Release" `
    -DBUILD_SHARED_LIBS=OFF `
    -DBUILD_TESTS=OFF `
    -DBUILD_TRAINING_TOOLS=OFF `
    -DDISABLE_CURL=ON `
    -DINSTALL_CONFIGS=ON `
    -DSW_BUILD=OFF `
    -DWIN32_MT_BUILD=OFF

Write-Host "==> Building Tesseract 5.5.1"
Invoke-Native cmake.exe --build $BuildDir --config Release --parallel
Invoke-Native cmake.exe --install $BuildDir --config Release

$BuiltTesseract = Join-Path $InstallRoot "bin\tesseract.exe"
if (-not (Test-Path $BuiltTesseract -PathType Leaf)) {
    throw "Tesseract build did not produce $BuiltTesseract."
}

$TargetBin = Join-Path $OutputDir "bin"
$TargetShare = Join-Path $OutputDir "share\tessdata"
New-Item -ItemType Directory -Force -Path $TargetBin, $TargetShare | Out-Null
Copy-Item $BuiltTesseract (Join-Path $TargetBin "tesseract.exe") -Force

# Copy DLLs produced by dynamic vcpkg packages and by the Tesseract install.
$RuntimeDlls = @()
$RuntimeDlls += Get-ChildItem (Join-Path $VcpkgInstalled "bin") -Filter *.dll -File -ErrorAction SilentlyContinue
$RuntimeDlls += Get-ChildItem (Join-Path $InstallRoot "bin") -Filter *.dll -File -ErrorAction SilentlyContinue
foreach ($dll in ($RuntimeDlls | Sort-Object Name -Unique)) {
    Copy-Item $dll.FullName (Join-Path $TargetBin $dll.Name) -Force
}

# The static-md/dynamic vcpkg variants use the MSVC runtime. PySide6 wheels
# normally include these DLLs; also search the installed Visual C++ runtime so
# the result works on a clean Windows machine.
$RuntimeNames = @(
    "concrt140.dll",
    "msvcp140.dll",
    "msvcp140_1.dll",
    "msvcp140_2.dll",
    "vcomp140.dll",
    "vcruntime140.dll",
    "vcruntime140_1.dll"
)
$RuntimeSearchRoots = @()
$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (Test-Path $Python -PathType Leaf) {
    $PysideDir = (& $Python -c "import PySide6, pathlib; print(pathlib.Path(PySide6.__file__).parent)").Trim()
    if ($PysideDir) {
        $RuntimeSearchRoots += $PysideDir
    }
}
$VsWhere = Join-Path ${env:ProgramFiles(x86)} "Microsoft Visual Studio\Installer\vswhere.exe"
if (Test-Path $VsWhere -PathType Leaf) {
    $VisualStudio = (& $VsWhere -latest -products * -property installationPath).Trim()
    if ($VisualStudio) {
        $RuntimeSearchRoots += Get-ChildItem (Join-Path $VisualStudio "VC\Redist\MSVC") -Directory -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName }
    }
}
foreach ($runtimeName in $RuntimeNames) {
    $found = $false
    foreach ($searchRoot in $RuntimeSearchRoots) {
        $runtime = Get-ChildItem $searchRoot -Filter $runtimeName -File -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($runtime) {
            Copy-Item $runtime.FullName (Join-Path $TargetBin $runtimeName) -Force
            $found = $true
            break
        }
    }
    if (-not $found) {
        Write-Warning "Could not locate $runtimeName; the staged executable may require the Microsoft Visual C++ redistributable."
    }
}

if (Test-Path (Join-Path $InstallRoot "share\tessdata") -PathType Container) {
    Copy-Item (Join-Path $InstallRoot "share\tessdata\*") $TargetShare -Recurse -Force
}

$TrainedDataUrl = "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/eng.traineddata"
Write-Host "==> Downloading English trained data"
Invoke-WebRequest -Uri $TrainedDataUrl -OutFile (Join-Path $TargetShare "eng.traineddata") -UseBasicParsing
$EnglishData = Get-Item (Join-Path $TargetShare "eng.traineddata")
if ($EnglishData.Length -eq 0) {
    throw "Downloaded eng.traineddata is empty."
}

if ($TessdataBestDir) {
    $TessdataBestDir = Resolve-ProjectPath $TessdataBestDir
    if (-not (Test-Path $TessdataBestDir -PathType Container)) {
        throw "tessdata_best directory not found: $TessdataBestDir"
    }
    Write-Host "==> Staging optional tessdata_best language files"
    $TargetBest = Join-Path $OutputDir "share\tessdata_best"
    New-Item -ItemType Directory -Force -Path $TargetBest | Out-Null
    Get-ChildItem $TessdataBestDir -Filter *.traineddata -File | Copy-Item -Destination $TargetBest -Force
}

Write-Host "==> Verifying the staged Tesseract runtime"
$previousTessdataPrefix = $env:TESSDATA_PREFIX
$env:TESSDATA_PREFIX = $TargetShare
try {
    Invoke-Native (Join-Path $TargetBin "tesseract.exe") --version

    # --list-langs reports the languages it can load. It also surfaces the
    # "pixReadMemTiff: function not present" and "bmfCreate: font pixa not
    # made" messages when Leptonica was built without TIFF support, so the
    # output is checked as well as the exit code.
    $listOutput = & (Join-Path $TargetBin "tesseract.exe") --list-langs 2>&1 | Out-String
    Write-Host $listOutput
    if ($LASTEXITCODE -ne 0) {
        throw "tesseract --list-langs failed with exit code $LASTEXITCODE."
    }
    if ($listOutput -match "function not present|font pixa not made") {
        throw "The staged Tesseract reports missing image codec support. Rebuild Leptonica with the tiff, jpeg and zlib features."
    }
    if ($listOutput -notmatch "(?m)^\s*eng\s*$") {
        throw "The staged Tesseract cannot load the English language data."
    }
} finally {
    $env:TESSDATA_PREFIX = $previousTessdataPrefix
}

Write-Host "Built Tesseract 5.5.1 stage: $OutputDir"
