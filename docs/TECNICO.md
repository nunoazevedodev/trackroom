# Track Room — detalhes técnicos

Decisões de projeto, testes, desempenho e histórico de mudanças. Para instalar e usar, veja o [README](../README.md).

## Escolhas técnicas

### Modelo de separação: Demucs v4 (Hybrid Transformer)
| Modelo | Faixas | Qualidade (SDR médio, MUSDB18-HQ) | Na GTX 1650 | Licença |
|---|---|---|---|---|
| `htdemucs_ft` (padrão) | vocal, bateria, baixo, outros | ~9,0 dB | ~1× a duração da música | MIT |
| `htdemucs` | as mesmas 4 | ~8,8 dB | ~0,5× a duração | MIT |
| `htdemucs_6s` | + guitarra, piano | piano fraco, guitarra razoável | ~0,5× a duração | MIT |
| `guitar_hq` (**com guitarra, alta qualidade**) | vocal, bateria, baixo, guitarra, piano, outros | vocal/bateria/baixo do `htdemucs_ft` + guitarra/piano/outros do `htdemucs_6s` | ~1× a duração (5 redes, uma por vez) | MIT |

**Guitarra base × solo:** não existe hoje modelo aberto e confiável para essa separação (o único que encontrei é proprietário, do Moises). Por isso as guitarras ficam numa única faixa. A arquitetura aceita um novo modelo se surgir um (veja *Estendendo*).

**Verificação do `guitar_hq`:** as faixas têm exatamente a duração do original e ficam alinhadas na mesma amostra. Somadas, reconstroem a mixagem com SNR de 18 dB (contra 21 dB do `htdemucs_ft` e 30 dB do `htdemucs`): combinar modelos diferentes deixa a soma um pouco menos fiel, o que não se percebe com todas as faixas em 100%.

**Por que não BS-RoFormer?** Ele separa vocais melhor (~11–12 dB nos vocais), mas os checkpoints de melhor qualidade são de 2 faixas (vocal/instrumental) ou treinados pela comunidade com licenças e procedência variadas. Além disso, ele pesa mais em VRAM e tempo numa GPU de 4 GB. O Demucs v4 é o melhor equilíbrio entre qualidade, 4–6 faixas, licença MIT e uso viável com 4 GB de VRAM e 8 GB de RAM. A arquitetura permite adicionar outro modelo depois (veja *Estendendo*).

### Desempenho e memória (Ryzen 5 / GTX 1650 4 GB / 8 GB RAM)
- **Detecção de hardware** na inicialização (`app/hardware.py`): usa CUDA se houver pelo menos 2,5 GB de VRAM livre; caso contrário, CPU.
- **Fallback automático**: se a GPU ficar sem memória no meio do processamento, o job continua na CPU.
- **Processamento em blocos** de 30 s com crossfade de 4 s: o uso de RAM é constante, seja a música de 3 ou de 30 minutos.
- **Cada job roda num processo separado**: toda a RAM e VRAM do PyTorch é devolvida ao sistema no fim, e um travamento não derruba o servidor.
- **Fila com um job por vez**: num PC de 8 GB, dois jobs simultâneos não caberiam na memória.
- Para forçar um dispositivo, defina `TRACKROOM_DEVICE=cpu` ou `TRACKROOM_DEVICE=cuda` antes de rodar o `start.bat`.

### Qualidade de áudio
- O original é guardado intacto.
- Internamente o áudio é decodificado para WAV float 32-bit, 44,1 kHz estéreo (taxa de treino do Demucs), com reamostragem sinc de alta qualidade.
- As faixas são salvas em **FLAC 24-bit** (sem perdas). Se a soma passar de 0 dBFS, um único ganho é aplicado a todas as faixas para evitar clipping sem alterar a mixagem relativa.

### Análise musical (`app/analysis.py`)
- **Tonalidade**: cromagrama CQT com estimativa de afinação, ponderado por energia, correlacionado com os perfis de Krumhansl-Kessler e Temperley (24 tonalidades). A **confiança** combina a margem sobre a 2ª opção e a concordância de janelas de ~20 s com a tonalidade global. São mostradas alternativas; com confiança muito baixa a tonalidade aparece com "?". Usa as faixas sem bateria.
- **BPM**: autocorrelação da envoltória de onsets com um *pente métrico* (verifica periodicidade em L, 2L, 3L, 4L e subdivisão em L/2, o que elimina erros de 2/3 e a maioria dos erros de metade/dobro), prior log-normal centrado em 120 BPM e refinamento por beat tracking (regressão dos tempos das batidas). Usa a faixa de bateria. As alternativas ×½ e ×2 aparecem na tela.
- Validado com sinais sintéticos (C, Am e G detectados; 90/103/128/140 BPM exatos).

### Velocidade e tom em tempo real
- **Velocidade**: `playbackRate` idêntico em todas as faixas, aplicado no mesmo instante. Por isso a sincronia continua exata.
- Mudar a velocidade por reamostragem também altera o tom em 12·log2(velocidade) semitons. **Um único** pitch shifter em tempo real no master, o [Signalsmith Stretch](https://signalsmith-audio.co.uk/code/stretch/) (MIT, WASM/AudioWorklet), cancela essa variação e aplica a transposição escolhida. Usar um só processador depois da mixagem (e não um por faixa) mantém a sincronia e economiza CPU.
- **Latência**: o processador adiciona ~120 ms, compensados no cursor, na timeline e no metrônomo. Em 100% / 0 semitom ele fica fora do caminho do áudio.
- **Verificado com tom puro de 440 Hz**: 75% + 2 st → 493,7 Hz (esperado 493,9); 100% − 3 st → 370,6 Hz (esperado 370,0); 75% e 125% sem transposição → 439,5 e 440,9 Hz (esperado 440).

### Reprodução (`frontend/src/audio/MultitrackEngine.ts`)
Web Audio API: todas as faixas decodificadas em `AudioBuffer` e iniciadas com o **mesmo timestamp**, com sincronia em nível de amostra. Volume, mute e solo apenas mudam `GainNode`s com rampa suave: sem cortes, sem regerar áudio. O metrônomo usa agendamento antecipado no relógio do áudio e pode ser alinhado à primeira batida detectada.

## Organização dos dados

```
data/
  library.sqlite3              banco (WAL: resiste a fechamento inesperado)
  songs/<id>/
    original.<ext>             arquivo importado, intacto
    stems/<faixa>.flac         faixas separadas
    meta.json                  espelho legível do registro (gravação atômica)
```
- **Duplicatas**: o SHA-256 do arquivo é calculado na importação. Se a música já existir, o projeto existente (com seus ajustes) é aberto em vez de processar de novo.
- **Recuperação**: jobs interrompidos (app fechado no meio) voltam para a fila automaticamente na próxima inicialização.
- **Backup**: basta copiar a pasta `data/`.
- **Migrações**: o esquema do banco é versionado (`PRAGMA user_version`, lista `MIGRATIONS` em `backend/app/db.py`). Antes de atualizar, o arquivo é copiado para `library.v<N>.bak`. Para mudar o esquema, **acrescente** uma migração ao fim da lista; nunca edite uma já existente.

## Testes
```powershell
cd backend
.venv\Scripts\python -m pytest
```
Cobrem a importação (formatos inválidos, arquivos corrompidos, duplicatas), metadados, pastas, busca, persistência do mixer, exclusão de arquivos, migração de um banco antigo e a detecção de tonalidade e BPM em sinais com resposta conhecida. Testes do frontend (metrônomo em loop e com velocidade alterada, transposição de tonalidade):
```powershell
cd frontend
npm test
```
Os testes do backend usam uma pasta de dados temporária e nunca tocam na sua biblioteca.

## Estrutura do código

```
backend/app/
  main.py          API REST (FastAPI) + servidor da interface
  config.py        caminhos, formatos, modelos disponíveis
  db.py            SQLite
  storage.py       diretório por música, meta.json
  worker.py        fila (thread) que inicia o pipeline em subprocesso
  pipeline.py      preparar → separar → analisar (processo filho, progresso em JSON)
  separation.py    Demucs em blocos + fallback GPU→CPU + FLAC
  analysis.py      tonalidade e BPM
  waveform.py      formas de onda (min/máx a cada 10 ms, em cache ao lado da faixa)
  multitrack.py    importação multipista: classificar, alinhar e somar faixas
  musicbrainz.py   busca de metadados (limite de 1 req/s, cache)
  providers.py     fontes legais de multitracks (somente links e termos)
  settings.py      configurações do usuário (data/settings.json)
  audio_io.py      FFmpeg (binário incluído via imageio-ffmpeg)
  hardware.py      detecção de GPU/VRAM/RAM
frontend/src/
  App.tsx                  estado da biblioteca e seleção
  api.ts / types.ts        cliente tipado da API
  audio/MultitrackEngine.ts  player multifaixa
  audio/Metronome.ts         metrônomo
  components/
    Player.tsx             área de trabalho do projeto (motor de áudio, layout, persistência)
    Timeline.tsx           régua, formas de onda, cursor, zoom, seleção, canais alinhados
    ChannelStrip.tsx       canal de um instrumento (volume, M, S, atividade, medidor)
    BottomBar.tsx          transporte + velocidade, tom, BPM, metrônomo, volume
    AnalysisPanel / LoopsPanel / SeparationPanel   ferramentas do painel lateral
    SongHeader, Sidebar, SongView, ImportPanel, MultitrackImport, SearchPanel, OriginalTracks
    ui.tsx                 slider, popover, divisor redimensionável, ícones (SVG próprios)
  styles.css               tema (variáveis CSS, fácil de trocar)
```

## Estendendo

- **Novo modelo Demucs**: adicione uma entrada em `MODELS` (`backend/app/config.py`) e rode `backend\.venv\Scripts\python -m app.download_models`.
- **Modelo composto** (cada faixa vinda do melhor modelo): use `"parts": [(modelo, [faixas]), ...]` em `MODELS`, como no `guitar_hq`. As redes rodam uma de cada vez para caber na memória.
- **Outro tipo de modelo** (ex.: BS-RoFormer via `audio-separator`): implemente uma função com a mesma assinatura de `separation.separate(src_wav, out_dir, model_name, device, progress) -> ({faixa: caminho}, device)` e escolha a função em `pipeline.py` conforme o modelo.
- **Nova análise** (ex.: acordes): adicione uma função em `analysis.py` e inclua o resultado no dicionário retornado por `analyze()`. Ele é salvo em `analysis` (JSON) automaticamente; depois, acrescente o campo em `types.ts` e mostre no `AnalysisPanel`.
- **Nova fonte de multitracks**: acrescente-a em `backend/app/providers.py`. Só inclua fontes autorizadas pelos detentores dos direitos. Se a fonte tiver API pública e permitir uso automatizado, um provedor pode implementar uma busca real; hoje nenhuma das listadas oferece isso.
- **Regras de classificação de faixas**: `_RULES` em `backend/app/multitrack.py`. A ordem importa: a primeira regra que casar define o grupo.
- **Nome de instrumento**: `STEM_LABELS` em `frontend/src/labels.ts`.
- **Visual**: só `styles.css` e os componentes; a lógica de áudio fica em `audio/` e não depende da interface.
- **Desenvolvimento da interface com recarga automática**: rode o backend (`start.bat`) e, em outro terminal, `cd frontend && npm run dev` (abre em `http://localhost:5173`, com a API redirecionada).

## Resultados dos testes finais (GTX 1650 4 GB, Ryzen 5, 8 GB de RAM)

| Teste | Resultado |
|---|---|
| Música de **13:50**, `htdemucs_ft`, GPU | 6,2 min; pico de ~3,1 GB no processo; memória estável do início ao fim (sem vazamento) |
| Música de 4:35, `htdemucs_ft`, GPU | ~2,5 min |
| Música de 4:00, `htdemucs`, **somente CPU** | 3,5 min (≈0,9× a duração); pico de 2,5 GB |
| Trecho de 40 s, `guitar_hq` (6 faixas), GPU | 36 s |
| Multitrack de 4 faixas × 4:35 | 24 s; saída idêntica à entrada × um ganho comum (resíduo de ~130 dB) |
| Sincronia (todos os projetos) | todas as faixas com a mesma duração do original e alinhadas na amostra 0 |
| Excluir uma música durante o processamento | processos (Python e FFmpeg) encerrados, pasta removida, nenhum processo órfão |
| Fechar o app no meio de um job | job retomado automaticamente na próxima inicialização |
| Navegador com a música de 13:50 aberta | ~1,2 GB enquanto aberta, liberados ao trocar de projeto |

**Verificar a biblioteca a qualquer momento:**
```powershell
cd backend
.venv\Scripts\python -m tools.check_library
```
Para cada projeto, confere se os arquivos existem, se todas as faixas têm a mesma duração do original, se estão alinhadas e se a soma reconstrói o original. Com `--quick`, só confere arquivos e durações.

### Memória no Windows (importante neste PC)
O Windows tem um limite de **memória virtual** (RAM + arquivo de paginação). Neste PC ele é de 19,8 GB, com a paginação **fixa** em 12 GB, e com vários programas abertos sobravam só ~2,9 GB. O processamento precisa de ~3 GB, porque só carregar o PyTorch com CUDA já ocupa ~1 GB. O que foi feito para lidar com isso:
- separação em blocos (memória constante para qualquer duração) e redes do `htdemucs_ft` carregadas uma por vez;
- análise de tonalidade e BPM em um **processo separado, sem PyTorch**, iniciado depois que a separação termina e devolve a memória;
- **uma nova tentativa automática** (após 20 s) quando um job cai por falta de memória; se só a análise falhar, a separação já feita é aproveitada.

Se mesmo assim faltar memória: feche programas pesados (o app Moises, por exemplo, usava ~1,1 GB). Se puder, configure a paginação como "gerenciada pelo sistema" (Configurações avançadas do sistema → Desempenho → Memória virtual).

## Limitações conhecidas
- **Memória no navegador**: as faixas são decodificadas por completo para garantir sincronia perfeita (~100 MB por faixa a cada 5 minutos; a tela de carregamento mostra a estimativa). Uma música de 14 min com 6 faixas passaria de 1,5 GB.
- **Tonalidade**: músicas modais, com modulação ou atonais podem gerar confusão entre relativa maior e menor. Por isso a confiança e as alternativas aparecem na tela.
- **Velocidade/tom**: com transposições grandes (±7 semitons ou mais) e velocidades extremas (perto de 50% ou 150%), o processamento em tempo real pode deixar a voz levemente metálica. É o limite de qualquer pitch shifter em tempo real.
- **BPM**: andamentos muito ambíguos (ex.: 87 vs 174) dependem do prior; confira as alternativas mostradas. Assume andamento aproximadamente constante.
- **Piano** no `htdemucs_6s` tem qualidade limitada (limitação do próprio modelo).

## Atualização: playlists, metrônomo nas batidas, visual preto e branco

- **Playlists** (topo da barra lateral): `+ Playlist` cria; arraste músicas da Biblioteca para o nome da playlist para adicionar;
  arraste dentro da playlist ou da Biblioteca para mudar a ordem (a linha branca mostra onde vai cair); ✕ tira da playlist
  sem apagar a música. As antigas "pastas" viraram playlists automaticamente (migração 4 do banco). "Recentes" foi removido.
- **Metrônomo**: a análise agora guarda a posição de cada batida (`analysis.beats`, ~6 ms de resolução, atraso de detecção
  de ~10 ms compensado). Ligado com "Alinhar às batidas da música", ele entra na próxima batida real da música, não no
  momento do clique, e acompanha variações de andamento da gravação. Se você editar o BPM, ele volta à grade fixa.
  Projetos antigos: `backend\.venv\Scripts\python -m tools.reanalyze` (já executado na biblioteca atual).
- **Ferramentas**: confiança e alternativas de tom e BPM ficam nos popovers Tom/BPM da barra inferior; trechos salvos
  no botão "Trechos" ao lado do loop (e "Salvar trecho…" na barra de seleção); reprocessamento no lápis ao lado do título.
- **Paleta**: preto, branco e cinzas (tokens em `styles.css`); vermelho só para erros.
- Testes: backend 52 passaram; frontend 12 passaram.

## Capas dos álbuns

Cada música ganha a capa do **disco original** automaticamente (`backend/app/covers.py`):
1. **iTunes Search API** (Apple, grátis, sem conta), por artista + título: ignora álbuns ao vivo, coletâneas,
   covers e tributos e escolhe o lançamento mais antigo (o disco original). Se o álbum estiver vazio ou for um
   ao vivo/coletânea, ele é preenchido com o disco original;
2. senão, o **Cover Art Archive** (MusicBrainz), que requer o contato da aba Pesquisar;
3. por último, a imagem embutida no arquivo (em arquivos tirados de vídeos ela costuma ser a miniatura do vídeo).

Busca ao importar, ao corrigir título/artista/álbum, e ao iniciar o servidor para músicas sem capa. No lápis ao lado do
título: "Buscar capa" (de novo) ou "Escolher imagem…" (sua própria imagem, que não é trocada automaticamente).
Arquivo: `data/songs/<id>/cover.jpg`. Testes: backend 55 passaram.

## Importar de um link do YouTube

Em **Importar → Link do YouTube**: informe a música e a banda, cole o link do vídeo e clique em **Baixar e separar**.
O app baixa só o áudio (com [yt-dlp](https://github.com/yt-dlp/yt-dlp), melhor qualidade disponível, sem reconverter)
e coloca na fila de separação como um arquivo importado; a capa vem pelo nome da música e da banda.
Também aparece nos resultados da aba Pesquisar ("Importar de um link do YouTube"), já com os nomes preenchidos.

- Aceita só vídeos únicos de youtube.com / youtu.be / music.youtube.com (não playlists, canais ou outros sites).
- Vídeos privados, com restrição de idade ou com mais de 1 hora são recusados com uma mensagem.
- Use apenas para músicas que você tem o direito de usar (os Termos do YouTube restringem downloads).
- Se um dia o YouTube mudar e o download parar de funcionar, atualize o yt-dlp: na pasta `backend`,
  `uv lock --upgrade-package yt-dlp` e depois `uv sync`.

## App de PC (janela própria)

O atalho **Track Room** da área de trabalho abre o app numa janela própria (Edge WebView2, via
[pywebview](https://pywebview.flowrl.com/)): sem navegador, sem janela preta, com o ícone do Track Room.
O servidor roda dentro do app e **para quando você fecha a janela**.

- Atalho: `backend\.venv\Scripts\pythonw.exe -m app.desktop` (pasta de trabalho `backend`).
- Clicar no atalho com o app já aberto só traz a janela para frente (não abre outro).
- As preferências da interface (tamanhos dos painéis, última música) ficam em `data\webview`.
- Erros de inicialização aparecem numa caixa de mensagem; o registro fica em `data\server.log`.
- `start.bat` continua funcionando para usar no navegador.

## Tablaturas (alphaTab)

O botão com o desenho das casas, ao lado do exportar, abre um painel à direita (cerca de 1/3 da
tela; as faixas encolhem ao lado). Nele:

- **Importar** arquivos **Guitar Pro** (`.gp`, `.gp3`, `.gp4`, `.gp5`, `.gpx`) e **MusicXML**
  (`.musicxml`, `.xml`, `.mxl`). Ficam em `data/songs/<id>/tabfiles/` com um `index.json` de
  configurações por arquivo (faixa mostrada, faixa separada ligada, sincronia).
- A renderização é do **[alphaTab](https://www.alphatab.net/)** (MPL-2.0), no navegador, em
  "Tab" ou "Partitura + tab".
- **O player do app continua sendo o único relógio.** O alphaTab roda no modo
  `PlayerMode.EnabledExternalMedia`: não toca áudio. A cada quadro, o tempo audível do player
  (já com velocidade, buscas e loop) é convertido para o tempo da partitura e enviado com
  `output.updatePosition()`; o alphaTab move o cursor, destaca as notas e rola sozinho. Clicar numa
  nota faz o caminho inverso (`handler.seekTo` → tempo da gravação → `seek` do app).
- **Sincronia automática** (`backend/app/tab_align.py`): ao abrir um arquivo pela primeira vez, o
  navegador extrai as notas da partitura (todas as faixas com altura definida, em ordem de execução,
  repetições incluídas) e o servidor as alinha à gravação:
  1. a partitura vira uma sequência de tempos (semínimas; colcheias se houver compassos como 7/8),
     cada um com as notas que soam (12 classes de altura) e o padrão rítmico dentro do tempo;
  2. a gravação vira a mesma coisa batida a batida, a partir das faixas separadas de guitarra, baixo
     e outros (sem voz e bateria);
  3. um DTW de subsequência casa as duas com a regra "1 tempo da partitura = 1 batida", podendo
     pular trechos (introdução, partes a mais ou a menos) com penalidade, e testando a grade da
     gravação em ½×, 1× e 2× (quando o detector pegou metade/dobro do pulso) — escolhe a de menor custo.
  4. **a tablatura começa no começo da música**: o DTW é global (não por subsequência) e há um
     custo crescente para se afastar da diagonal "primeira nota da tab = primeiro ataque da
     gravação", então um riff que se repete (intro = refrão) não puxa a sincronia para uma
     repetição posterior; a grade de batidas é prolongada até 0:00 e até o fim (o detector costuma
     começar tarde em introduções baixas — na Rape Me só achava batidas a partir de 28 s).
  5. **pausas antes da primeira nota**: podem cair antes de 0:00 (a gravação já começa no riff, como
     Highway to Hell) ou a gravação pode abrir com algo que a tab não escreve (a contagem abafada da
     Rape Me). O app testa as duas leituras e fica com a que põe as notas certas sobre os ataques;
  6. **andamento da introdução**: antes da primeira batida detectada a grade é um palpite. Ela é
     esticada em trechos de ~7 s até as notas caírem nos ataques, só se a introdução melhorar.
  O resultado são âncoras (tempo da partitura → tempo da gravação) em cada tempo, guardadas em
  `tabfiles/<id>.sync.json`. No painel só sobram o ajuste fino (±20 ms) e "Refazer".
  Medido (ataque médio da gravação onde caem as notas; 1,0 = acaso): Rock You Like A Hurricane
  2,33 contra 2,14 do método antigo (início em 0,3 s em vez de 4,8 s); Rape Me 1,79 contra 1,56
  (primeira nota em 2,6 s em vez de 29 s); Them Bones 1,54 contra 1,32.
  Passos 5 e 6, nas 23 tabs da biblioteca (primeiros 12 s): média de 2,83 para 3,45; 9 melhoraram e
  nenhuma piorou. Em Highway to Hell o erro nos primeiros acordes caiu de até 1,1 s para 0,07 s.
  Testei e descartei: DTW quadro a quadro (pior, 1,90), passos livres de 2:1 (comprimia a música,
  1,78) e refinamento por ataques compasso a compasso (sem ganho) — ficou desligado.
- **Limite:** a sincronia só é tão boa quanto o arquivo. Tablaturas incompletas ou com ritmo
  transcrito diferente da gravação não alinham bem. Ao baixar, o app escolhe a versão cuja duração
  mais se aproxima da gravação.
- **Faixa separada**: escolher Guitarra solo / base / Baixo liga o arquivo a essa faixa, seleciona
  a faixa correspondente do arquivo pelo nome (lead/solo, rhythm/base, bass) e "Isolar" põe essa
  faixa em solo no mixer.
- A aba **Automática** é a tablatura gerada das guitarras separadas (Basic Pitch), mantida.

Medido (Comfortably Numb, andamento variável, arquivo de teste com uma nota por batida): o cursor
ficou a ~1 ms da batida certa em pontos de 0:01 a 4:44; tocando a 100% andou 1,061 batida/s
(música: 63,6 BPM = 1,060) e a 75% andou 0,794 (esperado 0,795); pausado, fica parado; clicar no
compasso 13 levou o player a 46,261 s, exatamente a batida 48.
