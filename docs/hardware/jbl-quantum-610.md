# JBL Quantum 610 Wireless — o que se sabe

Origem: lista USB do usuário ("Buscar todos os aparelhos USB" do Syntra) e instalador `JBL_QuantumENGINE_Installer_2.9.4_x64.exe`
(NSIS, SHA-256 `8f96f99649b1228e423c40febd7f3a4721ad65934bf6d3cf0f6b49f186e25f78`). **Analisado só de forma estática**
(extração com `7z`, leitura de texto/strings); nada foi executado.

## Confirmado
- A lista do usuário mostra `JBL Quantum610 Wireless Chat [0ECB:205C]` (a interface de áudio "Chat" do dongle).
- O `driver/QuantumUSBAudio.inf` do instalador lista `VID_0ECB&PID_205C` como **Quantum 610**: `MI_00` "JBL Quantum610 Wireless
  Game" e `MI_02` "JBL Quantum610 Wireless Chat".

## O que o instalador mostra sobre a iluminação (arquitetura, sem os bytes)
- Os componentes de iluminação (`LightingProp`, `LightingProductManagement`, `GameCentricLighting*`, predefinições, "breathing")
  estão nos assemblies .NET `JBLQuantumControl.dll` e `QuantumServer.dll`, que conversam por mensagens (IPC) com o motor nativo.
- O envio ao aparelho está em código nativo: `QuantumEngine.dll` (53 MB), `HIDDevice.dll` (`QEHDSendFeatureReport`,
  `QEHDWriteOutputReport`, `hid_get_report_descriptor`) e `USBDevice.dll`. Os bytes de cor/efeito **não** foram localizados.

## Hipótese / não feito
- Não se sabe qual interface HID do dongle carrega a luz, nem o formato dos relatórios. Achar isso só por leitura do motor
  nativo é longo e incerto; o caminho confiável é capturar o USB (USBPcap/Wireshark) do dongle `0ECB:205C` enquanto o
  JBL QuantumENGINE troca cor e efeito.

## O que o Syntra faz hoje
- Só **identifica** o fone (card na faixa de Dispositivos e no Início). Não envia nada a ele.
