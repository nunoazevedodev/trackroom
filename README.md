# TRACK ROOM

Aplicativo pessoal e local para **separar instrumentos com IA**, **detectar tonalidade e BPM**, **mixar as faixas** e manter tudo numa **biblioteca permanente**. Roda no seu computador: backend Python (FastAPI + PyTorch) e interface web aberta no navegador. Não usa nenhum serviço pago na nuvem.

## Como usar

### Primeira vez
Dê dois cliques em **`setup.bat`**. Ele:
1. instala o `uv` (gerenciador de Python), se ainda não houver, e o Python 3.11;
2. instala PyTorch com CUDA, Demucs, Librosa e as outras dependências (`backend/.venv`, cerca de 5 GB);
3. baixa os modelos de separação (cerca de 300 MB, em `%USERPROFILE%\.cache\torch\hub`);
4. compila a interface (`frontend/dist`).

Requisito: o **Node.js** precisa estar instalado (só para compilar a interface).

### Dia a dia
Dê dois cliques em **`start.bat`**. O servidor sobe em `http://127.0.0.1:8765` e o navegador abre sozinho. Feche a janela do terminal para encerrar.
(Se a instalação ainda não tiver sido feita, o `start.bat` executa o `setup.bat` antes.)

### A interface
- **Biblioteca (esquerda):** importar, pesquisar, buscar, Recentes, Pastas e Biblioteca. A largura é ajustável arrastando a borda (duplo clique volta ao padrão).
- **Canais + timeline (centro):** cada instrumento ocupa uma linha. À esquerda fica o canal (nome, indicador de atividade, M, S, volume e medidor); à direita, a forma de onda, alinhada na mesma linha. A coluna de canais também é ajustável. As linhas se adaptam à altura da janela.
- **Ferramentas (barra superior):** **Análise** (tonalidade, BPM editável, alternativas), **Trechos** (seleção e trechos salvos) e **Separação** (como as faixas foram geradas e reprocessamento). Abrem num painel lateral, uma de cada vez.
- **Barra inferior:** ⏮ ◀◀ ▶ ▶▶, loop, posição e duração; depois **Velocidade**, **Tom**, **BPM** e **Metrônomo** (cada um com seu menu) e o volume geral.
- Ao arrastar sobre as formas de onda, aparece uma barra flutuante com **Repetir** e **Salvar trecho**.
- O visual inteiro (cores, tamanhos, cantos) vem de variáveis no início de `frontend/src/styles.css`; mudar a identidade não exige mexer nos componentes.

### Fluxo
1. **+ Importar música**: arraste arquivos ou clique para escolher. Formatos aceitos: MP3, WAV, FLAC, M4A, AAC, OGG, OPUS, AIFF, WMA e vídeos (MP4, MKV, MOV, WEBM, AVI…), dos quais o áudio é extraído.
2. Escolha o modelo (o app guarda a última escolha).
3. A música entra na fila. A barra lateral mostra o progresso, e o processamento continua mesmo com o navegador fechado.
4. Ao terminar, aparecem **tonalidade**, **BPM** (com confiança e alternativas), o **mixer** e o **metrônomo**.
5. Volume, mute, solo, volume geral, BPM do metrônomo e posição de reprodução são salvos automaticamente.

### Velocidade, tom e BPM
- **Velocidade** (50–150%, botões 50/75/90/100%): muda o andamento **sem mudar o tom**.
- **Tom** (♭ / ♯, −12 a +12 semitons): muda a tonalidade **sem mudar o andamento**. O painel mostra a tonalidade resultante (ex.: "Gm → Am").
- **Original** volta para 100% e 0 semitom. Nesse estado o áudio não passa pelo processador: fica idêntico ao separado.
- **BPM**: clique no valor para corrigir manualmente; "restaurar" volta ao detectado. As alternativas (½×, 2×) são clicáveis. O metrônomo usa esse BPM.
- **Metrônomo** com "alinhar à música": segue as batidas da música mesmo com velocidade alterada, saltos e loops. Sem alinhar, toca no BPM × velocidade.
- Tudo é salvo no projeto.

### Timeline, trechos e loops
- Cada instrumento tem uma faixa com sua forma de onda. Faixas silenciadas (mute/solo) aparecem em cinza.
- **Clique** posiciona a reprodução. **Arraste** seleciona um trecho.
- **Zoom**: botões − / Ajustar / + ou **Ctrl + roda do mouse** (o zoom acompanha o ponteiro). **Shift + roda** rola na horizontal. Com "seguir reprodução" marcado, a timeline acompanha o cursor.
- **⟲ Loop** (ou tecla **L**): repete a seleção. A volta acontece na mesma amostra em todas as faixas.
- **Trechos**: dê um nome e salve a seleção (ex.: "Refrão"). Depois, ▶⟲ toca o trecho em loop. Duplo clique renomeia.
- Zoom, loop ativo e trechos ficam salvos no projeto.

### Pesquisa e multitracks
- **🔍 Pesquisar** (barra lateral): busca por música, artista e álbum no **MusicBrainz** (base aberta, dados CC0). Na primeira vez é preciso informar um **contato** (e-mail ou site): o MusicBrainz exige isso de todo aplicativo. O contato é enviado só ao MusicBrainz e fica salvo apenas em `data/settings.json`.
- A busca também mostra músicas que **já estão na sua biblioteca**.
- Para cada resultado:
  - **Importar áudio e separar com IA**: abre a importação com título, artista e álbum já preenchidos.
  - **Procurar multitrack**: mostra onde encontrar gravações multipista legais (Cambridge-MT, Tracklib, seus próprios arquivos), com os termos de cada uma.
- **Por que o TRACK ROOM não baixa os multitracks sozinho:** nenhuma dessas fontes tem API pública, e a Cambridge-MT recusa acesso automatizado. Por isso o app não afirma que uma música está disponível nem faz downloads automáticos. Você baixa pelo navegador, aceitando os termos do site, e importa.
- **Importar → Multitrack (faixas já separadas)**: escolha a pasta (ou arraste os arquivos; se for um .zip, extraia antes).
  - Cada faixa é classificada pelo nome (Kick, Snare, OH → Bateria; Bass DI → Baixo; Lead Gtr → Guitarra; Lead Vox, BV → Vocal; Rhodes, Organ → Piano; o resto → Outros). Você pode corrigir antes de importar.
  - As faixas são convertidas para 44,1 kHz, **alinhadas pelo início** (completadas com silêncio até a mais longa) e **somadas por instrumento**, sem IA. Testado: cada instrumento sai idêntico à soma das faixas de entrada, com um único ganho comum contra clipping (resíduo de ~130 dB).
  - O projeto mostra as faixas originais que formam cada instrumento.

### Organizando a biblioteca
- **Busca** (topo da barra lateral): procura por título, artista, álbum ou nome do arquivo.
- **Pastas**: **+ Pasta** cria uma pasta. Arraste uma música até a pasta (ou até "Biblioteca" para tirá-la). Excluir uma pasta não apaga as músicas: elas voltam para a biblioteca.
- **Fixar** (○/◉ ao passar o mouse): fixa a música no topo.
- **Editar detalhes** (ao lado do título): título, artista, álbum e pasta.

Atalhos do player: **espaço** = play/pause, **← / →** = voltar/avançar 5 s (com **Shift**, 15 s), **Home** = início (ou início do loop), **L** = liga/desliga o loop. Os mesmos comandos têm botões no transporte (⏮ −5s ▶ +5s). Duplo clique num fader volta para 100%.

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

O atalho **TRACK ROOM** da área de trabalho abre o app numa janela própria (Edge WebView2, via
[pywebview](https://pywebview.flowrl.com/)): sem navegador, sem janela preta, com o ícone do TRACK ROOM.
O servidor roda dentro do app e **para quando você fecha a janela**.

- Atalho: `backend\.venv\Scripts\pythonw.exe -m app.desktop` (pasta de trabalho `backend`).
- Clicar no atalho com o app já aberto só traz a janela para frente (não abre outro).
- As preferências da interface (tamanhos dos painéis, última música) ficam em `data\webview`.
- Erros de inicialização aparecem numa caixa de mensagem; o registro fica em `data\server.log`.
- `start.bat` continua funcionando para usar no navegador.
