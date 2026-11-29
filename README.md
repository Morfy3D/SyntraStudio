# Prisma RGB

App para controlar o RGB dos seus periféricos, sem depender do Razer Synapse, do software da Nollie nem do OpenRGB instalado. Tudo passa pelo núcleo do OpenRGB embutido no app.

**Dispositivos suportados:** tudo o que o [OpenRGB](https://openrgb.org) 1.1 reconhece (teclados como o Razer BlackWidow V3, controladoras ARGB como as Nollie, placa-mãe, memórias, placa de vídeo, mouse, headset, fans e centenas de outros), sem precisar do OpenRGB: o núcleo dele vem embutido no app. Todos recebem os mesmos efeitos e a mesma sincronização, e os modos próprios de cada aparelho também aparecem. Veja [OpenRGB embutido](#openrgb-embutido).

## Download (Windows)

Baixe o instalador **PrismaRGB-Setup-x.y.z.exe** na página de [Releases](https://github.com/VelaSmart/prisma-rgb/releases/latest) e execute-o. Ele não pede administrador.

* Cria atalhos no Menu Iniciar e, se você quiser, na área de trabalho.
* Opção de **iniciar com o Windows**, que dá para mudar depois pelo menu do ícone na bandeja.
* **Atualização automática:** ao abrir, o app consulta o GitHub. Se houver versão nova, mostra as novidades e, com um clique, baixa, instala e reabre sozinho. Também dá para verificar manualmente em *Verificar atualizações*.
* O log fica em `%APPDATA%\prisma-rgb\prisma-rgb.log`, útil se algo der errado.

> Por enquanto o instalador não tem assinatura digital, então o Windows SmartScreen pode avisar "o Windows protegeu o computador". Clique em **Mais informações → Executar assim mesmo**.

## Instalação a partir do código (Windows, Linux, macOS)

Requer Python 3.10 ou mais novo.

```bash
git clone https://github.com/VelaSmart/prisma-rgb.git
```

```bash
cd prisma-rgb
```

```bash
python -m venv .venv
```

Ative o ambiente (`.venv\Scripts\activate` no Windows, `source .venv/bin/activate` no Linux/macOS) e instale:

```bash
pip install -e .
```

### Antes de usar

* **Feche o Razer Synapse e o software da Nollie.** Eles disputam o acesso ao USB e sobrescrevem as cores.

## Uso

### Interface gráfica

```bash
prisma-rgb
```

A interface (PRISMA) tem uma lateral com **Todos os dispositivos**, a lista de aparelhos (cada um com a faixa da luz que está saindo agora), **Perfis** e **Ajustes**:

* **Todos os dispositivos:** um efeito para todos os aparelhos marcados, no mesmo ritmo. Dá para tirar aparelhos da lista e apagar ou acender tudo.
* **Um aparelho:** renomeie e troque o ícone (clique no nome ou no ícone), escolha o efeito do app ou um modo do próprio aparelho, cores, brilho, velocidade e direção (só aparece o que o modo aceita). Teclados mostram as teclas para pintar.
* **Saídas** (Nollie, headers ARGB e outras zonas): dê nome e tipo a cada saída (fan, bomba do water cooler, fita…), informe quantos LEDs há nela e, se quiser, ligue **Efeito próprio** para ela ter cor e efeito diferentes do resto do aparelho.
* **Perfis:** salve o estado atual e reaplique, renomeie, duplique, substitua ou exclua. Aparelhos ausentes são pulados.
* **Barra de título própria:** tema claro/escuro e o sino de notificações, que mostra quando há atualização.
* Ao fechar a janela, o app continua na bandeja do sistema para manter os efeitos animados. Para sair, use **Sair** no menu da bandeja.
* `prisma-rgb --minimized` inicia direto na bandeja (bom para colocar na inicialização do sistema).

### Linha de comando

```bash
prisma-rgb-cli list
```

```bash
prisma-rgb-cli nollie --leds 30,30,24
```

```bash
prisma-rgb-cli set --mode sw:static --color "#ff0044"
```

```bash
prisma-rgb-cli set --device razer --mode hw:wave
```

```bash
prisma-rgb-cli set --mode sw:color_wave --color "#00ffcc" --color "#ff00aa" --speed 1.5
```

```bash
prisma-rgb-cli run
```

Os modos `sw:*` são calculados pelo app; os animados exigem o app (ou `prisma-rgb-cli run`) rodando. Os modos `hw:*` ficam gravados no teclado e funcionam com o app fechado.

## OpenRGB embutido

O núcleo do OpenRGB 1.1 (detecção e drivers, sem a interface dele) é compilado como biblioteca (`prisma_openrgb.dll`) e roda dentro do Prisma RGB.

* Os dispositivos aparecem na lista marcados com **OpenRGB**. Todos os efeitos do app funcionam neles, e os modos próprios de cada aparelho aparecem no seletor como *(OpenRGB)*.
* A detecção roda em segundo plano ao abrir o app; o andamento aparece na lateral (*OpenRGB procurando… %*) e a lista se atualiza sozinha quando termina. **Procurar dispositivos** refaz a detecção.
* Conectores ARGB da placa-mãe começam com 0 LEDs. Informe a quantidade em **Zonas configuráveis**; o Prisma RGB guarda e reaplica sempre que abrir.
* **Memória RAM e algumas placas-mãe** precisam do driver **PawnIO** (opção *Drivers opcionais* no instalador, que baixa o instalador oficial em [pawnio.eu](https://pawnio.eu)) e de o app rodar como administrador. Use **OpenRGB… → Reabrir como administrador**. Teclados, mouses, controladoras USB, fitas e fans USB funcionam sem isso.
* As configurações internas do núcleo ficam em `%APPDATA%\prisma-rgb\openrgb`.

### Build local completo (Windows)

Com Python 3.12, Visual Studio 2022 Build Tools (C++) e, para o instalador, Inno Setup 6:

```powershell
.\scripts\build-windows.ps1 -Installer
```

Roda os testes, compila o núcleo do OpenRGB, gera `dist\PrismaRGB\PrismaRGB.exe` e o instalador. Builds seguintes são incrementais.

### Compilando o núcleo

O GitHub Actions faz isso sozinho. Para compilar localmente (CMake 3.20+ e um compilador C++17; no Linux, também `libusb-1.0`, `hidapi` e `mbedtls`):

```bash
python native/fetch_openrgb.py
```

```bash
cmake -S native -B native/build -DCMAKE_BUILD_TYPE=Release
```

```bash
cmake --build native/build --config Release --parallel
```

O script baixa o código do OpenRGB numa versão travada e conferida por SHA-256. O `native/CMakeLists.txt` compila só o núcleo, sem Qt, junto com a ponte em C de `native/bridge/`. A primeira compilação leva vários minutos (são ~1.100 arquivos).

## Como funciona

```
prisma_rgb/
  devices/openrgb.py   OpenRGB embutido: carrega a biblioteca nativa e lê os dispositivos
native/               ponte em C + CMake que compila o núcleo do OpenRGB
  effects.py          efeitos em software e loop a ~30 fps
  manager.py          liga configuração, dispositivos e efeitos
  config.py           configuração em JSON (%APPDATA%/prisma-rgb ou ~/.config/prisma-rgb)
  gui/app.py          interface PySide6
  cli.py              linha de comando
```

Os valores dos protocolos (IDs USB, comandos, mapas de canais) foram conferidos com o [OpenRazer](https://github.com/openrazer/openrazer) e o [OpenRGB](https://gitlab.com/CalcProgrammer1/OpenRGB). O código é próprio.

### Adicionando um novo periférico

Crie uma classe em `prisma_rgb/devices/` que herde de `Device`, implemente `zones` e `set_frame()` (e, se houver, `hardware_effects()`/`apply_hardware_effect()`), escreva uma função `match()` e registre-a em `registry.py`.

## Lançando uma nova versão

1. Mude `__version__` em `prisma_rgb/__init__.py` (ex.: `0.2.0`).
2. Faça commit e envie para a `main`.

O GitHub Actions (`.github/workflows/build.yml`) percebe que a versão `v0.2.0` ainda não existe, roda os testes, gera o `PrismaRGB.exe` com PyInstaller, testa se ele abre, monta o instalador com Inno Setup e publica a Release com o `PrismaRGB-Setup-0.2.0.exe` (criando a tag). A partir daí, quem tem o app instalado recebe o aviso de atualização. Enviar uma tag `v*` manualmente também funciona.

Todo push que não seja uma versão nova também gera o instalador como *artefato* do Actions, para testar antes de lançar.

## Licença

O Prisma RGB é software livre sob a **GNU GPL, versão 2 ou posterior** (veja [LICENSE](LICENSE)), porque inclui o núcleo do OpenRGB, também GPL-2.0. O instalador inclui a licença do OpenRGB (`OpenRGB-LICENSE.txt`); o código-fonte exato do OpenRGB usado é baixado por `native/fetch_openrgb.py` (versão `release_1.1`, sem modificações). Outros componentes: hidapi, libusb (LGPL-2.1), mbedtls (Apache-2.0), PawnIOLib e PySide6/Qt (LGPL-3.0).

## Testes

```bash
pip install -e ".[dev]"
```

```bash
pytest
```

Os testes conferem byte a byte os pacotes enviados a cada dispositivo, usando um transporte USB falso. Se a biblioteca do OpenRGB estiver compilada, um teste extra carrega o núcleo de verdade com os *dispositivos de depuração* do OpenRGB.
