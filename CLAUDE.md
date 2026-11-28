# Prisma RGB — contexto para o Claude Code

App próprio (Windows) para controlar o RGB dos periféricos do usuário. Comunicação com o usuário em **português (pt-BR)**, direto ao ponto.

## Situação atual (v0.3.0 publicada)

- **Drivers próprios** (Python, USB HID via `hidapi`): Razer BlackWidow V3 (`prisma_rgb/devices/razer.py`) e controladoras ARGB Nollie 1/8/16/32 (`prisma_rgb/devices/nollie.py`).
- **OpenRGB 1.1 embutido**: o núcleo do OpenRGB (detecção + ~200 famílias de drivers, sem Qt) é compilado como `prisma_openrgb.dll` (`native/`) e carregado via ctypes (`prisma_rgb/devices/openrgb.py`). O usuário **não quer depender do OpenRGB instalado/aberto**: foi uma decisão explícita.
- Interface PySide6 (`prisma_rgb/gui/app.py`), efeitos em software sincronizáveis (`effects.py`), CLI (`cli.py`), atualização automática pelo GitHub Releases (`updater.py`), instalador Inno Setup com opção de baixar o driver PawnIO.
- **Nunca foi testado com hardware real.** Os testes usam transporte USB falso e os "dispositivos de depuração" do próprio OpenRGB. **Prioridade nº 1 numa sessão local: testar com o BlackWidow V3 e a Nollie do usuário** (`.\scripts\build-windows.ps1 -Run`, depois ler `%APPDATA%\prisma-rgb\prisma-rgb.log`). O modelo exato da Nollie ainda não foi confirmado.

## Decisões do usuário

- **Só Windows.** Não gastar tempo com Linux/macOS (CI, empacotamento, udev).
- Licença **GPL-2.0-or-later** (necessária por embutir o OpenRGB).
- Razer e Nollie usam o driver próprio por padrão; os detectores equivalentes do OpenRGB são desligados (`Detectors` no `OpenRGB.json` do núcleo). Opção para inverter em *OpenRGB…*.
- Publicar versão = mudar `__version__` em `prisma_rgb/__init__.py` e enviar para a `main`; o workflow cria a tag `vX.Y.Z` e a Release com `PrismaRGB-Setup-X.Y.Z.exe`. Os apps instalados se atualizam a partir disso. Confirme com o usuário antes de publicar.

## Build local (Windows)

Pré-requisitos: Python 3.12, Visual Studio 2022 Build Tools (C++ + CMake), Inno Setup 6 (só para o instalador).

```powershell
.\scripts\build-windows.ps1              # testes + DLL do OpenRGB + dist\PrismaRGB\PrismaRGB.exe
.\scripts\build-windows.ps1 -Installer   # + dist\PrismaRGB-Setup-<versão>.exe
.\scripts\build-windows.ps1 -Run         # + abre o app
.\.venv\Scripts\python -m prisma_rgb --demo   # app do código-fonte, com dispositivos simulados
.\.venv\Scripts\python -m pytest -q
```

Feche o Razer Synapse e o software da Nollie antes de testar (disputam o USB).

## Armadilhas já resolvidas (não desfazer)

- **WMI no loader lock**: o OpenRGB conecta ao WMI num inicializador estático (`wmi.cpp`); numa DLL isso trava o processo ao carregar. `native/fetch_openrgb.py` aplica um patch documentado que remove isso, e a ponte chama `Wmi::init()` em `prisma_orgb_init()`. Se surgir outro travamento ao carregar a DLL, o passo "Diagnóstico de carregamento da DLL" do workflow usa o `cdb` para mostrar as pilhas.
- O núcleo precisa ser **biblioteca compartilhada** (os detectores se registram por objetos estáticos; numa lib estática o linker os descarta).
- `GenesisXenon200Controller.cpp` é incluído por outro `.cpp` no OpenRGB: excluído do CMake. `qt/hsv.h/.cpp` é C puro: copiado via shim.
- A ponte só usa a **API pública** do `RGBController` 1.1 (membros são protegidos). Os dados dos dispositivos saem no formato binário do protocolo SDK v4 e são lidos por `parse_controller`.
- O núcleo é um singleton C++: inicializa **uma vez por processo** (`Manager._ensure_openrgb`) e só encerra na saída. Não ler a lista de controladores enquanto `is_detecting()`.
- `EffectEngine.set_job(dev, None)` espera o quadro em andamento (tick lock): necessário antes de redimensionar zonas ou recriar dispositivos.
- Os módulos `.bin` do PawnIO precisam ficar **ao lado do `PrismaRGB.exe`** (não em `_internal`).
- No Windows, ler/escrever arquivos e subprocessos sempre com `encoding="utf-8"` (o padrão é cp1252).
- Na versão empacotada, o app usa instância única (QLocalServer) e log em `%APPDATA%\prisma-rgb\prisma-rgb.log`.

## Ideias pendentes

- "Iniciar com o Windows" como administrador (tarefa agendada) para RAM/placa-mãe via PawnIO.
- Confirmar o layout de teclas do BlackWidow V3 ABNT2 (os rótulos em `razer.py` são aproximados, ANSI).
- Assinatura digital do instalador (hoje o SmartScreen avisa).
