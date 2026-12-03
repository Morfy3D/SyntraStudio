<!-- Syntra Studio | documentação principal -->

<p align="center">
  <img src="syntra_studio/assets/logo.png" alt="Syntra Studio" width="190">
</p>

<h1 align="center">Syntra Studio</h1>

<p align="center">
  Controle unificado de RGB, ventoinhas e iluminação reativa para Windows.
  <br>
  Um único aplicativo para gerenciar periféricos, efeitos, Canvas, perfis e integrações com jogos.
</p>

<p align="center">
  <a href="https://github.com/Morfy3D/SyntraStudio/releases/latest"><img src="https://img.shields.io/github/v/release/Morfy3D/SyntraStudio?display_name=tag&style=for-the-badge" alt="Última versão"></a>
  <a href="https://github.com/Morfy3D/SyntraStudio/actions/workflows/build.yml"><img src="https://img.shields.io/github/actions/workflow/status/Morfy3D/SyntraStudio/build.yml?branch=main&style=for-the-badge" alt="Build"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPL--2.0--or--later-blue?style=for-the-badge" alt="Licença"></a>
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D6?style=for-the-badge&logo=windows&logoColor=white" alt="Windows 10 e 11">
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.12 no build oficial">
  <img src="https://img.shields.io/badge/C%2B%2B-17-00599C?style=for-the-badge&logo=cplusplus&logoColor=white" alt="C++17">
</p>

---

## Visão geral

O **Syntra Studio** é um aplicativo desktop para centralizar o controle da iluminação RGB e da refrigeração do computador. A aplicação combina uma interface nativa em **Python + PySide6** com o núcleo do **OpenRGB 1.1**, compilado como biblioteca compartilhada e carregado diretamente pelo processo do Syntra.

O OpenRGB não precisa estar instalado, aberto ou executando como servidor separado. A comunicação entre Python e o núcleo nativo é feita por uma ponte C/C++ e `ctypes`.

O foco de distribuição e suporte do projeto é **Windows 10 e Windows 11 (64 bits)**. A presença de caminhos internos para outros sistemas não significa que exista um fluxo oficial de build, instalação ou suporte para eles.

> **Versão do código:** `0.8.7` (`syntra_studio/__init__.py` e `pyproject.toml`).

## Funcionalidades

### Controle RGB

- Detecção e controle de dispositivos compatíveis com os controladores do OpenRGB 1.1 embarcado.
- Controle global ou individual por dispositivo.
- Configuração de efeitos por zona/saída, quando o hardware permite.
- Ajuste de cor, brilho, velocidade e direção conforme os recursos expostos pelo controlador.
- Efeitos por software e modos executados diretamente pelo firmware do dispositivo.
- Sincronização de efeitos entre dispositivos selecionados.
- Pintura personalizada por LED e identificação visual de zonas.
- Desligamento geral, por dispositivo ou saída.

Entre os efeitos por software estão:

| Efeito | Comportamento |
|---|---|
| Estático | Cor uniforme |
| Personalizado | Cor definida individualmente para cada LED |
| Gradiente | Transição entre cores |
| Respiração | Variação gradual de brilho |
| Arco-íris | Animação multicolorida |
| Ciclo de espectro | Alternância contínua de tonalidades |
| Onda de cor | Movimento de cores entre LEDs |
| Starlight | Pontos de luz animados |

A lista de modos disponíveis também depende das capacidades reportadas pelo firmware de cada dispositivo.

### Integrações específicas

**Corsair iCUE SDK v4**

- Integração por meio do SDK oficial da Corsair.
- O iCUE precisa permanecer aberto e com a opção **Enable SDK** habilitada.
- A DLL do SDK não é distribuída pelo Syntra: o próprio aplicativo obtém o pacote oficial e guarda a biblioteca na pasta de configuração do usuário.
- O núcleo OpenRGB desativa os detectores Corsair conflitantes quando a integração iCUE está ativa, evitando disputa pelo acesso ao hardware.

**Redragon Ucal Pro (USB HID)**

- Integração direta com o dispositivo identificado por VID/PID `258A:010C`.
- Controle global e individual de LEDs usando relatórios HID baseados em templates capturados.
- Layout visual do teclado para calibrar a associação entre teclas e slots físicos.
- O mapa calibrado é salvo localmente.
- A iluminação é editada em rascunho e só é enviada ao controlador ao clicar em **Gravar na memória do teclado**. Não há gravação automática ao abrir o programa, alterar controles ou atualizar a prévia.
- O comando de gravação grava uma imagem estática na memória do controlador; efeitos animados são convertidos em uma imagem. Para animações, use os efeitos internos do teclado.

> A integração Ucal Pro é específica para o protocolo/layout implementado no código. Não representa suporte genérico a todos os teclados Redragon.

### Camadas reativas de teclado

Em teclados com matriz e mapeamento disponível, efeitos podem ser desenhados sobre a iluminação base:

- **Reactive:** a tecla acende quando pressionada.
- **Ripple:** uma onda se propaga a partir da tecla pressionada.

A implementação utiliza o estado de teclas do Windows para produzir os quadros visuais. Ela não tem a finalidade de registrar texto digitado ou manter histórico de digitação.

### Canvas

O Canvas distribui uma composição visual pela área de LEDs dos dispositivos.

- Efeitos procedurais, como onda, plasma, rotação e ripple.
- Exibição de imagens, GIFs e vídeos.
- Espelhamento da tela.
- Layout para posicionar e dimensionar as zonas dos dispositivos.
- Renderização de quadros e envio pelo mecanismo de efeitos do aplicativo.

A disponibilidade e a fluidez dependem do número de LEDs, do dispositivo e da taxa de atualização suportada.

### Iluminação vinculada a jogos

O aplicativo identifica jogos em execução e, quando existe uma integração de estado disponível, utiliza os dados recebidos para adaptar a iluminação. O projeto não depende de injeção de DLL ou leitura de memória dos processos dos jogos.

| Jogo / integração | Fonte de dados / comportamento |
|---|---|
| Counter-Strike 2 | Game State Integration: vida, colete, flashbang, fogo e bomba |
| Dota 2 | Game State Integration: vida, mana e estado da partida |
| League of Legends | Live Client Data API: vida e mana durante a partida |
| Overwatch 2 | Detecção do processo e integração Razer Chroma |
| Diablo IV | Detecção do processo e integração Razer Chroma |
| Apex Legends | Detecção do processo e integração Razer Chroma |
| Fortnite | Detecção do processo e integração Razer Chroma |
| Call of Duty | Detecção do processo e integração Razer Chroma |
| Rainbow Six Siege | Detecção do processo e integração Razer Chroma |
| Cyberpunk 2077 | Detecção do processo e integração Razer Chroma |
| The Last of Us Part I / II | Detecção do processo e perfil vinculado |

**Importante:** detectar que um jogo está aberto não significa que o Syntra tenha acesso ao estado da partida. Nos jogos sem integração de estado, a aplicação pode reconhecer o processo e aplicar o perfil vinculado, sem receber eventos detalhados do jogo.

A integração Razer Chroma usa uma interface local compatível com o protocolo Chroma. A comunicação depende da disponibilidade da porta local correspondente; outro software, como o Razer Synapse, pode disputar esse recurso.

### Ventoinhas, sensores e segurança térmica

O monitoramento e o controle térmico são implementados por integração com **LibreHardwareMonitor**, carregada via pythonnet.

- Leitura de temperaturas e rotações (RPM) expostas pelo hardware, incluindo módulos DIMM com sensor térmico acessível via SPD.
- Painel de sensores personalizável: arraste cartões para agrupar componentes, separe grupos, minimize cartões, ajuste a largura e escolha uma cor independente por componente. O layout fica salvo localmente.
- Controle por velocidade fixa ou curva de temperatura.
- Perfis predefinidos: silencioso, equilibrado, desempenho e máximo.
- Curvas personalizadas e seleção da fonte de temperatura.
- Piso mínimo de rotação por ventoinha.
- Identificação de ventoinhas por alteração temporária da rotação.
- Modo de segurança: temperatura crítica ou perda do sensor da curva levam os controles gerenciados a 100%.
- Ao encerrar o aplicativo ou ocorrer falha, os controles são devolvidos ao modo automático do hardware.

A disponibilidade depende da placa-mãe, GPU, memória, firmware, drivers e permissões do Windows. A leitura térmica dos módulos DIMM depende de o módulo expor sensor SPD e de o controlador/barramento permitir o acesso. Alguns controladores exigem execução como administrador e o driver **PawnIO**. Nem todo sensor detectado oferece um controle de ventoinha gravável.

### Display SuperFrame Isengard

A integração Isengard é independente dos dispositivos RGB e aparece como um dispositivo próprio na navegação quando o adaptador USB-Serial CH340 esperado é detectado (`VID_1A86`, `PID_7523`).

- Página individual com seleção separada de temperatura, RPM da bomba e RPM das fans.
- O campo de temperatura aceita apenas sensores térmicos; os campos de bomba e fans listam todo o inventário RPM para permitir selecionar uma bomba que o LibreHardwareMonitor classifique como `Fan`.
- Os nomes personalizados de fans e componentes são compartilhados entre a página Fans, os cartões de sensores e a página Isengard.
- Transmissão serial experimental pelo CH340 em 115200 baud, 8N1. O pacote contém temperatura em décimos de °C e RPM da bomba/fans em inteiros de 16 bits big-endian; a confirmação esperada é `0x21`.
- Keepalive `02 01 00` para manter o display ativo, enviado a cada 69 segundos enquanto a conexão permanece aberta.
- Intervalo de atualização configurável entre 0,5 e 10 segundos, padrão de 1 segundo; a preferência fica salva localmente.
- O envio começa automaticamente quando o CH340 é detectado e os três sensores foram selecionados; pode ser pausado pelo controle da página Isengard.
- Reaproveita o snapshot do `FanService`; não inicia uma segunda instância do LibreHardwareMonitor.
- A comunicação serial não acessa PWM, OpenRGB, iCUE ou a Commander Core XT.
- **Validação física pendente:** o protocolo foi publicado por um projeto comunitário testado no Isengard Smart 240 mm com CH340 `1A86:7523`; a variante SF-W360B-S de 360 mm precisa ser confirmada no hardware do usuário. O Syntra exibe o estado de envio e se recebeu ACK.
### Display ROUND5 Zephyro

A integração ROUND5 é uma página nativa em PySide6 para o LCD do water cooler. Ela só aparece na navegação depois que o Syntra encontra o controlador serial USB e confirma o modelo exato pela resposta de identificação do próprio display (`TXW818-ST7701S-4.0inch`).

- Identificação serial pela família VID/PID `33C3:7788` e `33C3:7791–7810`, seguida da consulta de identidade do painel (comando `0x06`).
- Comunicação serial 2.000.000 baud, 8N1, usando o enquadramento binário e checksum do R5ync.
- Biblioteca local de imagens, GIFs e vídeos, com arquivos copiados para a pasta de configuração do Syntra.
- Perfis de transmissão equivalentes aos do R5ync: desempenho, equilibrado e qualidade, aplicados conforme modelo, firmware e região retornada pelo painel.
- O intervalo de envio também considera o tamanho real do JPEG e a capacidade física da serial 2 Mbps; selecionar 60 FPS define um teto de perfil, não uma promessa de 60 FPS com qualquer imagem.
- Compressão JPEG adaptativa com poucas tentativas por quadro, sem `flush()` síncrono a cada imagem; quadros atrasados são limitados pela cadência efetivamente possível.
- Prévia, rotação automática/manualmente ajustável, brilho do LCD, envio em tempo real e reprodução em loop de GIF/MP4.
- Editor visual **Personalizar** com canvas na resolução do LCD, widgets arrastáveis de temperatura CPU/GPU e RPM de bomba/fans, texto livre, cor, tamanho, posições persistidas e envio de um layout independente de imagem.
- Layout personalizado pode ser sobreposto à imagem/GIF/vídeo ou enviado sozinho. Sensores são lidos pelo `FanService` existente.
- O serviço ROUND5 é independente do Isengard e não assume controle de PWM, bomba ou ARGB pelo protocolo do LCD. O controle térmico continua no painel Fans e o RGB continua nas integrações de dispositivos/controladores.

A reprodução de vídeo usa Qt Multimedia e depende dos codecs disponíveis; MP4/H.264 é a opção mais compatível. O teste automatizado cobre montagem dos quadros, perfis regionais, orientação, compressão, fila de transmissão e editor visual. A validação final de taxa de quadros e orientação continua dependente do cooler físico conectado.

### Correções de mídia ROUND5 (0.8.6)

- Mantém o modo de imagem ativo entre quadros e usa keepalive sem apagar o display.
- MP4 e GIF repetem continuamente; Pausar mantém o último quadro e Parar encerra a transmissão.
- Corrige crescimento infinito da prévia por meio de uma dimensão de widget independente do pixmap.

### Melhorias ROUND5 (0.8.7)

- Três perfis de envio (25/30/até 60 FPS) com limites JPEG específicos de região/firmware, seguindo o `region.json` do R5ync.
- Cadência adaptativa calculada pelo tamanho de cada quadro e a largura de banda serial 2 Mbps; remove `flush()` síncrono por quadro.
- JPEG com qualidade adaptativa e poucas recompressões para reduzir o tempo no caminho de vídeo.
- Rotação automática com `defaultRotate`/ângulo do painel e correção padrão para o Zephyro observado; rotação manual 0°, 90°, 180° e 270° disponível.
- Editor visual Personalizar com sensores CPU/GPU, bomba/fans, texto livre, posição arrastável, cor, fonte, salvamento local e envio de layout puro ou sobre mídia.
- Rotação aplicada ao quadro final composto, para manter fundo e widgets na mesma orientação.

### Mídia por jogo no LCD ROUND5 (RGB ON GAME)

- Em RGB ON GAME, a opção **Mídia do jogo no LCD ROUND5** (visível com o LCD conectado) liga a troca de mídia por jogo. Nas opções de cada jogo, o bloco **Mídia no LCD ROUND5** monta a playlist com itens da Biblioteca (imagens, GIFs e vídeos), com tempo na tela por item, ordem manual ou aleatória.
- Com um jogo vinculado aberto, o LCD passa pelos itens da playlist em loop; ao fechar o jogo, volta à mídia de antes (e, se nada estava sendo enviado, deixa de transmitir).
- Se você escolher outra mídia, pausar ou parar durante o jogo, a playlist deixa de mexer até o jogo fechar. Itens que saíram da Biblioteca são ignorados.
- Teste automatizado cobre a ordem e o tempo dos itens, a volta à mídia padrão, a retomada pelo usuário, arquivos ausentes e a edição da playlist; reproduzir vídeo no LCD físico precisa ser validado no hardware.

### Perfis e experiência de uso

- Criação, aplicação, duplicação, renomeação e exclusão de perfis.
- Configurações salvas localmente em JSON.
- Tema claro, escuro e opção de acompanhar o tema do Windows.
- Inicialização com o Windows.
- Interface desktop nativa em PySide6.
- Verificação de atualizações por GitHub Releases nas versões instaladas.

### Interface de linha de comando

O projeto oferece o comando `syntra-studio-cli` para listar dispositivos, definir efeitos, configurar zonas e manter animações em execução.

Exemplos:

```powershell
syntra-studio-cli list
syntra-studio-cli set --mode sw:static --color "#ff0000"
syntra-studio-cli set --device razer --mode sw:rainbow
syntra-studio-cli zones --device nollie --leds 30,30,0,0,0,0,0,0
syntra-studio-cli run
```

O filtro `--device` aceita parte do nome ou identificador do dispositivo. Consulte `syntra-studio-cli --help` e os subcomandos para as opções disponíveis.

## Download e instalação

1. Abra a página de [Releases](https://github.com/Morfy3D/SyntraStudio/releases/latest).
2. Baixe o instalador `SyntraStudio-Setup-X.Y.Z.exe`.
3. Execute o instalador e siga as instruções.

O instalador é configurado para instalação por usuário. O aplicativo empacotado solicita elevação do Windows porque alguns recursos de acesso a sensores e controladores dependem de privilégios administrativos.

Durante a instalação, é possível selecionar a instalação do **PawnIO**, necessário para determinados recursos de acesso de baixo nível ao hardware. O PawnIO é obtido de sua distribuição oficial, não é um componente escrito pelo Syntra.

### Windows SmartScreen

O instalador pode não possuir assinatura digital. O Windows pode, portanto, exibir um aviso do SmartScreen. Antes de executar, confira se o arquivo veio da página oficial de Releases do projeto.

### Atualizações

A aplicação instalada consulta as GitHub Releases e pode oferecer o download do instalador mais recente. Quando executada diretamente do código-fonte, a atualização automática não substitui o ambiente de desenvolvimento.

## Requisitos

### Aplicativo instalado

- Windows 10 ou Windows 11, 64 bits.
- Hardware RGB suportado pelos controladores embarcados do OpenRGB 1.1 ou pelas integrações específicas implementadas.
- Para ventoinhas e sensores: hardware reconhecido pelo LibreHardwareMonitor.
- PawnIO e elevação administrativa quando exigidos pelo controlador.

O suporte é específico por dispositivo e firmware. A presença de um controlador no OpenRGB não garante que todos os modos ou recursos estejam disponíveis em todos os modelos.

### Desenvolvimento e build local

- Python **3.12** para seguir o fluxo de build validado pelo script do projeto.
- Visual Studio 2022 Build Tools com o workload de desenvolvimento C++.
- CMake, normalmente instalado junto ao Visual Studio Build Tools.
- Inno Setup 6, somente para gerar o instalador com a opção `-Installer`.

O metadado do pacote Python declara `requires-python = >=3.10`, mas o script de build recria o ambiente virtual caso ele não use Python 3.12. Para reproduzir o pacote Windows, use Python 3.12.

## Desenvolvimento

Clone o repositório:

```powershell
git clone https://github.com/Morfy3D/SyntraStudio.git
cd SyntraStudio
```

Crie o ambiente virtual e instale as dependências:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
```

Execute os testes:

```powershell
python -m pytest -q
```

Inicie a interface:

```powershell
python -m syntra_studio
```

### Build completo para Windows

O script automatiza os testes, a obtenção das dependências nativas, a compilação do núcleo OpenRGB, o empacotamento com PyInstaller e, opcionalmente, a geração do instalador.

```powershell
# Testes + núcleo nativo + aplicativo empacotado
.\scripts\build-windows.ps1

# Inclui o instalador Inno Setup
.\scripts\build-windows.ps1 -Installer

# Compila e abre o aplicativo ao final
.\scripts\build-windows.ps1 -Run
```

Para ignorar os testes:

```powershell
.\scripts\build-windows.ps1 -SkipTests
```

Saídas esperadas:

```text
dist/
├── SyntraStudio/
│   └── SyntraStudio.exe
└── SyntraStudio-Setup-X.Y.Z.exe   # quando usado -Installer
```

O build nativo prepara a DLL do OpenRGB, bibliotecas auxiliares, módulos PawnIO e avisos de licença de terceiros. O executável é empacotado no formato de diretório do PyInstaller, não como um único arquivo independente.

### Testes

```powershell
python -m pytest -q
```

A suíte cobre módulos como Canvas, efeitos, gerenciamento de dispositivos, ventoinhas, jogos, interface, OpenRGB, iCUE, Ucal Pro e atualização. O teste do núcleo nativo também usa dispositivos de depuração, sem depender de periféricos físicos no runner.

## Arquitetura

```mermaid
flowchart TD
    UI["Interface PySide6"] --> CORE["Gerenciador e configurações"]
    CLI["CLI"] --> CORE
    CORE --> FX["Motor de efeitos RGB"]
    CORE --> GAME["Integrações com jogos"]
    CORE --> FAN["Sensores e controle de ventoinhas"]
    FX --> ORGB["Ponte C/C++"]
    ORGB --> LIB["OpenRGB 1.1 embarcado"]
    LIB --> DEV["Dispositivos RGB compatíveis"]
    FX --> HID["Integração USB HID Ucal Pro"]
    FX --> ICUE["Corsair iCUE SDK v4"]
    FAN --> LHM["LibreHardwareMonitor"]
```

## Estrutura do repositório

```text
SyntraStudio/
├── .github/workflows/       # Automação de build e publicação
├── native/
│   ├── bridge/              # Ponte C/C++ para o núcleo OpenRGB
│   ├── CMakeLists.txt       # Build da biblioteca nativa
│   ├── fetch_openrgb.py     # Preparação do código OpenRGB
│   └── fetch_lhm.py         # Obtenção da biblioteca de sensores
├── packaging/
│   └── windows/             # PyInstaller, launcher e Inno Setup
├── scripts/
│   └── build-windows.ps1    # Build Windows completo
├── syntra_studio/
│   ├── devices/             # OpenRGB, iCUE e Ucal Pro
│   ├── gui/                 # Interface PySide6
│   ├── assets/              # Logo e ícones
│   ├── canvas.py            # Composição e layout do Canvas
│   ├── effects.py           # Motor de efeitos
│   ├── fans.py              # Monitoramento e controle térmico
│   ├── games.py             # Integrações com jogos
│   ├── manager.py           # Gerenciamento de dispositivos
│   ├── updater.py           # Atualização por GitHub Releases
│   └── cli.py               # Interface de linha de comando
├── tests/                   # Testes automatizados
├── CLAUDE.md                # Contexto interno de desenvolvimento
├── pyproject.toml           # Metadados e dependências Python
└── README.md
```

## Tecnologias

| Tecnologia | Responsabilidade |
|---|---|
| Python | Aplicação, lógica e integrações |
| PySide6 / Qt | Interface gráfica desktop |
| C++17 e CMake | Compilação do núcleo nativo |
| OpenRGB 1.1 | Detecção e controle RGB embarcados |
| ctypes | Comunicação Python com a biblioteca nativa |
| USB HID | Comunicação direta com o Redragon Ucal Pro |
| Corsair iCUE SDK v4 | Integração com dispositivos Corsair |
| LibreHardwareMonitor | Sensores e controle de ventoinhas |
| pyserial | Detecção de portas seriais USB (sem abrir a COM do Isengard) |
| pythonnet | Interoperação com a biblioteca .NET |
| PyInstaller | Empacotamento do aplicativo |
| Inno Setup 6 | Instalador Windows |
| pytest | Testes automatizados |

## Solução de problemas

**Nenhum dispositivo RGB foi encontrado**
- Feche temporariamente softwares que disputem acesso ao mesmo controlador USB.
- Faça uma nova busca de dispositivos no Syntra.
- Confira se o dispositivo e o controlador são compatíveis com a versão embarcada do OpenRGB.

**Um dispositivo não responde ou apresenta efeitos inconsistentes**
- Verifique se o software do fabricante está controlando o mesmo hardware.
- Para Corsair, mantenha o iCUE aberto e habilite o SDK.
- Se o dispositivo foi aberto pelo controlador conflitante anteriormente na mesma sessão, reinicie o Syntra após alterar a integração.

**iCUE não encontra os dispositivos Corsair**
- Abra o iCUE e habilite **Enable SDK**.
- Confirme que a DLL oficial do SDK está disponível na pasta de configuração do usuário.
- Evite que o OpenRGB e o iCUE tentem controlar o mesmo dispositivo simultaneamente.

**Ventoinhas ou sensores não aparecem**
- Confira a compatibilidade com LibreHardwareMonitor.
- Instale o PawnIO quando necessário.
- Execute o aplicativo com a elevação solicitada pelo Windows.
- Lembre que nem todo sensor expõe um canal de controle gravável.

**O Ucal Pro não mapeia as teclas corretamente**
- Abra a tela de calibração e associe os slots aos locais físicos correspondentes.
- Confira o layout do teclado e a conexão USB.
- O knob do modelo documentado não possui LED.

**A iluminação do jogo não reage**
- Confira se a integração correspondente está habilitada.
- Para CS2 e Dota 2, verifique a configuração Game State Integration.
- Para League of Legends, os dados da Live Client Data API são disponibilizados durante uma partida.
- Para integrações Chroma, confira a disponibilidade da interface/porta local e possíveis conflitos com outros softwares.

### Logs e configurações

No Windows, os dados persistentes são armazenados em:

```text
%APPDATA%\syntra-studio\
```

O log principal da instalação fica em:

```text
%APPDATA%\syntra-studio\syntra-studio.log
```

## CI e publicação

O repositório contém um workflow em `.github/workflows/build.yml` para build Windows, testes, empacotamento e publicação de Releases. O fluxo de build local documentado e validado pelo projeto está em `scripts/build-windows.ps1`.

**Nota de manutenção:** a revisão encontrou referências antigas no workflow de CI, incluindo caminhos `prisma_rgb/`, artefatos `PrismaRGB` e especificações antigas do PyInstaller. O código atual usa `syntra_studio/` e `packaging/windows/syntra-studio.spec`. Portanto, o status do badge de Actions deve ser conferido; o README não declara o CI como aprovado até que essas referências sejam alinhadas e o workflow execute com sucesso.

## Licença e componentes de terceiros

O projeto declara **GNU General Public License v2.0 ou posterior (GPL-2.0-or-later)**. Consulte o arquivo [LICENSE](LICENSE) para o texto integral.

O núcleo OpenRGB embarcado também é distribuído sob GPL-2.0. O processo de build copia o aviso de licença do OpenRGB para a distribuição. Componentes externos, como LibreHardwareMonitor, PawnIO e o SDK Corsair, mantêm seus próprios termos e condições; a licença do Syntra não substitui as licenças desses componentes.

- [Releases](https://github.com/Morfy3D/SyntraStudio/releases)
- [Código-fonte](https://github.com/Morfy3D/SyntraStudio)
- [OpenRGB](https://openrgb.org)
- [LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor)
- [Corsair iCUE SDK](https://github.com/CorsairOfficial/cue-sdk)
- [PawnIO](https://pawnio.eu)
