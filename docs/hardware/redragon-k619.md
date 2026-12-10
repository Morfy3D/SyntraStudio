# Redragon K619 RGB (K619W-RGB)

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

- Reconhece o teclado (card "Redragon K619 RGB", foto em `assets/devices/redragon-k619.png`) e dá a ele as funções de
  software do Windows: Tecla de Aderência, travas, macros e auto clique.
- **Não envia nada ao teclado**: o protocolo de luz (relatórios HID, memória do controlador) não foi mapeado.

## Próximo passo, se for controlar a luz

Ler `Lowerdev.dll`/`KeyboardDrv.exe` estaticamente (formato dos relatórios e checksums) e só então escrever, com leitura
antes, lista branca e releitura, como foi feito no mouse M686. Não gravar palpite.
