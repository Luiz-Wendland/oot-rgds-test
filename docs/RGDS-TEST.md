# Ocarina of Time no RG DS Plus — diagnóstico e reprodução

## Auxiliar de áudio do alto-falante

Para gerar o auxiliar junto do jogo, passe `RGDS_AUDIO_CC` com o caminho para
o GCC AArch64 e, se necessário, `RGDS_AUDIO_CPPFLAGS` e `RGDS_AUDIO_LDFLAGS`
com os caminhos dos cabeçalhos e da libasound do SDK BananaOS. Copie
`rgds-audio-bridge` para `ZeldaOoT/`, junto de `oot`. O jogo continua ARM32;
o auxiliar usa a libasound nativa e a rota `default` do aparelho. Sem o
auxiliar, ou se ele falhar ao abrir, o jogo tenta ALSA direto.

## Estado atual

Este é um alvo experimental de [oot-miyoomini](https://github.com/cacuracaptors/oot-miyoomini) para o Anbernic RG DS Plus, RK3568 (quatro Cortex-A55), BananaOS 0.5.3.6, Linux 7.2.7-banana. A tela superior é DSI-2, 1024×768 a aproximadamente 60 Hz. O código-fonte do BananaLinux declara `CONFIG_COMPAT=y`; a configuração exata da imagem instalada não pôde ser extraída, mas um executável armhf estático e o jogo foram executados no aparelho. O loader armhf padrão está ausente. O jogo e as dependências usam ARM32 com VFP/NEON e ligação estática; não houve mudança no kernel ou nas bibliotecas do sistema.

O renderer do jogo continua por software. O código adicionado em `port/rgds/display.c` apresenta imagens de CPU com buffers DRM/KMS e um viewport 4:3. A captura direta do framebuffer superior confirmou 1024×768 e preenchimento do painel; isso não mede a precisão de todos os efeitos em relação ao N64. A tensão entre a resolução interna e o orçamento de tempo não é um problema de proporção do scanout.

O port permite selecionar 20/30/60 em **F + Start → Gráficos**. A lógica pretendida durante gameplay roda a 20 Hz. O modo de 60 desenha em 1/3, 2/3 e 1,0; o último desenho foi adiado com o mecanismo já existente em `gfx_hook.c`. Isso reduziu trabalho síncrono, mas as quedas voltaram. Não há confirmação de 60 quadros distintos apresentados de forma sustentada. O build que contém o desenho adiado foi instalado em `/roms/ports/ZeldaOoT/oot`.

## Evidência de desempenho

O log da sessão em que o ALSA **não abriu** mostrou janelas de aproximadamente dez segundos com cerca de 20 apresentações base/s e depois 12–14/s. As linhas `[quadros extras]` registraram cerca de 120 desenhos por dois segundos nos trechos rápidos e 76–82 por dois segundos nos mais lentos. Houve picos de duração de desenho na faixa de 46–71 ms. Esses números são de desenhos e chamadas do VI, não de flips DRM confirmados.

Na mesma sessão, a espera do renderer pelo auxiliar subiu de **8–13 para 338–373 ms por segundo**. O uso total do processo caiu de aproximadamente 2,4–2,55 núcleos para 1,85–1,9 núcleos equivalentes. Os dois threads gráficos tinham afinidade com CPU 0 e CPU 1, respectivamente. A CPU estava a 1,992 GHz e ~63 °C na amostra via SSH, com governor `performance`. Uma amostra não exclui variação térmica ou de frequência durante o evento. A ocorrência da queda com ALSA fechado exclui a saída de áudio ativa como condição necessária.

Em outro build/sessão, a medição via DRM confirmou 20–24,5 flips/s no começo, depois 6–7 e, durante uma imagem quase preta congelada, 0 flips de jogo apesar do painel continuar a atualizar. Não reutilizar esses números como se fossem da sessão mais recente. Os glitches visuais atuais ainda não foram reproduzidos de forma controlada.

O log mais recente registrou `max_resolution = 1024`, `retro_filter = 0`, `resolution_target_ms = 14` e 100% dos desenhos em 320×240. O menu ajusta um **limite**, não força o tamanho escolhido. O controlador em `gfx_hires.c` só sobe após amostras consecutivas com custo estimado abaixo do alvo. A opção de diagnóstico `OOT_RES_FIXA=1` chegou a 1024 como largura de desenho em teste ARM32 no QEMU, mas não valida a qualidade nem o desempenho nesse modo no aparelho.

## Evidência de áudio

Há três observações distintas:

1. **O mixer gera PCM.** Com `--wav` em teste local ARM32, um WAV estéreo de ~8 s foi decodificado pelo FFmpeg; pico de −13,1 dBFS e média de −30 dBFS nessa amostra. Isso confirma sinal válido naquela captura, não uma avaliação auditiva do jogo.
2. **O dispositivo pode abrir e tocar.** O `default` do BananaOS direciona o alto-falante pelo plugin `libasound_module_pcm_banana_eq.so` de 64 bits; o processo armhf não pode carregá-lo (`ELFCLASS64`). A correção em `audio_miyoo.c` consulta `ctl.default` e abre `plughw:<placa>,0`, preservando mixer, ADPCM, anel e a saída de 44.100 Hz. Neste aparelho, placa 1 (`aw88166`) é o alto-falante e placa 0 (`rk817hp`) é o fone. Um teste armhf isolado conseguiu enviar 352.558 quadros estéreo à placa 1 sem underruns ALSA; outro encontrou `EBUSY`. O port permite sobrescrever a rota com `OOT_ALSA_DEVICE`.
3. **O silêncio e os cortes não são a mesma falha.** Em uma sessão, a abertura retornou `Device or resource busy` e o jogo ficou sem descritor PCM; o mixer continuou com atividade. Em outra, a placa abriu, mas o log registrou repetidamente que o anel de PCM esvaziou. A métrica `ALSA xruns` conta `-EPIPE`, não esvaziamentos do anel; zero xruns não significa áudio sem glitches. O motivo concreto do `EBUSY` no lançamento ainda não foi identificado.

Para investigar o `EBUSY`, registrar separadamente falhas de `snd_pcm_open` e `snd_pcm_set_params`, comparar uma abertura pelo launcher com uma abertura após a transição da interface e verificar quem possui os descritores de `/dev/snd` no instante da falha. O `--wav` ajuda a separar o mixer da saída. Evitar alterar configurações ou bibliotecas globais.

## Próximo teste controlado

1. Usar uma mesma cena e percurso, separados do tempo no menu. Fixar 320×240, modo 60 e `present_delay = 0`. Registrar o estado do áudio em cada tentativa.
2. Rodar com `--perf` para obter `perf DRM:` e `perf tela:`. O painel opcional mostra uma média móvel por amostras de cerca de meio segundo; compare desenhos, flips, chamadas da lógica e intervalos de apresentação. Flips de jogo são quadros enviados e confirmados, não uma comparação pixel a pixel. O contador de descartes contabiliza casos instrumentados, não todos os possíveis.
3. Comparar `pin_cores = 1` e `pin_cores = 0`, com reinício entre testes e demais opções idênticas. Medir por tempo suficiente para a queda aparecer. Em um ensaio separado, comparar 30 e 60 com a mesma saída de áudio. Não mudar várias variáveis de uma vez.
4. Se a queda persistir, usar `frame_trace = 1` numa sessão curta para cruzar `P` (desenho), `V` (apresentação) e `B` (espera pelo renderer), e usar `perf_trace = 1` só quando necessário. Verificar se a pausa ocorre no renderer principal, no auxiliar, na entrega de completude ou na fila de apresentação. Para o áudio, contar separadamente falhas do ALSA e falta de amostras no anel.

O caminho DRM não é um renderer de GPU. Acelerar apenas a escala ou a cópia não elimina a espera observada entre threads de renderização. Um backend 3D GLES seria outra linha de trabalho, não um pré-requisito para os testes acima.

## Build local

Pré-requisitos: uma cópia própria da ROM **USA Rev 1 (1.1)**, `zeldaret/oot` (referência usada: `62a67e2fecc66386f054973d9557dc327da90e30`), Binutils MIPS para o build de referência e uma toolchain GNU armv7 armhf (testada: Bootlin glibc stable 2024.05). Para o alvo, disponibilizar `libdrm.a` e `libasound.a` armhf e seus headers em um prefixo privado.

Prepare e compile `zeldaret/oot` com `make setup VERSION=ntsc-1.1` e `make VERSION=ntsc-1.1`. Depois, a partir deste checkout:

```bash
ROOT=/path/to/work \
OOT=/path/to/zeldaret-oot \
PORT="$PWD" \
OUT=/path/to/work/build-rgds \
TC=/path/to/toolchain/bin/arm-linux \
RGDS_DEPS=/path/to/armhf-deps \
TARGET_RGDS=1 \
bash tools/oot-build.sh /path/to/work/report.txt
```

O build escreve `oot_headless` e `oot_swapmap.bin`; confira `link.status` e `readelf -h -l`. Preserve o endereço ELF em `0x80400000` e o layout ARM32. No pacote de teste, o launcher `dist/Ocarina of Time.sh` espera `ZeldaOoT/oot`, `ZeldaOoT/oot_swapmap.bin` e, na primeira execução, a ROM própria descompactada ou em ZIP. Para uma execução de desenvolvimento, use o cartucho gerado localmente ou deixe o próprio jogo gerá-lo. O arquivo `.7z` precisa ser extraído. Não publique a ROM, o cartucho, capturas de memória ou o executável de desenvolvimento que contém dados gerados da ROM. Este repositório contém código e instruções, sem esses artefatos.
