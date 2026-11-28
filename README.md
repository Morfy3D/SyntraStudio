# Prisma RGB

App para controlar o RGB dos seus periféricos, sem depender do Razer Synapse nem do software da Nollie.

**Dispositivos suportados**

| Dispositivo | Recursos |
|---|---|
| Razer BlackWidow V3 (também V3 Pro, TKL e Mini) | Cor por tecla (pintar), efeitos em software, efeitos de hardware (onda, espectro, respiração, reativo, starlight), brilho |
| Controladoras ARGB Nollie (1, 8, 16, 32 canais, firmwares OS2/OS2.1, Nollie 8 Plus, Prism 8) | Cor por LED em cada porta, efeitos em software, sincronizados com o teclado |

**E todo o resto que o OpenRGB reconhece, sem precisar do OpenRGB.** O Prisma RGB traz o núcleo do [OpenRGB](https://openrgb.org) embutido: placa-mãe, memórias, placa de vídeo, mouse, headset, fans e centenas de outros dispositivos aparecem no app, com os mesmos efeitos e a mesma sincronização. Não é preciso instalar nem abrir o OpenRGB. Veja [OpenRGB embutido](#openrgb-embutido).

> Só o BlackWidow V3 com cabo (`1532:024E`) e as Nollie são o foco inicial. As outras variantes do V3 usam os mesmos parâmetros do OpenRGB, mas ainda não foram testadas no hardware.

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
* **Linux:** instale as regras udev para não precisar de root:

  ```bash
  sudo cp packaging/linux/60-prisma-rgb.rules /etc/udev/rules.d/
  ```

  ```bash
  sudo udevadm control --reload-rules && sudo udevadm trigger
  ```

  Se o driver `openrazer` estiver carregado, ele também disputa o teclado. Descarregue-o antes de usar.

## Uso

### Interface gráfica

```bash
prisma-rgb
```

* Escolha o dispositivo na lateral, o **Modo**, as cores, a velocidade e o brilho. As mudanças são aplicadas na hora e salvas sozinhas.
* **Personalizado (pintar LEDs):** clique e arraste nas teclas da prévia para pintá-las com a cor 1.
* **Nollie:** informe quantos LEDs existem em cada porta em *Portas ARGB* e clique em **Aplicar portas**. A controladora não detecta isso sozinha.
* **Sincronizar todos os dispositivos:** o mesmo efeito em tudo, no mesmo ritmo.
* Ao fechar a janela, o app continua na bandeja do sistema para manter os efeitos animados. Para sair, use **Sair** no menu da bandeja.
* `prisma-rgb --minimized` inicia direto na bandeja (bom para colocar na inicialização do sistema).
* `prisma-rgb --demo` abre com dispositivos simulados, para testar sem hardware.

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
* O teclado Razer e a Nollie usam o **driver próprio** do Prisma RGB, e o OpenRGB embutido nem abre esses aparelhos. Se preferir o driver do OpenRGB para eles (por exemplo, se o próprio não funcionar com o seu aparelho), marque a opção no botão **OpenRGB…** e reinicie o app.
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
  devices/razer.py    protocolo Razer "extended matrix" (feature reports de 90 bytes, interface 3)
  devices/nollie.py   protocolo Nollie (pacotes de 64 bytes "FS" ou 1024 bytes "HS")
  devices/openrgb.py   OpenRGB embutido: carrega a biblioteca nativa e lê os dispositivos
native/               ponte em C + CMake que compila o núcleo do OpenRGB
  devices/registry.py detecção via hidapi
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
