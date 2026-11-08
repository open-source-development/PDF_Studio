# Build pdfstudio.msi on Windows.
#
# Prerequisites:
#   * Python 3.11+ with a .venv containing the project dependencies and PyInstaller
#   * WiX Toolset v3.14 (heat.exe, candle.exe, light.exe) on PATH
#   * Optional: Windows SDK signtool.exe, and a code-signing certificate
#
# Unsigned builds are valid MSI files but Windows SmartScreen may show an
# "Unknown publisher" warning. Set PDFSTUDIO_SIGN_CERT (and optionally
# PDFSTUDIO_SIGN_PASSWORD) to Authenticode-sign the executable and installer.
# Signing is not a guarantee against SmartScreen reputation warnings; an EV or
# reputable OV certificate and download reputation are required for that.

$ErrorActionPreference = "Stop"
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

$PysideVersion = (& $Python -c "import PySide6; print(PySide6.__version__)").Trim()
if ([version]$PysideVersion -ge [version]"6.10") {
    throw "PySide6 $PysideVersion is not suitable for this self-contained Windows build (the 6.10 wheel expects an external icuuc.dll). Install packaging\windows\requirements-build.txt, which pins 6.8.3."
}

$Version = (& $Python -c "from pdf_studio import __version__; print(__version__)").Trim()
$BuildDir = Join-Path $Root "build\windows"
$DistDir = Join-Path $Root "dist"
$SourceDir = Join-Path $DistDir "pdfstudio"
$Msi = Join-Path $DistDir "pdfstudio.msi"
$VersionedMsi = Join-Path $DistDir "pdfstudio_${Version}_x64.msi"

& $Python "packaging\build_assets.py"
Remove-Item -Recurse -Force (Join-Path $Root "build\pdfstudio"), $SourceDir -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path $BuildDir, $DistDir | Out-Null

& $Python -m PyInstaller --noconfirm --clean "packaging\pdfstudio.spec"
if (-not (Test-Path (Join-Path $SourceDir "pdfstudio.exe"))) {
    throw "PyInstaller did not produce dist\pdfstudio\pdfstudio.exe"
}

# PyInstaller keeps binaries in _internal. Also place the MSVC C++ runtime
# beside the executable so the Windows loader can satisfy native modules whose
# own directories do not contain a copy. No VC++ redistributable is required on
# the target machine.
$PysideDir = (& $Python -c "import PySide6, pathlib; print(pathlib.Path(PySide6.__file__).parent)").Trim()
foreach ($dll in @("MSVCP140.dll", "MSVCP140_1.dll", "MSVCP140_2.dll")) {
    $sourceDll = Join-Path $PysideDir $dll
    if (Test-Path $sourceDll) {
        Copy-Item $sourceDll (Join-Path $SourceDir $dll) -Force
    }
}

# Harvest every file produced by PyInstaller into the MSI component group.
& heat.exe dir $SourceDir -cg PdfStudioFiles -dr INSTALLFOLDER -srd -sreg -gg `
    -var var.SourceDir -out (Join-Path $BuildDir "Files.wxs")
if ($LASTEXITCODE -ne 0) { throw "heat.exe failed." }

$common = @(
    "-arch", "x64",
    "-dSourceDir=$SourceDir",
    "-dAssetsDir=$Root\packaging\assets",
    "-dWindowsDir=$Root\packaging\windows",
    "-dVersion=$Version"
)
& candle.exe @common -out (Join-Path $BuildDir "Files.wixobj") (Join-Path $BuildDir "Files.wxs")
if ($LASTEXITCODE -ne 0) { throw "candle.exe failed for Files.wxs." }

& candle.exe @common -out (Join-Path $BuildDir "Product.wixobj") "packaging\windows\Product.wxs"
if ($LASTEXITCODE -ne 0) { throw "candle.exe failed for Product.wxs." }

& light.exe -ext WixUIExtension -cultures:en-us -out $Msi `
    (Join-Path $BuildDir "Product.wixobj") (Join-Path $BuildDir "Files.wixobj")
if ($LASTEXITCODE -ne 0) { throw "light.exe failed." }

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
    & signtool.exe @signArgs (Join-Path $SourceDir "pdfstudio.exe")
    if ($LASTEXITCODE -ne 0) { throw "Signing pdfstudio.exe failed." }
    & signtool.exe @signArgs $Msi
    if ($LASTEXITCODE -ne 0) { throw "Signing the MSI failed." }
    & signtool.exe verify /pa $Msi
}

Copy-Item $Msi $VersionedMsi -Force
Write-Host ""
Write-Host "Built: $Msi"
Write-Host "Versioned: $VersionedMsi"
Write-Host "Install: msiexec /i `"$Msi`""
if (-not $SignCert) {
    Write-Warning "The MSI is unsigned; Windows SmartScreen may show an unknown-publisher warning."
}
