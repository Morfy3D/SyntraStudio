# Rapoo VT9 PRO

Mouse sem fio da Rapoo (VID USB `24AE`). O usuário enviou o instalador **Rapoo Game Dev Driver 1.6.29** (`RapooGameDevDriver_Setup_1.6.29_20251011.exe`, NSIS) e a foto do mouse (10/12/2026).

## Como foi lido (nada foi executado)

- O instalador foi aberto só como arquivo: o cabeçalho NSIS desse build tem um prefixo de 16 bytes antes do deflate, e o 7-Zip não o abre; um extrator próprio (`deflate` em Python) leu a tabela de entradas e os 913 arquivos.
- O executável do software (`RapooGameDev.exe`, 55 MB, PE32 Qt/C++ sem símbolos) traz como recursos Qt, em `qCompress`, um `<modelo>DefaultConfig.json` e um `<modelo>Layout.json` por mouse. É deles que vêm os IDs, as variantes, as taxas de polling e a lista de funções abaixo.
- **Não foram usados nem executados:** `FirmwareExe.exe`, `nrfutil.exe`, `blhost.exe`, os `*_Update` (firmware) nem o instalador.

## IDs USB (`rapoo_model.PIDS`)

| PID | Variante | Conexão | Observação |
|---|---|---|---|
| `418A` | VT9 PRO (1000 Hz) | cabo | mesmo PID do V300PRO no software |
| `185A` | VT9 PRO (1000 Hz) | receptor 2.4G | mesmo PID do receptor do V300PRO |
| `1601` | VT9 PRO 4K (até 4000 Hz) | receptor 2.4G | mesmo PID do V300PRO 4K |
| `4146` | VT9 PRO Mini | cabo | |
| `1616`, `1861` | VT9 PRO Mini | receptor 2.4G | |
| `4400` | VT9 PRO HSDM (até 8000 Hz) | cabo | mesmo PID do VT9 Air HSDM |
| `1200` | VT9 PRO HSDM (até 8000 Hz) | receptor 2.4G | mesmo PID do receptor do VT9 Air HSDM |
| `4411` | "VT9 PRO 4K" do software, mas lista até 8000 Hz | cabo | |
| `1211` | idem | receptor 2.4G | |

**Hipótese de nome:** vários PIDs repetem em outro modelo da Rapoo no mesmo software (V300PRO, VT9 Air). O Syntra chama todos de "Rapoo VT9 PRO" porque é o que o usuário tem; o aviso aparece na página.

**Provável mouse do usuário:** o card "Teclado Genérico" `24AE:1200` que apareceu no outro PC dele (print de 10/12/2026) é o PID do **receptor** do VT9 PRO HSDM. O receptor expõe interface de teclado além da de mouse, por isso virava "Teclado Genérico". `KNOWN_USB` vale antes da classe do Windows, então agora ele vira o card do mouse. (O ID real que o usuário vai ver no PC dele ainda não foi confirmado.)

## O que o software oferece (`hasLight: false` em todas as variantes VT9 PRO)

- **Sem luz controlável:** o brilho da foto é arte de marketing; não há aba de luz.
- **DPI:** 7 estágios, 50 a 26000, passo 50 (`dpi.number/minValue/maxValue/stepValue`); valores de fábrica 400, 800, 1200, 1600, 3200, 6400, 26000; estágio atual de fábrica = 4º; X e Y separados (`openDPIXY`).
- **Polling:** 125/250/500/1000 (clássico, Mini); +2000/4000 (4K); +8000 (HSDM).
- **LOD:** `silentHeight` 0/1 = 1 mm/2 mm (`optionalValue`), mais um ajuste fino de 10 a 20 (`newMinValue/newMaxValue`, unidade presumida 0,1 mm).
- **Outros:** `sleepTime` (30 clássico, 10 HSDM), `keyDownDelay`/`keyUpDelay` (3), `straightLine`, `corrugation`, `motionSyn` (ligado), `sensorAngle` (0), `support8k`.
- **Botões** (`key` do layout → função de fábrica `funcIndex`): 0 esquerdo (9), 1 direito (11), 2 meio (10), 5 DPI+ (39), 6 DPI− (40), 7 avançar (12), 8 voltar (13), 11 roda para cima (37), 12 roda para baixo (38), 13 botão DIY (36). Funções oferecidas (`baseFunctions`): esquerdo, direito, meio, avançar, voltar, sniper (26), disparo (27), alternar DPI (36), DPI+ (39), DPI− (40), trocar macro (41).
- **Macros:** até 2720 bytes (`MaxMacroLenth`).
- **Parear** (`hasPair`) e **restaurar** (`hasRestore`) existem no software; o Syntra não os implementa (parear e firmware não são rascunho: um byte errado pode inutilizar o mouse).

As faixas e unidades de `sleepTime`, `keyDownDelay`/`keyUpDelay` e `sensorAngle` **não aparecem nos JSONs** (só o valor de fábrica); as caixas do Syntra usam faixas presumidas e dizem isso na tela.

## Protocolo (não decifrado)

O executável usa `HidD_SetFeature`, `HidD_GetFeature`, `HidD_SetOutputReport` e `HidD_GetInputReport`, todos chamados por uma única camada (métodos virtuais de uma classe de dispositivo HID na vtable em `0x3070b50` do PE). A camada de comandos de cada modelo (`FDeviceVT9PRO*`, nomes por RTTI) é quem monta os pacotes; **os bytes dos comandos não foram lidos**. Sem isso, o Syntra não lê nem grava nada neste mouse. Próximos passos: seguir as chamadas virtuais da vtable até os métodos `write…` (`wirteSleepTime`, `wirteMotionSyn`, `wirteKeyDownDelay`…) e achar o formato do pacote e o do pedido de leitura; só gravar depois de uma leitura real do mouse do usuário bater com o que foi decifrado (lista branca, releitura, cópia de segurança), como no M686.

## No Syntra

`syntra_studio/rapoo_model.py` (sem Qt: IDs, variantes, `Draft` de um perfil, `Library` com até 10 perfis, macros com eventos), `syntra_studio/gui/rapoo_view.py` (o mouse desenhado), `rapoo_widgets.py` (barras de DPI, captura de combinação, gravador de macro) e `rapoo_panel.py` (a página). Foto: `assets/devices/rapoo-vt9-pro.png` (da foto enviada, recortada), ligada por `usb:24AE:<PID>` e `contem:VT9 PRO`.

A página segue o estilo da do controle: desenho à esquerda, abas à direita (DPI, Botões, Desempenho, Macros, Perfis, Dispositivo); em janela estreita (< 1000 px) o desenho vai para cima e as abas para baixo.

- **Desenho**: a foto com áreas clicáveis em coordenadas normalizadas (esquerdo, direito, roda em três zonas — subir/meio/descer —, DPI +/−, dois laterais). Clicar numa área escolhe o botão na aba Botões. Frente (foto) e **costas** ficam lado a lado na mesma tela; as costas são um esquema ilustrativo (o software não traz foto nem a posição do botão DIY). **Presunção:** o lateral de cima (mais perto dos dedos) é Avançar e o de baixo Voltar; o modo de teste ajuda a conferir.
- **Animação**: transição de brilho ao passar o mouse, anel que pulsa no botão escolhido, ponto que pulsa na taxa de polling (decoração: o Syntra não lê a taxa real) e barras de DPI que crescem. O temporizador para sozinho com a janela inativa, minimizada ou a página escondida.
- **Testar botões**: usa só os eventos do Qt dentro do desenho (esquerdo, direito, meio, lateral Voltar/Avançar, roda). DPI +/− e o botão DIY o mouse trata sozinho e nunca chegam ao Windows, então não acendem. Não há leitura em segundo plano.
- **Botões**: funções do software + "Combinação de teclas" (captura Ctrl/Shift/Alt/Win + tecla) + "Botão desativado" + macro.
- **Macros** (textos do software): repetir N vezes, enquanto segurar, clique liga/outro desliga; ignorar atraso entre eventos/repetições; atraso inicial; nomes únicos. A gravação capta só as teclas apertadas dentro do Syntra. O codec de bytes dos macros no mouse é desconhecido: a tela mostra a **contagem de eventos** (limite 200 do Syntra), não bytes usados.
- **Perfis**: o rascunho antigo (um só) vira o perfil "Padrão"; o ativo é o que se edita.
- **Dispositivo**: mostra só a conexão deduzida do ID USB. Bateria, firmware do mouse/receptor e quilometragem aparecem como "não lido"; parear, acordar e restaurar de fábrica ficam desligados (mexem no firmware/memória). O "OTA 8000 Hz" do software é atualização de firmware e o Syntra não a oferece.

O rascunho fica em `ui.json` (`devices["periph:..."]["rapoo"]` = `{"profiles": [{"name", "draft"}], "active"}`) e o perfil ativo pode ser exportado/importado. **Nada é enviado ao mouse.**
