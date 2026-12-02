# SuperFrame Isengard — protocolo serial experimental

## Transporte
- USB-serial: CH340, VID:PID `1A86:7523`
- Porta: detectada pelo pyserial (ex.: COM3)
- Baud rate: 115200
- Formato: 8 data bits, sem paridade, 1 stop bit (8N1)
- Sem controle de fluxo documentado

## Frame de status
```text
01 01 TT TT PP PP FF FF
```

- `01 01`: comando e registro de temperatura
- `TT TT`: temperatura em décimos de °C, inteiro de 16 bits big-endian
- `PP PP`: RPM da bomba, inteiro de 16 bits big-endian
- `FF FF`: RPM das fans, inteiro de 16 bits big-endian
- Resposta esperada: byte `21` (ACK)
- O enquadramento publicado não usa checksum.

## Keepalive
```text
02 01 00
```
Enviado a cada 69 segundos para manter o display ativo.

## Limites usados pelo Syntra
- Temperatura: 0,0 a 99,9 °C
- RPM: 0 a 9999
- Intervalo configurável: 0,5 a 10 segundos; padrão 1 segundo
- Transmissão automática quando o CH340 está presente e os três sensores estão selecionados; pode ser pausada pela interface.

## Estado de validação
O formato foi documentado no projeto público [super-monitor-ch340](https://github.com/MaickonPrebianca/super-monitor-ch340), que declara teste em um SuperFrame Isengard Smart 240 mm e lista o CH340 `1A86:7523`. Isso não prova compatibilidade elétrica/firmware com todas as variantes. A variante SF-W360B-S de 360 mm ainda precisa de confirmação no equipamento físico. O Syntra deve reportar ACK ou erro e nunca declarar que a tela atualizou sem essa confirmação.

O protocolo é usado somente para telemetria da tela. Não enviar comandos de desligamento, imagem, PWM, bomba, fan ou RGB.
