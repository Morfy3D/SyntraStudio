# Redragon K673WB-RGB-PRO (Ucal Pro) — engenharia reversa

Instalador analisado **estaticamente** (nunca executado): `Redragon K673WB-RGB-PRO Setup v2.0 20240914(1).exe`,
SHA-256 `5f6a20626bd6c2c14c9864d7106f375d15ebb4a6b50dcf42b2aa9ea8bbf78e29` (confere), Inno Setup 5.3.3,
extraído com `innoextract`. `OemDrv.exe` é PE x86 nativo (MFC), sem empacotamento.
Níveis: **Confirmado** = no pacote do fabricante ou nas capturas do teclado do usuário; **Corroborado** = só em
OpenAula/K673 Control; **Hipótese** = precisa de captura/teste físico.

## Arquivos relevantes (SHA-256, 16 primeiros hex)

| Arquivo | SHA-256 |
|---|---|
| `app/InitSetup.dll` | `72f5cfe575253eaf…` |
| `app/skins/mak.skn` | `d2f5e65d00fa2338…` |
| `app/appico.ico` | `198d4e89686b1ee8…` |
| `app/Dev/kb/KB.ini` | `c80a2b5b37305b31…` |
| `app/Dev/kb/ET/stream_h.txt` | `a56e6b83dad51a6f…` |
| `app/Dev/kb/ET/flower.txt` | `fa9ab48b7b9feab1…` |
| `app/Dev/kb/ET/audiobar.txt` | `94d31fe20dbe2d75…` |
| `app/Dev/kb/ET/happy.txt` | `5cc866006af73283…` |
| `app/Dev/kb/Cartoon/breath_unit.txt` | `06fff4748ed2b43d…` |
| `app/Dev/kb/Cartoon/paoma_unit.txt` | `976af059fc990c3d…` |
| `app/Dev/kb/Cartoon/fixon_unit.txt` | `635eef89667aceeb…` |
| `app/Dev/kb/Cartoon/wheel_unit.txt` | `8824c336128f46ff…` |
| `app/Text/sc/text.xml` | `3b657bd089a11d59…` |
| `app/Text/en/text.xml` | `86e25655d45740e6…` |
| `app/Text/Braz/text.xml` | `8884792df0b7bc9b…` |
| `app/uninstall.dll` | `92fcf01ada5cdb2f…` |
| `app/OemDrv.exe` | `05f9873a46e096b7…` |
| `app/Cfg.ini` | `1c966d934e799e25…` |
| `localappdata/BYCOMBO4/lang.ini` | `2f18e5bb2c1c90b8…` |

## Protocolo

| Item | Valor | Nível | Evidência |
|---|---|---|---|
| VID:PID cabeado | 258A:010C (receptor 2.4G 3554:FA09) | Confirmado | `KB.ini [OPT]` |
| Identidade (0x82, página 1, len 6) | resposta bytes 8..13 = `03 00 00 00 01 89` | Confirmado | `KB.ini` `Psd=3,0,0,0,1,89`; `OemDrv.exe` 0x48dc83 monta `06 82 01 00 01 <len>` e lê 0x208 bytes (3 tentativas, 70 ms; 20 ms antes do Get) |
| Assinatura antiga `...00ba` | sem evidência alguma | Removida | era a causa do bloqueio "030000000189" |
| Feature report | Report ID 6, 520 bytes | Confirmado | `OemDrv` usa `0x208` em `HidD_Set/GetFeature` |
| Comandos de leitura usados pelo app oficial | 0x82, 0x83, 0x84, 0x85, 0x86, 0x8A | Confirmado (existem) | `mov byte [esp+..], 0x8x` em 0x4892d4–0x48dc83. Estabilidade/semântica da leitura de 0x83/0x85 no K673: Hipótese |
| Efeitos 1–18 + 21 (por tecla) + 0 (off) | nomes de `Text/*/text.xml` `tc_kb_led1..18`; id = coluna 1 de `LedOpt` | Confirmado | `KB.ini` LedOpt1-20; config capturada do usuário tem `[0x0A]=21` no modo por tecla |
| Capacidades | sem seletor de cor: 3, 15, 16, 17; "Fixo" sem velocidade | Confirmado | colunas `speed`/`color` de `LedOpt` |
| Níveis de brilho e velocidade | 0–4 (não 0–9) | Confirmado | `Light=0..4`, `Speed=0..4`; captura mostra `04` |
| Offset do efeito | `0x38 + 2*id` (brilho; velocidade no nibble alto do byte seguinte; nibble 7 = multicolor) | Confirmado nas capturas / Corroborado em K673 Control | config capturada tem pares `04 40`/`04 47` a partir de 0x3A |
| LEDs/teclas | 82 índices de LED (K1–K82); K83 é o knob (mute) sem LED. `MaxEftKeyIndex=82` | Confirmado | o conjunto de índices do `KB.ini` é idêntico a `ACTIVE_SLOTS` do Syntra |
| Camadas | `LayerNum=4`; Fn1, Fn2 em `[FN1]`/`[FN2]` | Confirmado | `KB.ini` |
| Evento de macro | `[0x80 se PRESSIONAR | tipo<<4 | atraso[19:16]] [atraso>>8] [atraso] [código]` | Confirmado | `OemDrv.exe` 0x48e5f0–0x48e65c |
| Tipos | 0 tecla, 1 modificador (somente E0–E7), 2 mouse; 3/4/5 = movimento/rolagem (sem bit 0x80) | Confirmado | tabela de saltos 0x48e778 |
| Botões de mouse | 1 esq, 2 dir, 4 meio, 8 voltar, 0x10 avançar | Confirmado | VK 0xF0–0xF4 → 0x48e6d5–0x48e6f9 |
| Atraso | 20 bits, máximo 0xFFFFF | Confirmado | `cmp edx,0xfffff` em 0x48e600 |
| Nome do macro | UTF-16LE, até 30 caracteres, byte de comprimento em BYTES | Confirmado | `wcsnlen(..,0x1e)`, `len*2` em 0x48e55a–0x48e573 |
| Diretório do catálogo | `offset,len` LE16 por macro | Corroborado (OpenAula) | |
| Tamanho total do catálogo | 1 página (512 B) | Corroborado; páginas extras = Hipótese | OpenAula limita a 512; Syntra agora também |
| Modos de repetição | UI oficial: N vezes / até soltar / até qualquer tecla | Confirmado que existem | códigos no keymap: só `once`=1 corroborado; 2 e 4 eram palpites e foram **bloqueados** |
| Keymap: comprimento declarado 504 vs 512 | | Hipótese | Syntra mantém 504 com releitura de verificação; OpenAula declara 512 |
| Tabela de cores (0x0A grava, 0x8A lê) | 512 B = 24 blocos de 21 B (7 RGB por efeito; bloco = 21 × id) + 8 B finais | Corroborado | captura do fabricante (0x0A: blocos 1–13 = vermelho, verde, azul, amarelo, magenta, ciano, branco; 14–23 zerados), OpenAula e DeetsRGB (`sinowealth.rs`) |
| Cor usada pelo efeito | nibble baixo do 2º byte do efeito na configuração: 0–6 = uma das 7 cores da tabela, 7 = multicolor | Corroborado | texto do DeetsRGB + pares `04 40` / `04 47` da configuração capturada |
| Assinatura `5A A5` da tabela | **gravação** (0x0A): em 506–507, final `00 00 5A A5 00 00 00 00`. **Leitura** (0x8A): no K673 do usuário a tabela lida NÃO traz `5A A5` em 506 | Gravação: Confirmado (captura). Leitura: Observado no hardware (erro "Assinatura do bloco HID 0x8A não confere", 10/12/2026) | o DeetsRGB lê o 0x8A com `check_marker=false`; o OpenAula nunca lê a tabela. O conteúdo real do final lido (504–511) não foi registrado: o Syntra passa a gravá-lo no log (`tabela de cores lida; final (504-511) = …`) |
| Streaming RGB 0x08 | | Hipótese | não usado |

## Bugs corrigidos no Syntra

1. Assinatura de modelo errada → todo K673 real ficava bloqueado (macros, efeitos nativos, calibração segura).
2. DOWN/UP invertido no evento de macro (`0x80` era colocado ao SOLTAR).
3. Teclas ABNT2 extras (0x64, 0x87) classificadas como modificador; agora só E0–E7.
4. Nome em UTF-8 → UTF-16LE (30 caracteres); atraso de 19 → 20 bits.
5. Catálogo de 8 páginas → 1 página; modos de repetição não comprovados bloqueados.
6. Tabela de efeitos incompleta/com nomes errados (faltavam 6, 9, 14, 18; offset de 15 errado); brilho 0–9 → 0–4.
7. `hidwin.find` agora filtra `UsagePage=0xFF00` / `Usage=0x0001`.
8. A leitura da tabela de cores (0x8A) exigia `5A A5` em 506, que o K673 não devolve: todo efeito nativo com cor falhava ao
   gravar e a paleta nunca era lida. Agora a leitura só exige duas leituras iguais e não zeradas; a gravação (0x0A) usa os
   blocos lidos mais o final do fabricante (`00 00 5A A5 00 00 00 00`) e a releitura confere o bloco do efeito alterado.
9. A prévia dos efeitos nativos virava "estático" na 1ª cor (vermelho na barra e nas teclas) porque casava por nome em
   inglês; agora é por id do efeito, com a paleta de 7 cores e a cor escolhida (`gui/ucal_preview.py`). É uma
   **aproximação**: a coreografia exata de cada efeito do firmware não está documentada.
10. O cabeçalho contava 81 LEDs (a barra de espaço tem nome mas rótulo vazio); agora 82.
11. Tela de macros refeita no visual do Syntra (macros em fichas, sequência em linhas com pausa por evento, vínculo à
    tecla por camada, medidor dos 512 B). O Fn não pode mais receber macro (tiraria o acesso às camadas Fn/Fn2).

## Não analisado / pendente de teste físico

Código dos modos de repetição no keymap; leitura estável de 0x83/0x85 e comprimento declarado do keymap; escrita
de macros e RGB no teclado real; o conteúdo exato da leitura 0x8A (final 504–511) e se a tabela devolvida bate com a
gravada (conferir no log do Syntra); se as animações nativas se parecem com a prévia; comportamento 2.4 GHz/Bluetooth
(fora do escopo, outro protocolo).
Nenhum teste físico foi feito nesta sessão.
