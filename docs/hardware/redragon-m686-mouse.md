# Redragon Vampire Elite M686 (tri-mode) — o que se sabe

Origem: instalador de software enviado pelo usuário ("M720-RGB Gaming Mouse", Inno Setup 5.5.7, SHA-256
`fdfe44f0068e07a7bb502000716393e523fb58ed23e048477d643bc7ad42dfb4`). **Analisado só de forma estática**
(`innoextract`, `strings`, leitura de bytes); nada foi executado.

## Confirmado (lido nos arquivos)
- O pacote tem 185 arquivos: `hid.exe` (bandeja), `ldcfg.exe` (configuração), `HIDApi.dll` (Holtek, `OpenUSB/ReadUSB/WriteUSB`),
  `HidDevice.dll` (assembly .NET), `CheckPidVid.dll`, perfis `RSProfile1-5.pfd` e banco de macros.
- `hid.exe` monta, no código, a estrutura de busca do aparelho com **VID `0x04D9` (Holtek)** e **PID `0xFC5D`**, mais os
  valores `2`, `0x0C` e `0xFFA0` (a ordem/significado dos argumentos de `OpenUSB` não foi confirmada; `0xFFA0` parece ser
  a página de uso do fabricante).

## Formato dos comandos do software M720 (estático, só leitura do código de `hid.exe`)
- `hid.exe` fala com o mouse por `HidDevice_SetFeature`/`HidDevice_GetFeature` (`HidDevice.dll`, `hid_*` da Holtek) com
  **Feature Reports** de 16 bytes (alguns de 64 e um de 1024). Os cabeçalhos montados no código são `02 F3 …` (escrita),
  `02 F2 …` (leitura: o `SetFeature` pede e o `GetFeature` devolve), `02 F1 02 <máscara>` (valores 01/02/04/08/10, parecem
  confirmar/aplicar uma área), `02 F5 …` e `03 F2/F3 …` (blocos maiores). Depois do comando vêm 2 bytes (endereço) e o tamanho
  (01, 02, 04, 06, 07, 0A, 20, 32, C8): parece uma memória de configuração acessada por endereço. **Hipótese**: não foi
  decifrado qual endereço guarda DPI, luz, polling ou botões; nada disso foi testado em mouse.
- Extração: relatórios montados por 44 chamadas em `hid.exe` (script de análise na sessão, não está no repositório).

## O protocolo acima provavelmente NÃO é o do M686 tri-mode
- A lista USB do usuário **não tem 04D9:FC5D** (o ID que este software procura): o mouse dele aparece, se for o caso, como
  `3554:FA09` ou `25A7:FA34`. Este instalador é do "M720-RGB Gaming Mouse"; o M686 tri-mode deve ter outro software e,
  possivelmente, outro protocolo. Próximo passo útil: o instalador do **software do M686 tri-mode** (site da Redragon) ou
  uma captura USB do dongle enquanto o software muda DPI e luz. Antes de qualquer escrita, só leitura no aparelho real.

## Lista USB do usuário (candidatos ao dongle/receptor)
- `3554:FA09` "HID-compliant consumer control device" e `25A7:FA34` "Dispositivo definido pelo fornecedor compatível com HID"
  aparecem na lista USB do usuário e são receptores sem fio de fabricantes comuns em mouses; **não** se sabe qual é o do
  M686 (nenhum dos dois está no instalador analisado: as ocorrências de `3554`/`25A7` nos binários são coincidências de bytes).

## Confirmado pelo usuário (10/12/2026)
- `3554:FA09` e `25A7:FA34` são do mesmo mouse M686 (os dois funcionam nele; o Syntra mostrava dois cards).
- Desligar o mouse não o tira da lista do Windows quando o receptor continua plugado: só o protocolo do mouse diria se
  ele está ligado.

## Hipótese (não verificada)
- O software é da família M720 e o usuário diz que é o do M686: não há prova no pacote de que o dongle 2,4 GHz ou o
  Bluetooth do M686 tri-mode usem o PID `FC5D`. Por isso o Syntra também reconhece o mouse pelo nome ("M686") e lista
  qualquer mouse com o seu VID:PID.

## O que o Syntra faz hoje
- Só **identifica** (Ajustes > Dispositivos > Hardware do PC, `syntra_studio/inventory.py`): lê a lista do Windows.
- **Não** controla a iluminação nem lê/grava o mouse: o protocolo não foi estudado. Próximo passo, se pedido: decompilar
  `HidDevice.dll` (.NET) estaticamente para achar os relatórios de iluminação/DPI, sempre com a confirmação em hardware.
