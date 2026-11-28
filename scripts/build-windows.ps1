<#
  Build local completo do Prisma RGB no Windows (o mesmo que o GitHub Actions faz).

  Pré-requisitos (uma vez):
    - Python 3.12 (python.org, marcar "Add to PATH")
    - Visual Studio 2022 Build Tools com "Desenvolvimento para desktop com C++"
      (inclui o compilador MSVC e o CMake)
    - Inno Setup 6 (só para gerar o instalador, opção -Installer)

  Uso (PowerShell, na raiz do repositório):
    .\scripts\build-windows.ps1              # testes + DLL do OpenRGB + PrismaRGB.exe
    .\scripts\build-windows.ps1 -Installer   # ... e o instalador em dist\
    .\scripts\build-windows.ps1 -Run         # ... e abre o app no fim

  A primeira compilação do OpenRGB leva alguns minutos; as seguintes são
  incrementais (só recompila o que mudou).
#>
param(
    [switch]$Installer,
    [switch]$Run,
    [switch]$SkipTests
)
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

function Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }
function Check($what) { if ($LASTEXITCODE -ne 0) { throw "falhou: $what" } }

# ---- Python ---------------------------------------------------------------
Step "Ambiente Python"
if (!(Test-Path .venv)) { python -m venv .venv; Check "criar .venv" }
$py = Join-Path $root ".venv\Scripts\python.exe"
& $py -m pip install --quiet --upgrade pip
& $py -m pip install --quiet -e ".[dev]" pyinstaller; Check "instalar dependências"
$version = (Select-String -Path prisma_rgb/__init__.py -Pattern '__version__ = "(.+)"').Matches[0].Groups[1].Value
Write-Host "Versão: $version"

if (!$SkipTests) {
    Step "Testes"
    & $py -m pytest -q; Check "testes"
}

# ---- Núcleo do OpenRGB (C++) ----------------------------------------------
Step "Núcleo do OpenRGB embutido"
& $py native/fetch_openrgb.py; Check "baixar OpenRGB"
if (!(Test-Path native/build/CMakeCache.txt)) {
    cmake -S native -B native/build -A x64; Check "configurar CMake"
}
cmake --build native/build --config RelWithDebInfo --parallel; Check "compilar OpenRGB"

$dep = "native/third_party/OpenRGB/dependencies"
New-Item -ItemType Directory -Force native/out/modules | Out-Null
Copy-Item native/build/RelWithDebInfo/prisma_openrgb.dll native/out/ -Force
Copy-Item native/build/RelWithDebInfo/prisma_openrgb.pdb native/out/ -Force -ErrorAction SilentlyContinue
Copy-Item "$dep/libusb-1.0.27/VS2019/MS64/dll/libusb-1.0.dll" native/out/ -Force
Copy-Item "$dep/hidapi-hotplug-win/x64/hidapi-hotplug.dll" native/out/ -Force
Copy-Item "$dep/PawnIO/PawnIOLib.dll" native/out/ -Force
Copy-Item "$dep/PawnIO/modules/*.bin" native/out/modules/ -Force
Copy-Item native/third_party/OpenRGB/LICENSE native/out/OpenRGB-LICENSE.txt -Force

if (!$SkipTests) {
    Step "Teste do núcleo (dispositivos de depuração do OpenRGB)"
    $env:PRISMA_OPENRGB_LIB = (Resolve-Path native/out/prisma_openrgb.dll).Path
    & $py -m pytest -q tests/test_openrgb.py -k real -s; Check "teste do núcleo"
    Remove-Item Env:PRISMA_OPENRGB_LIB
}

# ---- Executável -----------------------------------------------------------
Step "PrismaRGB.exe (PyInstaller)"
& $py packaging/windows/make_version_info.py $version; Check "version_info"
& $py -m PyInstaller --noconfirm --log-level WARN packaging/windows/prisma-rgb.spec; Check "PyInstaller"
Copy-Item native/out/modules/*.bin dist/PrismaRGB/ -Force          # o OpenRGB procura ao lado do .exe
Copy-Item native/out/OpenRGB-LICENSE.txt dist/PrismaRGB/ -Force
Copy-Item LICENSE dist/PrismaRGB/LICENSE.txt -Force
Write-Host "Pronto: dist\PrismaRGB\PrismaRGB.exe" -ForegroundColor Green

# ---- Instalador -----------------------------------------------------------
if ($Installer) {
    Step "Instalador (Inno Setup)"
    $iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
    if (!(Test-Path $iscc)) { throw "Inno Setup 6 não encontrado em $iscc" }
    & $iscc /Q "/DAppVersion=$version" packaging\windows\installer.iss; Check "Inno Setup"
    Get-ChildItem dist/*.exe | ForEach-Object { Write-Host "Pronto: $($_.FullName)" -ForegroundColor Green }
}

if ($Run) {
    Step "Abrindo o app"
    Start-Process dist/PrismaRGB/PrismaRGB.exe
}
