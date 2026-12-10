# Redragon Horus K619 RGB (K619W-RGB)

Análise **estática** (nada foi executado) dos arquivos enviados pelo usuário em 10/12/2026.

## O que está confirmado

- Instalador `Redragon_K619-RGB_K619W-RGB__Brazil_Setup_V1.6.6_20220728.exe` (Inno Setup, aberto com `innoextract`).
  O `app/Cfg.ini` traz `Title=Redragon K619-RGB`, **`VID= 0x258A`** e **`PID= 0x0049`**. É o ID que o Syntra usa para
  reconhecer o teclado (`inventory.KNOWN_USB`), além do nome "K619" no Windows (`inventory.NAME_RULES`).
- Mesmo VID do Ucal Pro (`258A:010C`), mas PID e software diferentes: o K619 **não** usa o driver do Ucal.
- O software oficial é `KeyboardDrv.exe` + `Lowerdev.dll` (a camada USB). Pelo `Cfg.ini`: layout com teclas G1–G5 e M1–M4
  no desenho (`rcKB`), 20 efeitos de "Gaoshou" (jogo), `DefLedIndex=10` e `LEDParam` (pares `07,29`).
- `Update_KB_..._USB_BYK916_20220707_V0103...exe` é um atualizador de firmware ("BYK916", teclado 8537). Não tem VID/PID em
  claro; **não deve ser executado** nem usado como referência de protocolo sem análise própria.

## O que o Syntra faz hoje

- Reconhece o teclado (card "Redragon Horus K619 RGB", foto em `assets/devices/redragon-k619.png`) e dá a ele as funções de
  software do Windows: Tecla de Aderência, travas, macros e auto clique.
- **Não envia nada ao teclado**: o protocolo de luz (relatórios HID, memória do controlador) não foi mapeado.

## Próximo passo, se for controlar a luz

Ler `Lowerdev.dll`/`KeyboardDrv.exe` estaticamente (formato dos relatórios e checksums) e só então escrever, com leitura
antes, lista branca e releitura, como foi feito no mouse M686. Não gravar palpite.

## Análise estática do `KeyboardDrv.exe` (10/12/2026, nada executado)

### Funções do software oficial (lidas em `Text/en/text.xml`)
- Páginas: atribuição de teclas, editor de macros, multimídia, idioma; perfis (criar, renomear, apagar, importar, exportar; "mantenha ao menos um perfil").
- Luz: **22 modos** (`Fixed_on`, `Respire`, `Rainbow`, `Flash_away`, `Raindrops`, `Rainbow_wheel`, `Ripples_shining`, `Stars_twinkle`,
  `Shadow_disappear`, `Retro_snake`, `Neon_stream`, `Reaction`, `Sine_wave`, `Retinue scanning`, `Rotating windmill`,
  `Colorful waterfall`, `Blossoming`, `Rotating storm`, `Collision`, `Perfect`, `Self-define`, `OFF`), com brilho, velocidade, direção,
  cor básica/RGB/"colorido" e luz personalizada por tecla.
- **Modo música** (a luz acompanha o som do sistema): ganho, suavidade, efeito, cor/colorido, 10 estilos.
- **Modo jogo**: 5 conjuntos definíveis (`Define1`–`Define5`, listas de teclas em `Cfg.ini`).
- Teclas: função de tecla, combinação, multimídia (play/pause, anterior, próxima, volume, mudo, calculadora, e-mail, navegador…),
  macros com repetição, tecla de fogo; "tecla com borda tem função personalizada".

### Transporte (confirmado no disassembly)
- `Lowerdev.dll` é a mesma camada do mouse M686 (`OpenHidDevice`, `SetFeature`, `GetFeature`, `GetInputReport`, `GetVersionNumber`).
- O `KeyboardDrv.exe` abre **três coleções HID** pela página de uso `0xFF00` (uma delas também a página `0x0C`, consumer), escolhidas por
  um filtro de tamanho do relatório (valores comparados: `0x408`, `6`, `3`, `0x17E`); `m_hDevice`, `m_hCmd`, `hMedia`, `m_hMusic` são
  os handles (strings do log).
- Envio (`0x446a30`): monta `[ID do relatório][payload]` e chama `SetFeature` até 3 vezes com pausa de 100 ms; leitura (`0x446ac0`)
  usa `GetFeature` com o mesmo ID. IDs vistos: **5** (canal de comandos, payload de 8 bytes; a rotina `0x446bd0` "GetPassword" envia
  `05 81 …`) e **6** (dados, payload de `0x407` = 1031 bytes).
- Ao contrário do mouse, **não** há checksum `0x55 − soma` de 17 bytes nesse caminho.

### Mapa dos blocos (disassembly; **hipótese** sobre o significado, o formato dos pedidos está confirmado no código)
- Coleções: página `0xFF00`, uso 1; o filtro compara o **Feature Report** (`HIDP_CAPS`): 6 bytes = comandos (ID 5), `0x408` = dados (ID 6),
  `0x17E` = música (ID 8: `08 0A 7A 01` + 0x17A bytes).
- Leitura de bloco: `05 <op> <bloco> 00 00 00 00` pelos comandos, 20 ms depois `GetFeature` do relatório 6; a resposta repete o `op`.
  Blocos vistos: `0xC6` (136 bytes; op leitura `0x83`, op escrita `0x03`; o software lê, altera bytes de uma tabela de perfis e regrava),
  `0xD8` (1024 bytes; leitura `0x84`, escrita `0x04`), `0xC8` (op `0x08`, índice até `0x3EB`), op `0x09` e op `0x05` (páginas de 1 KB).
- A escrita monta `[ID 6][op][bloco][00 40 00 00 00]` + os bytes. **O que cada byte significa (modo de luz, cor, teclas, macros) ainda
  não foi decifrado.**
- O Syntra tem `syntra_studio/k619_hid.py`: só lê `0xC6` e `0xD8` (botão **Ler do teclado**, com confirmação, salvando um arquivo
  `k619-leitura-*.txt`). Ele recusa montar qualquer op sem o bit `0x80` (só leitura).

### O que falta (e por que nada é enviado ao teclado)
- Decifrar os comandos do ID 5 (qual código grava modo/cor/velocidade, perfis, teclas e macros) e o formato das páginas de 1031 bytes
  do ID 6. Sem isso qualquer escrita seria palpite, e escrever páginas de memória erradas pode deixar o teclado sem teclas.
- Próximo passo seguro: ler os comandos de **leitura** (sem gravar), comparar com uma leitura real do teclado e só então gravar com lista
  branca, releitura e backup, como no M686.


## Luz no Syntra (rascunho)

A aba de luz do K619 (`syntra_studio/gui/k619_light.py`) já tem os 22 modos do software oficial (ordem e nomes do `Text/Portuguese/text.xml`), ajustes de cor/brilho/velocidade/direção e o teclado ABNT2 inteiro para selecionar e pintar tecla por tecla. É só rascunho salvo em `k619-luz.json`; a animação é uma aproximação (a mesma prévia do Ucal Pro) e **nada é enviado ao teclado**. A gravação só entra depois que os blocos `0xC6`/`0xD8` forem decifrados com uma leitura real, com lista branca, releitura e backup.

Teclas com LED: o desenho do Syntra segue a imagem do teclado enviada pelo usuário (ANSI; G1-G5 e M1-M4/MR redondos com anel aceso entram como pintáveis; botões redondos de mídia, indicadores, roda de volume e plaqueta só no desenho). As listas do software oficial (`ET/*.txt`, `Cartoon/*.txt`) citam só teclas de digitação, F1-F12, PrtSc/ScrLk/Pause, Ins..PgDn, setas e numérico, sem G/M: **não confirmado** que G/M acendem. Quais modos aceitam cor, velocidade e direção são **hipóteses** tiradas do Ucal Pro.
