<div align="center">

<img src="assets/trackroom-256.png" alt="Logo do Track Room" width="128" />

# trackroom®

**Separe qualquer música em guitarra base, guitarra solo, vocal, bateria, baixo e outros com IA, direto no seu PC.**
Descubra o tom e o BPM, mude a velocidade e o tom, toque junto com o metrônomo e monte suas playlists de estudo.

<br />

<a href="https://github.com/nunoazevedodev/trackroom/archive/refs/heads/main.zip">
  <img src="assets/download-button.svg" alt="Baixar o Track Room para Windows" width="360" />
</a>

<br /><br />

[Instalação](#instalação) · [Recursos](#recursos) · [Requisitos](#requisitos) · [Como usar](#como-usar) · [Detalhes técnicos](docs/TECNICO.md)

![Windows 10/11](https://img.shields.io/badge/Windows-10%20%7C%2011-141414?style=flat-square)
![GPU NVIDIA opcional](https://img.shields.io/badge/GPU%20NVIDIA-opcional-141414?style=flat-square)
![Roda offline](https://img.shields.io/badge/roda-100%25%20local-141414?style=flat-square)
![Licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-141414?style=flat-square)

</div>

---

## Recursos

| | |
|---|---|
| 🎚️ **Separação com IA** | Sempre em máxima qualidade, em 6 faixas: **guitarra base**, **guitarra solo**, vocal, bateria, baixo e outros (BS-RoFormer SW + Demucs v4 + Mel-Band RoFormer). |
| 🎼 **Tom e BPM** | Detecta a tonalidade e o andamento, com nível de confiança e alternativas. |
| ⏩ **Velocidade e tom** | Mude a velocidade sem mudar o tom (50–150%) e o tom sem mudar a velocidade (±12 semitons). |
| 🥁 **Metrônomo nas batidas** | Segue as batidas reais da gravação, entrando no tempo certo da música. |
| 🎸 **Tablaturas** | Importe Guitar Pro ou MusicXML e veja a tablatura ao lado das faixas, com cursor e notas acompanhando a gravação (alphaTab). |
| 🔁 **Timeline e loop** | Formas de onda por instrumento, zoom, seleção e repetição de trechos. |
| 🎛️ **Mixer** | Volume, mudo e solo por instrumento, com medidor de nível. |
| 📚 **Biblioteca e playlists** | Organizada por banda, com capas dos discos automáticas e playlists com ordem livre. |
| ▶️ **Importar do YouTube** | Cole o link do vídeo, informe música e banda, e a separação começa sozinha. |
| 🖥️ **App de PC** | Janela própria, sem navegador. Tudo roda no seu computador, sem conta e sem nuvem. |

## Instalação

> Leva uns 15 minutos na primeira vez (baixa cerca de 5 GB). Depois, é só abrir o app.

1. **Instale o [Node.js](https://nodejs.org)** (versão LTS). Ele é usado só para montar a interface.
2. **[Baixe o Track Room](https://github.com/nunoazevedodev/trackroom/archive/refs/heads/main.zip)** e extraia o `.zip` numa pasta, por exemplo `C:\Track Room`.
   Com Git: `git clone https://github.com/nunoazevedodev/trackroom.git`
3. Dê dois cliques em **`setup.bat`**. Ele instala o Python, o PyTorch, os modelos de IA e a interface, tudo dentro da pasta do projeto.
4. Pronto. Para abrir:
   - **Como app:** crie um atalho para `backend\.venv\Scripts\pythonw.exe` com o argumento `-m app.desktop` e a pasta de trabalho `backend` (ícone: `assets\trackroom.ico`);
   - **No navegador:** dê dois cliques em **`start.bat`**.

## Requisitos

| | Mínimo | Recomendado |
|---|---|---|
| Sistema | Windows 10 ou 11 (64 bits) | Windows 11 |
| Memória | 8 GB de RAM | 16 GB |
| Placa de vídeo | Não precisa (usa o processador, mais lento) | NVIDIA com 4 GB ou mais (ex.: GTX 1650) |
| Disco | 10 GB livres | SSD |

Tempo para separar uma música de 4 minutos: cerca de 8–10 min com uma GPU NVIDIA de 4 GB (GTX 1650); só no processador, bem mais (pode passar de 1 hora).

## Como usar

1. **Importar:** arraste um arquivo de áudio ou vídeo (MP3, WAV, FLAC, M4A, MP4…) ou cole um **link do YouTube**.
2. Aguarde a separação. O progresso aparece na barra lateral.
3. **Toque:** espaço = play/pause, ← / → = voltar/avançar 5 s, **L** = loop. Arraste sobre as ondas para selecionar um trecho.
4. Na barra de baixo: **velocidade**, **tom**, **BPM** e **metrônomo**.
5. **Organize:** o **+** ao lado de uma música a coloca numa playlist. Arrastar também funciona.

As músicas, as faixas separadas e as playlists ficam na pasta `data` do projeto. Para levar a biblioteca para outro PC, copie essa pasta.

## Motor de separação

Cada música importada passa por três modelos, todos rodando no seu PC:

| Faixa | Modelo |
|---|---|
| Vocal, bateria, baixo | **Demucs v4 `htdemucs_ft`** (4 redes especialistas) |
| Guitarra, piano, outros | **BS-RoFormer SW** (6 fontes; 1º no ranking de guitarra do MVSep, SDR ≈ 9,05). O piano é somado em "Outros" |
| Guitarra base × solo | **Mel-Band RoFormer "lead/rhythm guitar"** (checkpoint de *listra92*, usado pelo projeto [Sound Razor](https://github.com/pedromtcosta/sound-razor)) + **refinamento conjunto por máscaras** |

**Por que a guitarra base não é só "guitarra − solo":** o modelo estima só a guitarra solo. Na subtração pura,
todo trecho de solo que o modelo deixa passar cai na base. No refinamento, base e solo são recalculadas juntas a
partir do espectro da guitarra: cada ponto tempo-frequência vai para a guitarra que claramente predomina ali,
usando a fase e o estéreo originais (sem filtros nem gates). Base + solo continuam somando exatamente a guitarra.

**Comparação com o motor anterior** (Demucs `htdemucs_6s` + subtração), medida com `backend/tools/eval_separation.py`
em misturas com resposta conhecida:

- guitarra elétrica extraída da mistura: **9,28 dB** de SDR contra 7,25 dB (cerca de 37% menos erro);
- solo que sobra na faixa de guitarra base: cerca de 13% menos;
- numa música real (Highway to Hell), a correlação entre as faixas de base e solo caiu de 0,35–0,45 para 0,06–0,25,
  e nas partes sem solo a faixa de solo ficou praticamente muda.

Limites: o vazamento entre base e solo diminui mas não some (o modelo de base/solo é o elo mais fraco), e a
separação leva uns 8–10 minutos para uma música de 4 minutos numa GTX 1650. Os pesos do BS-RoFormer SW
(~700 MB) e do modelo de base/solo (~321 MB) são baixados no primeiro uso para `%USERPROFILE%\.cache\trackroom`,
conferidos por SHA-256 e carregados só como tensores (`weights_only`). **A autoria e a licença desses pesos não são
declaradas/verificadas.** Se o modelo de base/solo falhar, a música sai com uma faixa única de guitarra.

## Privacidade e direitos

- Tudo roda no seu computador. A internet só é usada para baixar as capas dos discos (iTunes / Cover Art Archive), para a pesquisa no MusicBrainz e para importar do YouTube.
- Use o Track Room com músicas que você tem o direito de usar. Os Termos do YouTube restringem downloads.

## Créditos

[Demucs](https://github.com/facebookresearch/demucs) (separação) · [librosa](https://librosa.org) (análise) · [Signalsmith Stretch](https://signalsmith-audio.co.uk/code/stretch/) (velocidade e tom) · [alphaTab](https://www.alphatab.net/) (tablaturas) · [Basic Pitch](https://github.com/spotify/basic-pitch) · [yt-dlp](https://github.com/yt-dlp/yt-dlp) · [MusicBrainz](https://musicbrainz.org) · [pywebview](https://pywebview.flowrl.com) · fonte [Jost](https://github.com/indestructible-type/Jost)

<div align="center">
<br />
<sub>Licença <a href="LICENSE">MIT</a> · feito por <a href="https://github.com/nunoazevedodev">nunoazevedodev</a></sub>
</div>
