<#
  Build local completo do Syntra Studio no Windows (o mesmo que o GitHub Actions faz).

  Pré-requisitos (uma vez):
    - Python 3.12 (python.org, marcar "Add to PATH")
    - Visual Studio 2022 Build Tools com "Desenvolvimento para desktop com C++"
      (inclui o compilador MSVC e o CMake)
    - Inno Setup 6 (só para gerar o instalador, opção -Installer)

  Uso (PowerShell, na raiz do repositório):
    .\scripts\build-windows.ps1              # testes + DLL do OpenRGB + SyntraStudio.exe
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
$py = Join-Path $root ".venv\Scripts\python.exe"
# O app é empacotado com Python 3.12 (hidapi/PySide6/PyInstaller têm wheels prontos).
# Uma .venv de outra versão (ex.: criada com o python do PATH) é refeita.
if ((Test-Path $py) -and ((& $py -c "import sys; print('%d.%d' % sys.version_info[:2])") -ne "3.12")) {
    Write-Host "A .venv não é Python 3.12; recriando"
    Remove-Item -Recurse -Force .venv
}
if (!(Test-Path $py)) {
    if (Get-Command py -ErrorAction SilentlyContinue) { py -3.12 -m venv .venv }
    else { python -m venv .venv }
    Check "criar .venv (instale o Python 3.12: winget install Python.Python.3.12)"
}
& $py -m pip install --quiet --upgrade pip
& $py -m pip install --quiet -e ".[dev]" pyinstaller; Check "instalar dependências"
if (Get-Command cargo -ErrorAction SilentlyContinue) {  # módulo Rust dos efeitos (sem ele o app usa Python, mais lento)
    & $py -m pip install --quiet maturin; Check "instalar maturin"
    & $py -m maturin build --release --manifest-path native/syntra_native/Cargo.toml -o native/out/wheels; Check "módulo Rust"
    & $py -m pip install --quiet --force-reinstall (Get-ChildItem native/out/wheels/syntra_native-*.whl | Select-Object -First 1).FullName; Check "instalar módulo Rust"
} else { Write-Host "cargo não encontrado: sem o módulo Rust (efeitos em Python)" }
$version = (Select-String -Path syntra_studio/__init__.py -Pattern '__version__ = "(.+)"').Matches[0].Groups[1].Value
Write-Host "Versão: $version"

if (!$SkipTests) {
    Step "Testes"
    & $py -m pytest -q; Check "testes"
}

# ---- Núcleo do OpenRGB (C++) ----------------------------------------------
Step "Núcleo do OpenRGB embutido"
& $py native/fetch_openrgb.py; Check "baixar OpenRGB"
& $py native/fetch_lhm.py; Check "baixar a biblioteca de sensores (fans)"
# O CMake vem com o Visual Studio / Build Tools, mas fora do PATH
if (!(Get-Command cmake -ErrorAction SilentlyContinue)) {
    $vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
    $vs = if (Test-Path $vswhere) { & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath }
    $vsCmake = if ($vs) { Join-Path $vs "Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin" }
    if (!$vsCmake -or !(Test-Path "$vsCmake\cmake.exe")) { throw "CMake não encontrado: instale o VS 2022 Build Tools com o workload de C++" }
    $env:PATH = "$vsCmake;$env:PATH"
}
# O CL.exe não abre arquivos em caminhos com acento (ex.: C:\Users\Usuário):
# o cabeçalho pré-compilado vira "Usurio". Nesse caso compila por uma letra de
# unidade temporária (subst), que só tem ASCII. Sempre a mesma letra, porque o
# CMakeCache guarda o caminho.
$nativeRoot = $root
$substDrive = $null
if ($root -match '[^\x00-\x7F]') {
    $substDrive = "P:"
    $mapped = (subst) -match "^$substDrive\\: => "
    if ($mapped -and ($mapped -notmatch [regex]::Escape($root))) { throw "a unidade $substDrive já está em uso por outro subst" }
    if (!$mapped) { subst $substDrive $root; Check "subst $substDrive" }
    $nativeRoot = "$substDrive\"
}
try {
    $src = Join-Path $nativeRoot "native"; $bld = Join-Path $nativeRoot "native\build"
    if ((Test-Path native/build/CMakeCache.txt) -and !(Select-String -Path native/build/CMakeCache.txt -SimpleMatch "CMAKE_HOME_DIRECTORY:INTERNAL=$($src -replace '\\','/')" -Quiet)) {
        Write-Host "build configurado em outro caminho; refazendo native/build"
        Remove-Item -Recurse -Force native/build
    }
    if (!(Test-Path native/build/CMakeCache.txt)) {
        cmake -S $src -B $bld -A x64; Check "configurar CMake"
    }
    # UseStructuredOutput=false: a saída JSON do CL.exe também quebra com acentos
    # (erro MSB8084 "Cannot transcode invalid UTF-8 JSON text")
    cmake --build $bld --config RelWithDebInfo --parallel -- /p:UseStructuredOutput=false; Check "compilar OpenRGB"
} finally {
    if ($substDrive) { subst $substDrive /D | Out-Null }
}

$dep = "native/third_party/OpenRGB/dependencies"
New-Item -ItemType Directory -Force native/out/modules | Out-Null
Copy-Item native/build/RelWithDebInfo/prisma_openrgb.dll native/out/ -Force
Copy-Item native/build/RelWithDebInfo/prisma_openrgb.pdb native/out/ -Force -ErrorAction SilentlyContinue
Copy-Item "$dep/libusb-1.0.27/VS2019/MS64/dll/libusb-1.0.dll" native/out/ -Force
Copy-Item "$dep/hidapi-hotplug-win/x64/hidapi-hotplug.dll" native/out/ -Force
Copy-Item "$dep/PawnIO/PawnIOLib.dll" native/out/ -Force
Copy-Item "$dep/PawnIO/modules/*.bin" native/out/modules/ -Force
Copy-Item native/third_party/OpenRGB/LICENSE native/out/OpenRGB-LICENSE.txt -Force
New-Item -ItemType Directory -Force native/out/chroma | Out-Null
Copy-Item native/build/RelWithDebInfo/RzChromaSDK64.dll native/out/chroma/ -Force
# Runtime do Visual C++ ao lado do núcleo: PCs sem o "VC++ Redistributable" não carregariam o OpenRGB
$vswhereCrt = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
$vsCrt = if (Test-Path $vswhereCrt) { & $vswhereCrt -latest -products * -property installationPath }
$crt = if ($vsCrt) { Get-ChildItem "$vsCrt\VC\Redist\MSVC\*\x64\Microsoft.VC14*.CRT" -Directory -ErrorAction SilentlyContinue |
                     Sort-Object FullName -Descending | Select-Object -First 1 }
if (!$crt) { throw "Runtime do Visual C++ não encontrado no Build Tools (VC\Redist\MSVC)" }
Copy-Item "$($crt.FullName)\msvcp140*.dll", "$($crt.FullName)\vcruntime140*.dll" native/out/ -Force

if (!$SkipTests) {
    Step "Teste do núcleo (dispositivos de depuração do OpenRGB)"
    $env:SYNTRA_OPENRGB_LIB = (Resolve-Path native/out/prisma_openrgb.dll).Path
    & $py -m pytest -q tests/test_openrgb.py -k real -s; Check "teste do núcleo"
    Remove-Item Env:SYNTRA_OPENRGB_LIB
}

# ---- Executável -----------------------------------------------------------
Step "SyntraStudio.exe (PyInstaller)"
& $py packaging/windows/make_version_info.py $version; Check "version_info"
& $py -m PyInstaller --noconfirm --log-level WARN packaging/windows/syntra-studio.spec; Check "PyInstaller"
Copy-Item native/out/modules/*.bin dist/SyntraStudio/ -Force          # o OpenRGB procura ao lado do .exe
Copy-Item native/out/OpenRGB-LICENSE.txt dist/SyntraStudio/ -Force
Copy-Item LICENSE dist/SyntraStudio/LICENSE.txt -Force
Write-Host "Pronto: dist\SyntraStudio\SyntraStudio.exe" -ForegroundColor Green

# ---- Instalador -----------------------------------------------------------
if ($Installer) {
    Step "Instalador (Inno Setup)"
    # winget instala por máquina (Program Files) ou por usuário (LocalAppData)
    $iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
              "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (!$iscc) { throw "Inno Setup 6 não encontrado (winget install JRSoftware.InnoSetup)" }
    & $iscc /Q "/DAppVersion=$version" packaging\windows\installer.iss; Check "Inno Setup"
    Get-ChildItem dist/*.exe | ForEach-Object { Write-Host "Pronto: $($_.FullName)" -ForegroundColor Green }
}

if ($Run) {
    Step "Abrindo o app"
    Start-Process dist/SyntraStudio/SyntraStudio.exe
}
