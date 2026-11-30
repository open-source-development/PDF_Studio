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

# Build pdfstudio.msi on Windows.
#
# Prerequisites:
#   * Python 3.11+ with a .venv containing the project dependencies and PyInstaller
#   * WiX Toolset v3.14 (heat.exe, candle.exe, light.exe) on PATH
#   * the Windows Tesseract runtime, staged by the fetch script or by hand
#     (the build stops instead of silently shipping a bundle without OCR)
#   * Optional: Windows SDK signtool.exe, and a code-signing certificate
#
# Unsigned builds are valid MSI files but Windows SmartScreen may show an
# "Unknown publisher" warning. Set PDFSTUDIO_SIGN_CERT (and optionally
# PDFSTUDIO_SIGN_PASSWORD) to Authenticode-sign the executable and installer.
# Signing is not a guarantee against SmartScreen reputation warnings; an EV or
# reputable OV certificate and download reputation are required for that.

$ErrorActionPreference = "Stop"

# A native command is not a cmdlet. Windows PowerShell turns a non-zero exit
# code, and the error stream that the console applications of the WiX Toolset
# use for their diagnostics, into a terminating error while
# $ErrorActionPreference is 'Stop'. The build would then stop at the first
# failing tool, and the diagnostics the tool printed would be lost behind an
# exception that says nothing about the installer. Every native command in
# this script therefore runs with the preference lowered, its output written
# to the console, and its exit code checked by hand where the next step
# depends on it.
if (Get-Variable -Name PSNativeCommandUseErrorActionPreference -ErrorAction SilentlyContinue) {
    $PSNativeCommandUseErrorActionPreference = $false
}

# Run a native command, pass its output to the console, and return its exit
# code.
function Invoke-Native([string]$Exe, [string[]]$Arguments) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & $Exe @Arguments 2>&1 | Out-Host
        return $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $previous
    }
}

# Run a native command and return its standard output as one trimmed string.
function Get-NativeOutput([string]$Exe, [string[]]$Arguments) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $output = & $Exe @Arguments
        return ($output -join "`n").Trim()
    }
    finally {
        $ErrorActionPreference = $previous
    }
}

$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location $Root

$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    throw "Python venv not found at $Python. Create it and install .[dev] plus pyinstaller."
}

foreach ($tool in @("heat.exe", "candle.exe", "light.exe")) {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
        throw "$tool was not found. Install WiX Toolset v3.14 and add its bin directory to PATH."
    }
}

$PysideVersion = Get-NativeOutput $Python @("-c", "import PySide6; print(PySide6.__version__)")
if ([version]$PysideVersion -ge [version]"6.10") {
    throw "PySide6 $PysideVersion is not suitable for this self-contained Windows build (the 6.10 wheel expects an external icuuc.dll). Install packaging\windows\requirements-build.txt, which pins 6.8.3."
}

$Version = Get-NativeOutput $Python @("-c", "from pdf_studio import __version__; print(__version__)")
$BuildDir = Join-Path $Root "build\windows"
$DistDir = Join-Path $Root "dist"
$SourceDir = Join-Path $DistDir "pdfstudio"
$Msi = Join-Path $DistDir "pdfstudio.msi"
$VersionedMsi = Join-Path $DistDir "pdfstudio_${Version}_x64.msi"

# OCR is part of what the installer promises, so the native Tesseract runtime
# has to be present before PyInstaller runs. Locate the stage, check that it is
# the Windows one, and hand it to the spec through the environment. Without
# this the bundle would fall back to a system Tesseract, which a freshly
# installed Windows machine does not have.
$DefaultStage = Join-Path $Root "packaging\tesseract\stage-win"
$TesseractStage = if ($env:PDFSTUDIO_TESSERACT_STAGE) {
    $env:PDFSTUDIO_TESSERACT_STAGE
} else {
    $DefaultStage
}
if (-not $TesseractStage) {
    throw "PDFSTUDIO_TESSERACT_STAGE is set but empty."
}
if (-not (Test-Path -LiteralPath $TesseractStage)) {
    throw "The Windows Tesseract runtime was not found at $TesseractStage. Stage it with packaging\tesseract\fetch_windows_tesseract.py --output packaging\tesseract\stage-win before building the MSI."
}
$TesseractStage = (Resolve-Path -LiteralPath $TesseractStage).Path -replace '\\$', ''
$Executable = Join-Path $TesseractStage "bin\tesseract.exe"
$LanguageData = Join-Path $TesseractStage "share\tessdata\eng.traineddata"
if (-not (Test-Path -LiteralPath $Executable)) {
    throw "The Windows Tesseract runtime is missing ($Executable). Stage it with packaging\tesseract\fetch_windows_tesseract.py --output packaging\tesseract\stage-win before building the MSI."
}
if (-not (Test-Path -LiteralPath $LanguageData)) {
    throw "The English OCR model is missing ($LanguageData); the bundled Tesseract would not be usable."
}
$env:PDFSTUDIO_TESSERACT_STAGE = $TesseractStage

if ((Invoke-Native $Python @("packaging\build_assets.py", "--only-if-changed")) -ne 0) {
    throw "build_assets.py failed."
}
Remove-Item -Recurse -Force (Join-Path $Root "build\pdfstudio"), $SourceDir -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path $BuildDir, $DistDir | Out-Null

if ((Invoke-Native $Python @("-m", "PyInstaller", "--noconfirm", "--clean", "packaging\pdfstudio.spec")) -ne 0) {
    throw "PyInstaller did not finish cleanly."
}
if (-not (Test-Path (Join-Path $SourceDir "pdfstudio.exe"))) {
    throw "PyInstaller did not produce dist\pdfstudio\pdfstudio.exe"
}

# PyInstaller keeps binaries in _internal. Also place the MSVC C++ runtime
# beside the executable so the Windows loader can satisfy native modules whose
# own directories do not contain a copy. No VC++ redistributable is required on
# the target machine.
$PysideDir = Get-NativeOutput $Python @("-c", "import PySide6, pathlib; print(pathlib.Path(PySide6.__file__).parent)")
foreach ($dll in @("MSVCP140.dll", "MSVCP140_1.dll", "MSVCP140_2.dll")) {
    $sourceDll = Join-Path $PysideDir $dll
    if (Test-Path $sourceDll) {
        Copy-Item $sourceDll (Join-Path $SourceDir $dll) -Force
    }
}

# Harvest every file produced by PyInstaller into the MSI component group.
$harvestArgs = @(
    "dir", $SourceDir,
    "-cg", "PdfStudioFiles",
    "-dr", "INSTALLFOLDER",
    "-srd", "-sreg", "-gg",
    "-var", "var.SourceDir",
    "-out", (Join-Path $BuildDir "Files.wxs")
)
if ((Invoke-Native heat.exe $harvestArgs) -ne 0) {
    throw "heat.exe failed."
}

$common = @(
    "-arch", "x64",
    "-dSourceDir=$SourceDir",
    "-dAssetsDir=$Root\packaging\assets",
    "-dWindowsDir=$Root\packaging\windows",
    "-dVersion=$Version"
)
$filesArgs = $common + @("-out", (Join-Path $BuildDir "Files.wixobj"), (Join-Path $BuildDir "Files.wxs"))
if ((Invoke-Native candle.exe $filesArgs) -ne 0) {
    throw "candle.exe failed for Files.wxs."
}

$productArgs = $common + @("-out", (Join-Path $BuildDir "Product.wixobj"), "packaging\windows\Product.wxs")
if ((Invoke-Native candle.exe $productArgs) -ne 0) {
    throw "candle.exe failed for Product.wxs."
}

$linkArgs = @(
    "-ext", "WixUIExtension",
    "-cultures:en-us",
    "-out", $Msi,
    (Join-Path $BuildDir "Product.wixobj"),
    (Join-Path $BuildDir "Files.wixobj")
)
if ((Invoke-Native light.exe $linkArgs) -ne 0) {
    throw "light.exe failed."
}

# Sign the executable and installer when a certificate is supplied. Sign the
# payload first, then the MSI, so both carry the publisher identity.
$SignCert = $env:PDFSTUDIO_SIGN_CERT
if ($SignCert) {
    $SignTool = Get-Command signtool.exe -ErrorAction SilentlyContinue
    if (-not $SignTool) {
        throw "PDFSTUDIO_SIGN_CERT was set but signtool.exe is not on PATH."
    }
    $signArgs = @("sign", "/fd", "SHA256", "/tr", "http://timestamp.digicert.com", "/td", "SHA256", "/f", $SignCert)
    if ($env:PDFSTUDIO_SIGN_PASSWORD) {
        $signArgs += @("/p", $env:PDFSTUDIO_SIGN_PASSWORD)
    }
    if ((Invoke-Native signtool.exe ($signArgs + @((Join-Path $SourceDir "pdfstudio.exe")))) -ne 0) {
        throw "Signing pdfstudio.exe failed."
    }
    if ((Invoke-Native signtool.exe ($signArgs + @($Msi))) -ne 0) {
        throw "Signing the MSI failed."
    }
    if ((Invoke-Native signtool.exe @("verify", "/pa", $Msi)) -ne 0) {
        throw "The signed MSI could not be verified."
    }
}

Copy-Item $Msi $VersionedMsi -Force

# Gate the build on the self-containment check. A package that is missing the
# Python runtime, the OCR models or the Tesseract runtime would still install
# cleanly, so the files are inspected before the installer is published.
if ((Invoke-Native $Python @("$Root\packaging\verify_bundle.py", $SourceDir, "--smoke-test", "--require-tesseract")) -ne 0) {
    throw "The bundle is not self-contained; the MSI was not published."
}

if ((Invoke-Native $Python @("$Root\packaging\write_checksums.py")) -ne 0) {
    throw "write_checksums.py failed."
}

Write-Host ""
Write-Host "Built: $Msi"
Write-Host "Versioned: $VersionedMsi"
Write-Host "Install: msiexec /i `"$Msi`""
if (-not $SignCert) {
    Write-Warning "The MSI is unsigned; Windows SmartScreen may show an unknown-publisher warning."
}