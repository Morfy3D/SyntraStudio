<!-- Syntra Studio | documentação principal -->

<p align="center">
  <img src="syntra_studio/assets/logo.png" alt="Syntra Studio" width="190">
</p>

<h1 align="center">Syntra Studio</h1>

<p align="center">
  Controle unificado de iluminação RGB e ventoinhas para Windows.
  <br>
  Dispositivos, efeitos sincronizados, Canvas e iluminação reativa a jogos em um só aplicativo.
</p>

<p align="center">
  <a href="https://github.com/Morfy3D/SyntraStudio/releases/latest"><img src="https://img.shields.io/github/v/release/Morfy3D/SyntraStudio?display_name=tag&style=for-the-badge" alt="Última versão"></a>
  <a href="https://github.com/Morfy3D/SyntraStudio/actions/workflows/build.yml"><img src="https://img.shields.io/github/actions/workflow/status/Morfy3D/SyntraStudio/build.yml?branch=main&style=for-the-badge" alt="Build"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPL--2.0--or--later-blue?style=for-the-badge" alt="Licença"></a>
  <img src="https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0078D6?style=for-the-badge&logo=windows" alt="Windows 10 e 11">
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.12">
</p>

---

## Visão geral

O **Syntra Studio** é um aplicativo desktop para centralizar o controle da iluminação RGB e da refrigeração do computador. Ele utiliza o núcleo do **OpenRGB 1.1 compilado e embarcado no próprio aplicativo**, por meio de uma biblioteca nativa, para detectar e controlar dispositivos compatíveis.

Não é necessário instalar, abrir ou manter o OpenRGB separadamente. A interface é construída com **Python e PySide6**, enquanto o núcleo de comunicação com o hardware é compilado em C++.

> **Plataforma principal: Windows 10/11 (64 bits).** O suporte efetivo depende dos controladores e recursos disponibilizados por cada dispositivo.

A versão do aplicativo registrada em `syntra_studio/__init__.py` é **0.6.0**.

## Funcionalidades

### Iluminação RGB

- Detecção de dispositivos compatíveis com o núcleo OpenRGB 1.1.
- Controle centralizado ou individual por dispositivo.
- Sincronização de efeitos entre dispositivos selecionados.
- Configuração independente por saída/zona, quando o hardware permite.
- Ajuste de cor, brilho e velocidade.
- Desligamento geral, por dispositivo ou por saída.
- Identificação visual de dispositivos, saídas e ventoinhas.
- Suporte aos modos de iluminação disponibilizados pelo próprio hardware.

**Efeitos por software:**

| Efeito | Descrição |
|---|---|
| Estático | Uma cor uniforme |
| Personalizado | Pintura individual dos LEDs |
| Gradiente | Transição entre duas cores |
| Respiração | Variação suave de brilho |
| Arco-íris | Onda multicolorida |
| Ciclo de espectro | Alternância contínua de tonalidades |
| Onda de cor | Movimento entre duas cores |
| Starlight | Pontos de luz animados |
| Canvas | Iluminação controlada pelo Canvas |

### Integrações adicionais de hardware

Além dos controladores carregados pelo OpenRGB embarcado, o código atual inclui integrações específicas:

- **Redragon Ucal Pro (USB HID, VID:PID 258A:010C):** integração direta pelo HID do Windows, com layout de teclado e tela de calibração para associar os slots físicos às teclas. O layout documentado do Ucal Pro K673 possui 82 LEDs endereçáveis; o knob não tem LED.
- **Corsair via iCUE SDK v4:** os dispositivos Corsair podem ser controlados pelo SDK oficial da Corsair. É necessário manter o iCUE aberto e habilitar a opção **Enable SDK** nas configurações do iCUE. O Syntra não distribui a DLL do SDK: ela é obtida da fonte oficial e guardada na pasta de configuração do usuário. Sem iCUE/SDK disponível, essa integração não detecta os dispositivos.

### Camadas reativas de teclado

Em teclados com matriz e mapeamento de teclas disponível, o aplicativo permite sobrepor efeitos de reação à iluminação base:

- **Tecla acende ao pressionar** (`reactive`).
- **Onda ao pressionar** (`ripple`).

A leitura é feita no próprio Windows para identificar o estado de pressionamento e produzir os quadros de iluminação. O módulo não armazena texto digitado nem mantém histórico de teclas; usa o instante de pressionamento para desenhar o efeito.

### Canvas

O Canvas permite distribuir uma composição visual pela área de LEDs dos dispositivos.

- Fontes procedurais, como onda, plasma, rotação e ripple.
- Exibição de imagens, GIFs e vídeos.
- Espelhamento da tela.
- Layout configurável para posicionar as zonas dos dispositivos.
- Envio dos quadros para os dispositivos pelo mecanismo de efeitos do aplicativo.

### Iluminação reativa a jogos

O Syntra Studio pode reconhecer jogos em execução e sincronizar a iluminação com eventos ou dados disponíveis, sem leitura de memória dos processos nem injeção de DLL.

| Jogo / integração | Como funciona |
|---|---|
| Counter-Strike 2 | Game State Integration: vida, colete, flashbang, fogo e bomba |
| Dota 2 | Game State Integration: vida, mana e estado da partida |
| League of Legends | Live Client Data API: vida e mana do campeão |
| Overwatch 2 | Detecção do jogo e integração via Razer Chroma |
| Diablo IV | Detecção do jogo e integração via Razer Chroma |
| Apex Legends | Detecção do jogo e integração via Razer Chroma |
| Fortnite | Detecção do jogo e integração via Razer Chroma |
| Call of Duty | Detecção do jogo e integração via Razer Chroma |
| Rainbow Six Siege | Detecção do jogo e integração via Razer Chroma |
| Cyberpunk 2077 | Detecção do jogo e integração via Razer Chroma |
| The Last of Us Part I / II | Detecção do processo e perfil vinculado |

A integração Chroma utiliza uma interface local compatível com o protocolo Razer Chroma. Para receber dados enviados por jogos a essa interface, a porta correspondente precisa estar disponível. O Razer Synapse pode disputar essa porta.

O comportamento varia conforme o jogo: detectar que ele está aberto não significa necessariamente receber dados da partida. Nos jogos sem integração de estado, o aplicativo pode apenas reconhecer o processo, destacar teclas e aplicar o perfil vinculado.

### Controle de ventoinhas e monitoramento

O controle de ventoinhas utiliza **LibreHardwareMonitor** via pythonnet.

- Monitoramento de temperaturas e RPM.
- Controle por velocidade fixa ou curva de temperatura.
- Presets silencioso, equilibrado, desempenho e máximo.
- Curvas personalizadas e seleção do sensor de temperatura.
- Velocidade mínima configurável por ventoinha.
- Identificação de ventoinha por aumento temporário da rotação.
- Modo de segurança: em temperatura crítica ou perda do sensor usado pela curva, as ventoinhas controladas vão para 100%.
- Ao encerrar o aplicativo ou ocorrer falha no serviço, os controles são devolvidos ao modo automático do hardware.

**Atenção:** a disponibilidade de sensores e controles depende da placa-mãe, GPU, drivers e permissões do Windows. Controles de placa-mãe podem exigir execução como administrador e o driver PawnIO. A leitura e o controle da GPU dependem do suporte disponibilizado pelo LibreHardwareMonitor.

### Perfis e experiência de uso

- Criação, aplicação, duplicação, renomeação e exclusão de perfis.
- Preferências e configurações persistidas localmente.
- Tema claro e escuro, além da opção de acompanhar o tema do Windows.
- Inicialização com o Windows, incluindo opção de inicialização elevada.
- Interface desktop nativa em PySide6.
- Atualização automática por GitHub Releases nas versões instaladas.

### Interface de linha de comando

O projeto também disponibiliza o comando `syntra-studio-cli` para listar dispositivos, configurar efeitos, ajustar zonas e manter animações em execução.

## Download e instalação

1. Acesse a página de **[Releases](https://github.com/Morfy3D/SyntraStudio/releases/latest)**.
2. Baixe o instalador `SyntraStudio-Setup-X.Y.Z.exe`.
3. Execute o instalador e siga as instruções.

O instalador é configurado para instalação por usuário e normalmente não exige privilégios de administrador. Durante a instalação, há uma opção para baixar o PawnIO, necessário para determinados recursos de acesso a sensores e hardware.

### Aviso do Windows SmartScreen

O instalador pode não possuir assinatura digital. Nesse caso, o Windows pode exibir um aviso do SmartScreen. Verifique se o arquivo foi baixado da página oficial de Releases antes de decidir executá-lo.

### Atualização automática

Nas versões instaladas, o aplicativo consulta as GitHub Releases para verificar se existe uma versão mais recente. Quando disponível, apresenta as novidades e permite baixar e executar o instalador de atualização.

A atualização automática não é aplicada quando o aplicativo está sendo executado diretamente do código-fonte.

## Requisitos

### Para executar a versão instalada

- Windows 10 ou Windows 11, 64 bits.
- Dispositivos compatíveis com os controladores disponíveis no OpenRGB 1.1 para Windows.
- Para controle de ventoinhas e sensores: hardware compatível com LibreHardwareMonitor.
- PawnIO e execução elevada quando exigidos pelo hardware para acesso a sensores ou controladores específicos.

### Para desenvolvimento e compilação

- Python **3.12** para o fluxo de build documentado.
- Visual Studio 2022 Build Tools com workload de desenvolvimento C++.
- CMake (incluído na instalação adequada do Visual Studio Build Tools).
- Inno Setup 6, somente para gerar o instalador.

## Desenvolvimento

Clone o repositório:

```powershell
git clone https://github.com/Morfy3D/SyntraStudio.git
cd SyntraStudio
```

Crie o ambiente virtual e instale o projeto com as dependências de desenvolvimento:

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

Inicie a interface pelo código-fonte:

```powershell
python -m syntra_studio
```

### Compilação completa para Windows

O script automatiza os testes, obtenção das dependências nativas, compilação do núcleo OpenRGB, empacotamento com PyInstaller e, opcionalmente, a geração do instalador.

```powershell
# Testes + núcleo nativo + aplicativo empacotado
.\scripts\build-windows.ps1

# Inclui o instalador Inno Setup
.\scripts\build-windows.ps1 -Installer

# Compila e abre o aplicativo
.\scripts\build-windows.ps1 -Run
```

Para pular os testes durante o build:

```powershell
.\scripts\build-windows.ps1 -SkipTests
```

O executável empacotado é gerado em:

```text
dist\SyntraStudio\SyntraStudio.exe
```

Com `-Installer`, o instalador é gerado em `dist\SyntraStudio-Setup-X.Y.Z.exe`.

### Testes

```powershell
python -m pytest -q
```

A suíte contém testes para Canvas, efeitos e gerenciamento de dispositivos, controle de ventoinhas, integração com jogos, interface gráfica, OpenRGB, teclado Ucal Pro e atualização.

## Estrutura do projeto

```text
SyntraStudio/
├── .github/
│   └── workflows/          # Automação de build e releases
├── native/
│   ├── bridge/             # Ponte C/C++ para o OpenRGB
│   ├── CMakeLists.txt      # Compilação do núcleo nativo
│   ├── fetch_openrgb.py    # Obtenção/preparação do OpenRGB
│   └── fetch_lhm.py        # Obtenção da biblioteca de sensores
├── packaging/
│   └── windows/            # PyInstaller, launcher e Inno Setup
├── scripts/
│   └── build-windows.ps1   # Build completo para Windows
├── syntra_studio/
│   ├── devices/            # Integração com dispositivos
│   ├── gui/                # Interface PySide6
│   ├── assets/             # Ícones e recursos visuais
│   ├── canvas.py           # Fontes e composição do Canvas
│   ├── effects.py          # Renderização e loop de efeitos RGB
│   ├── fans.py             # Monitoramento e controle térmico
│   ├── games.py             # Integração com jogos
│   ├── manager.py          # Gerenciamento dos dispositivos
│   ├── updater.py           # Atualização via GitHub Releases
│   └── cli.py               # Interface de linha de comando
├── tests/                  # Testes automatizados
├── CLAUDE.md               # Contexto de desenvolvimento
├── pyproject.toml          # Metadados e dependências Python
└── README.md
```

## Tecnologias

| Tecnologia | Utilização |
|---|---|
| Python 3.12 | Aplicação e lógica principal |
| PySide6 / Qt | Interface gráfica desktop |
| C++17 e CMake | Compilação do núcleo OpenRGB |
| OpenRGB 1.1 | Detecção e controle de dispositivos RGB |
| ctypes | Comunicação Python com a biblioteca nativa |
| LibreHardwareMonitor | Sensores, RPM e controle de ventoinhas |
| pythonnet | Integração Python com a biblioteca .NET |
| PyInstaller | Empacotamento do aplicativo |
| Inno Setup 6 | Instalador para Windows |
| pytest | Testes automatizados |

## Solução de problemas

**Nenhum dispositivo foi encontrado**
- Feche temporariamente softwares que disputam acesso ao mesmo controlador USB, como softwares do fabricante ou outros controladores RGB.
- Execute uma nova busca de dispositivos no Syntra Studio.
- Confira se o dispositivo e seu controlador são compatíveis com o OpenRGB 1.1.

**O RGB de um dispositivo não responde**
- Verifique se outro aplicativo não está controlando o mesmo hardware.
- Alguns dispositivos oferecem efeitos próprios por hardware; outros dependem dos efeitos enviados pelo aplicativo.
- Nem todos os recursos de todos os controladores são equivalentes.

**As ventoinhas ou sensores não aparecem**
- Confira a compatibilidade do hardware com LibreHardwareMonitor.
- Instale o PawnIO quando necessário.
- Tente iniciar o aplicativo como administrador. O controle de ventoinhas da placa-mãe pode depender dessa permissão.

**O RGB da RAM ou de alguns componentes da placa-mãe não aparece**
- Esses dispositivos podem exigir acesso de baixo nível pelo PawnIO e execução elevada.
- O suporte depende do controlador e da placa-mãe.

**O aplicativo não recebe iluminação de um jogo**
- Verifique se a integração correspondente está habilitada.
- No CS2 e Dota 2, confira a instalação do arquivo de configuração GSI e reinicie o jogo.
- No League of Legends, os dados só ficam disponíveis durante uma partida.
- Para jogos via Chroma, confira se a porta local está livre e se outro software não está interceptando a integração.

### Logs

O log da instalação fica em:

```text
%APPDATA%\syntra-studio\syntra-studio.log
```

## Licença e atribuições

O Syntra Studio é distribuído sob a licença **GNU General Public License v2.0 ou posterior (GPL-2.0-or-later)**.

O projeto incorpora o núcleo do OpenRGB, também licenciado sob GPL-2.0. Consulte o arquivo [LICENSE](LICENSE) e os avisos de licença incluídos na distribuição para os termos completos e componentes de terceiros.

- [Repositório Syntra Studio](https://github.com/Morfy3D/SyntraStudio)
- [OpenRGB](https://openrgb.org)
- [LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor)
