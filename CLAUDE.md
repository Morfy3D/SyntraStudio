# Syntra Studio — contexto para o Claude Code

App próprio (Windows) para controlar o RGB dos periféricos do usuário. Comunicação com o usuário em **português (pt-BR)**, direto ao ponto.

## Situação atual (código 0.7.4 em desenvolvimento)

- **Todos os dispositivos vêm do OpenRGB 1.1 embutido.** Decisão do usuário em 27/11/2026: os drivers próprios do Razer e da Nollie foram removidos.
- **OpenRGB 1.1 embutido**: o núcleo do OpenRGB (detecção + ~200 famílias de drivers, sem Qt) é compilado como `prisma_openrgb.dll` (`native/`) e carregado via ctypes (`syntra_studio/devices/openrgb.py`). O usuário **não quer depender do OpenRGB instalado/aberto**: foi uma decisão explícita.
- **SuperFrame Isengard**: dispositivo de telemetria independente do OpenRGB/iCUE. Detecta o adaptador CH340 `1A86:7523`, usa o snapshot do `FanService` e permite selecionar separadamente temperatura, RPM da bomba e RPM das fans. Os dois campos RPM mostram o inventário completo porque o LHM pode classificar a bomba como `Fan`. Apelidos de fans e componentes são compartilhados entre as páginas. O intervalo de atualização do display é configurável entre 0,5 e 10 segundos (padrão 1 s) e persistido em `isengard.display_refresh_interval`. A versão 0.7.2 implementa transmissão serial experimental pelo CH340 `1A86:7523`, 115200 8N1, frame `01 01` + temperatura ×10 + bomba RPM + fans RPM (16-bit big-endian), ACK `0x21` e keepalive `02 01 00`/69 s. A referência pública foi testada em Isengard Smart 240 mm; a variante SF-W360B-S de 360 mm precisa de teste físico. O envio só roda com os três sensores selecionados, pode ser pausado na UI e não altera PWM/RGB. Não mover o Isengard para `Device`/OpenRGB e não alterar a integração Corsair para adicioná-lo.
- **Temperatura da memória RAM**: o `FanService` habilita `Computer.IsMemoryEnabled` no LibreHardwareMonitor 0.9.6. Os sensores DIMM com temperatura acessível via SPD entram no mesmo inventário de temperaturas usado pela página Fans e pelo Isengard; a disponibilidade depende do sensor térmico e do acesso SMBus/SPD.
- **Painel de sensores personalizável**: layout persistido em `config.fans.sensor_dashboard`. Os cartões de componentes podem ser arrastados sobre outros para agrupar, separados, minimizados, reordenados, dimensionados em 1–3 colunas e coloridos individualmente. As cores dos sensores de cada componente seguem a cor personalizada.
- **Redragon Ucal Pro**: toda edição de iluminação fica em rascunho. `UcalProDevice.set_frame` nunca escreve no USB; `Manager.apply` ignora o Ucal para evitar gravações em inicialização/perfis. Só o botão "Gravar na memória do teclado" chama `store_frame`/ `store_global`, que enviam uma transação HID pontual para a memória do controlador. A calibração faz gravações pontuais de teste e restaura o último padrão gravado ao terminar. Não reintroduzir atualização automática/loop de envio.
- Interface PySide6 "Syntra Studio" em `syntra_studio/gui/` (`app.py` janela, `pages.py` telas, `widgets.py` componentes, `theme.py` temas, `store.py` perfis e preferências, `worker.py` fila de hardware). Direção "mesa de luz" aprovada pelo usuário: janela sem moldura com barra de título própria (tema + sino de atualizações), lateral com "Todos os dispositivos" + aparelhos com faixa de luz ao vivo, editor único (`editor.py`) reaproveitado em Todos/aparelho/saída. Cada saída tem nome, tipo, nº de LEDs e efeito próprio opcional (`DeviceSettings.zones`); nome/ícone dos aparelhos ficam em `ui.json`. Qt puro (o usuário recusou QtWebEngine), efeitos em software sincronizáveis (`effects.py`), CLI (`cli.py`), atualização automática pelo GitHub Releases (`updater.py`), instalador Inno Setup com opção de baixar o driver PawnIO.
- Hardware do usuário: Razer BlackWidow V3 (`1532:024E`), **Nollie 8CH `16D2:1F01`** (firmware original, serial `CDAB1F9262BC4EFA`), RTX 3080 Gainward Phoenix e placa-mãe MSI MPG B550 Gaming Plus. Falta confirmar cores e efeitos no hardware real pelo OpenRGB.

## Decisões do usuário

- **Só Windows.** Não gastar tempo com Linux/macOS (CI, empacotamento, udev).
- Licença **GPL-2.0-or-later** (necessária por embutir o OpenRGB).
- Tudo pelo OpenRGB embutido, sem servidor nem porta. `write_openrgb_settings` religa os detectores de Razer/Nollie que versões antigas desligavam, e o manager migra `zone_sizes["nollie:<serial>"]` para o id novo.
- Pedido só de interface: mexer apenas em `syntra_studio/gui/`.
- Publicar versão = mudar `__version__` em `syntra_studio/__init__.py` e enviar para a `main`; o workflow cria a tag `vX.Y.Z` e a Release com `SyntraStudio-Setup-X.Y.Z.exe`. Os apps instalados se atualizam a partir disso. Confirme com o usuário antes de publicar.

## Build local (Windows)

Pré-requisitos: Python 3.12, Visual Studio 2022 Build Tools (C++ + CMake), Inno Setup 6 (só para o instalador). No PC do usuário já estão instalados via winget (o Inno Setup por usuário, em `%LOCALAPPDATA%\Programs`).

```powershell
.\scripts\build-windows.ps1              # testes + DLL do OpenRGB + dist\SyntraStudio\SyntraStudio.exe
.\scripts\build-windows.ps1 -Installer   # + dist\SyntraStudio-Setup-<versão>.exe
.\scripts\build-windows.ps1 -Run         # + abre o app
.\.venv\Scripts\python -m syntra_studio          # app do código-fonte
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
- Os módulos `.bin` do PawnIO precisam ficar **ao lado do `SyntraStudio.exe`** (não em `_internal`).
- No Windows, ler/escrever arquivos e subprocessos sempre com `encoding="utf-8"` (o padrão é cp1252).
- Na versão empacotada, o app usa instância única (QLocalServer) e log em `%APPDATA%\syntra-studio\syntra-studio.log`.

- **Caminho com acento** (`C:\Users\Usuário`): o CL.exe não abre arquivos nesse caminho e a saída estruturada do MSBuild quebra (MSB8084). O `build-windows.ps1` compila o núcleo pela unidade `P:` (`subst`) e com `/p:UseStructuredOutput=false`.
- No PowerShell 5.1, não redirecionar a saída do build com `2>&1`: com `$ErrorActionPreference = "Stop"`, os avisos do pip viram erro.
- Modo demonstração removido a pedido do usuário (27/11/2026).
- O teste de integração do núcleo usa só os dispositivos "Debug …": antes ele mandava cores para o primeiro teclado real.
- **iCUE + OpenRGB**: se o núcleo abrir o Commander Core, o keepalive dele briga com o iCUE e as fans não acendem pelo SDK. `write_openrgb_settings(corsair_off=True)` desliga a lista completa `devices/corsair_detectors.json` antes do núcleo iniciar; se o núcleo já abriu um Corsair na sessão, o app mostra "Reiniciar o Syntra".
- `ICueDevice.set_frame` e `UcalProDevice.set_frame` nunca levantam exceção: o motor larga de vez um aparelho que levanta erro.
- Ucal Pro: grade do firmware 21x6 por coluna (slot = 6*coluna + linha). Alterações são somente prévias locais; somente o botão explícito grava uma imagem na memória do controlador. Não reintroduzir thread de envio automático ou gravação a cada alteração.
- Capas dos jogos: carregadas e reduzidas fora da thread da interface (na hora de desenhar travavam a animação dos cards). Fora da Steam, a arte vem do catálogo público da Microsoft Store (`covers.MS_APPS`).
- **Sempre administrador** (0.6.0): `uac_admin=True` no spec. O instalador abre o app com `shellexec` (sem isso, erro 740). A chave Run não abre app elevado: o instalador grava um pedido nela e o app troca por tarefa agendada `/RL HIGHEST` (`autostart.migrate`).
- Camadas do teclado (`layers.py`): teclas lidas por GetAsyncKeyState e casadas pela posição física (scan code), porque os nomes do OpenRGB seguem o teclado americano e os do Ucal as legendas ABNT2 (`zone.naming = "abnt"`).

- **Overlay** (0.8.0): MSI Afterburner/RTSS são fechados. FPS por ETW em Python (`fps.py`, eventos Present_Start do DXGI/D3D9, sem injeção; precisa de admin). Sensores pela LHM (`fans.Metric`). Janela Qt transparente, clique atravessa, reafirma topmost a cada 250 ms; atalho Ctrl+Shift+O por GetAsyncKeyState. Baixar/rodar o PresentMon.exe foi bloqueado pelas permissões, por isso o ETW próprio. Com o RTSS aberto, o texto vai para a memória compartilhada documentada dele (`rtss.py`, `RTSSSharedMemoryV2`, posição 1+ porque a 0 é do Afterburner): aparece até em tela cheia exclusiva. O Qt chama os monitores pelo modelo (não `\.\DISPLAYn`): o monitor do jogo é achado pela posição.

- **DLL do Chroma** (0.8.2, método avançado com risco de ban, opt-in no card do jogo): `native/chroma_wrapper/syntra_chroma.c` vira `RzChromaSDK64.dll` (CRT estático, só KERNEL32) e vai para a pasta do jogo; repassa os efeitos por `Local\SyntraStudioChroma` (a DLL cria, o Syntra elevado abre). `chroma_wrapper.install/uninstall` guardam a original como `.syntra-backup`. Só 64 bits. Jogos que conferem a assinatura da Razer ignoram a DLL.

- **ROUND5 (LCD do WC), estrutura**: `round5_model.py` (sem Qt) guarda migração de `config.round5` (schema 2), rotação só no WC (`rotation_lcd`, espelhada em `rotation` para versões antigas) e só na prévia (`rotation_preview`), playlists de mídia por jogo (`game_media`, `game_media_enabled`, `resolve_playlist` + `PlaylistCursor`, jogo vindo de `GameService.current_game()`) e o catálogo de widgets de sensor (`SENSOR_KINDS`, mesmas leituras do overlay). `gui/lcd/frames.py` faz recorte/rotação/JPEG e `gui/lcd/layout_canvas.py` o editor arrastável. O caminho de reprodução/envio (GIF/vídeo/imagem → quadro → LCD) continua em `gui/round5_page.py`.
- **Mídia por jogo no LCD** (RGB ON GAME): `gui/lcd/game_media.py` tem o `GameMediaController` (QTimer de 500 ms na `Round5Page`; usa `GameService.current_game()`, só age com `game_media_enabled` e o LCD detectado, chama `_media_selected`/`_send_selected` da página sem duplicar o envio) e o `GameMediaEditor` (bloco "Mídia no LCD ROUND5" em `GameDetail`; interruptor geral em `GamesPage`). A mídia padrão fica em `last_media_before_game` enquanto uma mídia de jogo está no LCD (recuperação se o app cair). Usuário que troca/para/pausa durante o jogo assume o controle até o jogo fechar.

- **Editor e perfis do WC** (0.9.0): abas Perfis (galeria) e Editor na `Round5Page`. Elementos do editor em `round5_model.ELEMENTS` (texto, dados, barra, arco, mídia, bloco de cor, gráfico); formas não-texto são `layout_canvas.ShapeItem` (alças para redimensionar, giro, faixa min/max, trilha, preenchimento gradiente/segmentado/uma cor). Perfis em `config.round5.themes` (`save_theme`, `theme_for_game`; um perfil por jogo) com miniatura em `<mídia>/themes/<id>.png`. O interruptor "Funcionar com RGB ON GAME" (`game_media_enabled`) fica no cabeçalho do WC; com ele ligado, o `GameMediaController` aplica o perfil ligado ao jogo aberto e devolve perfil/quadro/mídia de antes ao fechar. A playlist por jogo antiga continua no modelo, mas não tem mais tela.

- **Controles** (0.10.0): `gamepad.py` (puro: parse DualSense USB 0x01/BT 0x31/BT simples, DS4, XInput; relatório de saída USB 0x02 de 48 bytes e BT 0x31 de 78 bytes com CRC32 seed 0xA2; gatilhos 0x05/0x21/0x25/0x26; marca por VID/PID), `gamepad_win.py` (ctypes: HID aberto compartilhado com OVERLAPPED, HidP para genéricos, XInput 1.4 ordinal 100), `gamepads.py` (`GamepadService`: thread de detecção a cada 2 s + XInput a 60 Hz, uma thread de leitura por controle HID; no BT lê o Feature 0x05 para ligar o relatório completo). Ajustes por controle em `ui.json` → `devices[<id>]["pad"]` (light sync/color/off, color, players, mute, tl/tr). A barra de luz é `devices/dualsense.DualSenseLight` (entra em Todos os dispositivos; o manager tira a cópia "DualSense" do OpenRGB). Lateral: itens `pad:<id>`, página `gui/gamepad_page.py` (desenho ao vivo PS/Xbox/genérico). Sem hardware nos testes: só dados simulados.

- **Correção de drift e controle virtual** (pedido de 04/12/2026): `gamepad.apply_drift` (centro calibrado + zona morta radial com reescala + alcance; zona dos gatilhos) e `suggest_calibration` (2,5 s com o analógico solto). Ajustes em `devices[<id>]["pad"]["drift"]` = {on, l, r, lt, rt}. **Regra do usuário: o controle virtual só existe com a correção de drift ligada.** `vpad.VirtualPads`: Xbox 360 virtual pelo ViGEmBus (`assets/vigem/ViGEmClient.dll` x64, do vgamepad 0.2.0, MIT), alimentado a cada leitura (`GamepadService._feed_virtual`); a vibração do jogo volta ao controle real (`_game_rumble`). O HidHide esconde o controle real (instance path de `gamepad.instance_id`; Syntra registrado com `--app-reg`); o que foi escondido fica em `hidhide.json` e `restore_hidden()` desfaz na abertura/saída/correção desligada. O slot XInput do virtual é o slot **novo** que aparece logo após criá-lo (`VirtualPads.pending/assign`): o `get_user_index` do ViGEm responde o slot do controle real logo após criar, e confiar nele causou loop de desconexão (04/12/2026). Trava: se o real cair 2x em 60 s logo após criar o virtual, o virtual fica pausado na sessão (`_drift_blocked`; desligar/ligar a correção limpa). ViGEmBus e HidHide instalam pelo winget (`ViGEm.ViGEmBus`, `Nefarius.HidHide`) em Ajustes > Drivers e programas. Genéricos (DirectInput) não ganham controle virtual. Testado no PC do usuário com Xbox Series X|S por Bluetooth (sem HidHide instalado).

- **Funções especiais do DualSense** (pedido de 04/12/2026): giroscópio/acelerômetro (`PadState.gyro/accel`, `MotionView`), segundo dedo do touchpad; volumes de alto-falante/fone/microfone, saída de áudio (`audio_path`) e microfone mudo no relatório de saída (o botão de mudo alterna o microfone, como no PS5: `GamepadService.toggle_mic`). Hápticos/alto-falante pelo áudio USB de 4 canais (canais 3-4 = atuadores): `audio_win.py` (WASAPI por ctypes; estruturas de formato com `_pack_ = 1`) e `pad_audio.py` (padrões de teste, loopback do som do PC → passa-baixas → atuadores; não roda se o controle for a saída padrão). Só USB. DualSense Edge: Fn/pás → tecla (keybd_event) ou botão de controle (só pelo controle virtual, ou seja, com a correção de drift ligada). Perfis por jogo em `pad["games"][<id do jogo>]` (chaves `gamepad.PROFILE_KEYS`), escolhidos pelos jogos abertos (`GameService.snapshot().running`) a cada 2 s.

## Ideias pendentes

- "Iniciar com o Windows" como administrador (tarefa agendada) para RAM/placa-mãe via PawnIO.
- Assinatura digital do instalador (hoje o SmartScreen avisa).
- Controles: testar no hardware real (DualSense USB/Bluetooth, Xbox, GameSir); SDL GameControllerDB para nomear botões de controles DirectInput (hoje numerados).
