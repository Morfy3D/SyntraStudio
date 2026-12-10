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

## Lista USB do usuário (candidatos ao dongle/receptor)
- `3554:FA09` "HID-compliant consumer control device" e `25A7:FA34` "Dispositivo definido pelo fornecedor compatível com HID"
  aparecem na lista USB do usuário e são receptores sem fio de fabricantes comuns em mouses; **não** se sabe qual é o do
  M686 (nenhum dos dois está no instalador analisado: as ocorrências de `3554`/`25A7` nos binários são coincidências de bytes).

## Hipótese (não verificada)
- O software é da família M720 e o usuário diz que é o do M686: não há prova no pacote de que o dongle 2,4 GHz ou o
  Bluetooth do M686 tri-mode usem o PID `FC5D`. Por isso o Syntra também reconhece o mouse pelo nome ("M686") e lista
  qualquer mouse com o seu VID:PID.

## O que o Syntra faz hoje
- Só **identifica** (Ajustes > Dispositivos > Hardware do PC, `syntra_studio/inventory.py`): lê a lista do Windows.
- **Não** controla a iluminação nem lê/grava o mouse: o protocolo não foi estudado. Próximo passo, se pedido: decompilar
  `HidDevice.dll` (.NET) estaticamente para achar os relatórios de iluminação/DPI, sempre com a confirmação em hardware.
