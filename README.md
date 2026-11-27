# Prisma RGB

App para controlar o RGB dos seus periféricos, sem depender do Razer Synapse nem do software da Nollie.

**Dispositivos suportados**

| Dispositivo | Recursos |
|---|---|
| Razer BlackWidow V3 (também V3 Pro, TKL e Mini) | Cor por tecla (pintar), efeitos em software, efeitos de hardware (onda, espectro, respiração, reativo, starlight), brilho |
| Controladoras ARGB Nollie (1, 8, 16, 32 canais, firmwares OS2/OS2.1, Nollie 8 Plus, Prism 8) | Cor por LED em cada porta, efeitos em software, sincronizados com o teclado |

**E todo o resto que o OpenRGB reconhece.** Se o [OpenRGB](https://openrgb.org) estiver aberto com o *SDK Server* ligado, o Prisma RGB se conecta a ele e passa a mostrar e controlar também placa-mãe, memórias, placa de vídeo, mouse, headset, fans etc., com os mesmos efeitos e a mesma sincronização. Veja [Integração com o OpenRGB](#integração-com-o-openrgb).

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

## Integração com o OpenRGB

1. Instale o [OpenRGB](https://openrgb.org) (versão 0.9 ou mais nova).
2. No OpenRGB, abra a aba **SDK Server** e clique em **Start Server**. Para não precisar repetir, em *Settings → General* marque *Start at login*, *Start minimized* e *Start server*.
3. Pronto: o Prisma RGB conecta sozinho, mesmo se o OpenRGB for aberto depois. O status aparece na lateral, embaixo de *Procurar dispositivos*.

* Os dispositivos aparecem na lista marcados com **OpenRGB**. Todos os efeitos do app funcionam neles, e os modos próprios de cada aparelho aparecem no seletor como *(OpenRGB)*.
* Conectores ARGB da placa-mãe começam com 0 LEDs no OpenRGB. Informe a quantidade em **Zonas configuráveis**; o Prisma RGB guarda e reaplica sempre que conectar.
* Se o teclado Razer ou a Nollie aparecerem pelos dois caminhos, o app usa o **driver próprio** e ignora a cópia do OpenRGB. Se preferir o contrário (por exemplo, se o driver próprio não funcionar com o seu aparelho), marque a opção no botão **OpenRGB…**.
* Sem o OpenRGB, o app continua funcionando normalmente com os drivers próprios.

## Como funciona

```
prisma_rgb/
  devices/razer.py    protocolo Razer "extended matrix" (feature reports de 90 bytes, interface 3)
  devices/nollie.py   protocolo Nollie (pacotes de 64 bytes "FS" ou 1024 bytes "HS")
  devices/openrgb.py   cliente do SDK do OpenRGB (protocolo de rede, porta 6742)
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

## Testes

```bash
pip install -e ".[dev]"
```

```bash
pytest
```

Os testes conferem byte a byte os pacotes enviados a cada dispositivo, usando um transporte USB falso.
