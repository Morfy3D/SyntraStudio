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
- Desde 11/12/2026 grava a **luz** (modo, brilho, velocidade e cor) pelo botão "Gravar no teclado", ver "Formato decifrado" abaixo.
  Teclas (`D8`), macros e o resto da memória **nunca** são enviados.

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


## Luz no Syntra

A aba de luz do K619 (`syntra_studio/gui/k619_light.py`) já tem os 22 modos do software oficial (ordem e nomes do `Text/Portuguese/text.xml`), ajustes de cor/brilho/velocidade/direção e o teclado ABNT2 inteiro para selecionar e pintar tecla por tecla. O rascunho fica em `k619-luz.json`; a animação é uma aproximação (a mesma prévia do Ucal Pro); **só o botão "Gravar no teclado" envia algo**. O modo, brilho, velocidade e cor já são gravados (ver "Formato decifrado"); o Personalizado (cor por tecla) também grava, pelas páginas `CC`/`D0` (ver "Personalizado").

Teclas com LED: o desenho do Syntra segue a imagem do teclado enviada pelo usuário (ANSI; G1-G5 e M1-M4/MR redondos com anel aceso entram como pintáveis; botões redondos de mídia, indicadores, roda de volume e plaqueta só no desenho). As listas do software oficial (`ET/*.txt`, `Cartoon/*.txt`) citam só teclas de digitação, F1-F12, PrtSc/ScrLk/Pause, Ins..PgDn, setas e numérico, sem G/M: **não confirmado** que G/M acendem. Quais modos aceitam cor, velocidade e direção são **hipóteses** tiradas do Ucal Pro.


## Formato decifrado (11/12/2026, leitura real do teclado do usuário + `KeyboardDrv.exe` lido sem executar)

A leitura real está em `tests/fixtures/k619-leitura-real.txt`; `syntra_studio/k619_proto.py` tem o formato e `k619_hid.write_light` a gravação.

**Resposta de leitura** (ID 6, 0x408 bytes): `06 <op> <bloco> 00 00 00 00 00` + dados (os blocos úteis começam no byte 8).
**Gravação** = o mesmo relatório com o op de escrita (`0x03` para C6, `0x08` para C8, `0x04` para D8) e `HidD_SetFeature` de 0x408 bytes,
sem comando de "confirmar" depois (`KeyboardDrv.exe`, `0x446cd0`/`0x4470a0`).

### Bloco C6 (136 bytes úteis): perfil de luz
- `dados[0]` = perfil ativo (0). Cada perfil tem `0x7B` (123) bytes a partir de `dados[6]`; só o perfil 0 cabe nos 136 bytes.
- `rec[0:2]` = `5A A5`; `rec[6]` = 0 e **`rec[7]` = modo atual** (número da linha `LedOptN` do `Cfg.ini`, 1-21; **0 = desligado**).
  Leitura do usuário: `rec[7]` = 11 (Fluxo neon), que é `DefLedIndex=10` + 1 do `Cfg.ini`. É o que a função "trocar de modo" do software grava
  (`0x447230`: `rec[6]=0`, `rec[7]=índice`).
- `rec[22:24]` = `FF FF`; de `rec[24]` em diante, **um par de bytes por modo** (modo N em `rec[24 + 2(N-1)]`): `byte0 = (direção<<4) | cor`
  (cor 0-6 = posição na paleta do modo, 7 = colorido) e `byte1 = (velocidade<<4) | brilho` (velocidade 1-4, brilho 0-9). O par do modo 21
  fica sob a assinatura `5A A5` de `rec[64:66]`. Leitura do usuário: `07 39` (colorido, velocidade 3, brilho 9) quase em todos, `00 10` no
  modo 22 (desligado, brilho 0), `00 39` no modo 1 (cor 0).
- Quais controles cada modo aceita vem do `Cfg.ini` (`LedOptN`: velocidade, brilho, direção, colorido, cor). **Nenhum modo tem direção.**
  Sem velocidade: 1, 21, 22. Sem cor (sempre arco-íris): 3, 6, 15, 16, 17.
- O Syntra só troca `rec[6]`, `rec[7]` e os 2 bytes do modo escolhido; o resto volta como o teclado devolveu.

### Bloco C8: paleta (só escrita; o software não lê)
`08 C8 00 40 00 00 00` + 21 bytes zero + para cada modo 7 cores de R,G,B (21 bytes). O software reescreve a tabela inteira (as 7 cores padrão
`FF0000, 0000FF, 00FF00, 8000FF, FAC603, FA036A, FA00FA`) sempre que muda; o Syntra faz o mesmo e só põe a cor escolhida na posição 0 do
modo. Esta parte **não tem releitura** (não existe leitura da paleta no software oficial): a confirmação dela é visual.

### Personalizado (modo 21, cor por tecla): páginas CC e D0 (0.9.22.3, do disassembly, não testado)
- No `Cfg.ini`, `GaoshouIndex=20` (índice **a partir de zero**) é o `LedOpt21`, ou seja, o modo 21 "Personalizado". O mesmo vale para `DefLedIndex=10`
  ↔ `rec[7]=11` e `RGBOFFIndex=21` ↔ `LedOpt22`.
- O software troca para o Personalizado com `rec[6]=1`, `rec[7]=21` e `rec[8]=StartGp(0x20)+grupo` (grupo 0-4; a leitura real tem `rec[8]=0x20`). Para
  qualquer outro modo `rec[6]=0`. No Personalizado o C8 (paleta) não é enviado. O C6 é escrito **por último**.
- A imagem vai em duas páginas de dados: `09 CC 00 40 00 00 00` + 1024 bytes (`tabela[0:1024]`) e depois `09 D0 ...` (`tabela[1024:2048]`, a tabela tem
  1890 bytes e o resto é zero). A tabela são 5 grupos de 378 bytes; cada grupo tem 3 planos de 126 bytes (R, depois G, depois B).
- A posição de cada tecla dentro do plano é a linha × 21 + coluna (grade 21×6), o 9º campo `b` de cada `Kn=` do `[KEY]` do `Cfg.ini`. O Syntra
  escreve a mesma imagem nos 5 grupos (não se sabe qual grupo o teclado mostra). Tabela de nomes em `k619_proto.KEY_SLOTS`.
- O software nunca lê `CC`/`D0`: **não há como reler as cores**. O Syntra confere só o C6 (modo 21 e flag) depois de gravar e não consegue desfazer a
  imagem ("Voltar ao que estava" volta só o modo).
- **Limites**: G1-G5, M1-M4 e MR não têm posição de LED no `Cfg.ini` (ficam de fora e a tela avisa). O desenho do Syntra é ANSI e a placa do
  software oficial é ABNT2: `\`, Enter e os Shifts podem acender outra tecla ou nenhuma. Hipóteses não verificadas: a ordem dos planos R/G/B e qual
  grupo o teclado mostra.

### O que ainda não é gravado
- Teclas (`D8`), macros, teclas de jogo e perfis 1-4. A lista `WRITE_ALLOWED` de `k619_hid.py` aceita só C6, C8, CC e D0 (D8 e macros nunca).
- **Hipóteses**: que `rec[7] = 0` desliga a luz (`LedOpt22` tem índice 0 e o par do modo 22 é `00 10`) e que velocidade maior é mais rápida.
- **Não testado no teclado real**: a escrita foi feita a partir do disassembly e conferida contra a leitura; a primeira gravação no K619 do
  usuário ainda precisa ser vista. "Voltar ao que estava" devolve o C6 guardado (a paleta C8 não tem como ser lida de volta).
