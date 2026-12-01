# Syntra Studio

App para controlar o RGB e as fans dos seus periféricos, sem depender do Razer Synapse, do software da Nollie nem do OpenRGB instalado. Tudo passa pelo núcleo do OpenRGB embutido no app.

**Dispositivos suportados:** tudo o que o [OpenRGB](https://openrgb.org) 1.1 reconhece (teclados, controladoras ARGB, placa-mãe, memórias, placa de vídeo, mouse, headset, fans e centenas de outros). Todos recebem os mesmos efeitos e a mesma sincronização.

## Download (Windows)

Baixe o instalador **SyntraStudio-Setup-x.y.z.exe** na página de [Releases](https://github.com/Morfy3D/syntra-studio/releases/latest) e execute-o. Ele não pede administrador.

* Cria atalhos no Menu Iniciar e, se você quiser, na área de trabalho.
* Opção de **iniciar com o Windows**.
* **Atualização automática:** ao abrir, o app consulta o GitHub. Se houver versão nova, mostra as novidades e, com um clique, baixa, instala e reabre sozinho.
* O log fica em `%APPDATA%\syntra-studio\syntra-studio.log`.

> O instalador não tem assinatura digital, então o Windows SmartScreen pode avisar "o Windows protegeu o computador". Clique em **Mais informações → Executar assim mesmo**.

## Funcionalidades

* **Efeitos RGB** sincronizados em todos os dispositivos (estático, gradiente, respiração, arco-íris, onda, estrelas e mais)
* **Canvas** (estilo SignalRGB): efeitos procedurais, vídeo/GIF e espelhamento de tela distribuídos pelos LEDs
* **Controle de fans**: curvas personalizadas, presets (silenciosa, equilibrada, desempenho, máxima), RPM ao vivo, failsafe e identify
* **Perfis**: salve e restaure toda a configuração com um clique
* **Modo liberado**: devolve o dispositivo ao software do fabricante
* **Identify**: pisca o dispositivo/saída/fan para fácil identificação
* Tema claro e escuro

## Build local (Windows)

Pré-requisitos: Python 3.12, Visual Studio 2022 Build Tools (C++) e Inno Setup 6 (para o instalador).

```powershell
.\scripts\build-windows.ps1 -Installer
```

Roda os testes, compila o núcleo do OpenRGB, gera `dist\SyntraStudio\SyntraStudio.exe` e o instalador.

## Licença

Syntra Studio é software livre sob a **GNU GPL, versão 2 ou posterior** (veja [LICENSE](LICENSE)), porque inclui o núcleo do OpenRGB, também GPL-2.0.

## Testes

```bash
pip install -e ".[dev]"
pytest
```
