<div align="center">

<img src="assets/trackroom-256.png" alt="Logo do TRACK ROOM" width="128" />

# TRACK ROOM

**Separe qualquer música em guitarra base, guitarra solo, vocal, bateria, baixo e outros com IA, direto no seu PC.**
Descubra o tom e o BPM, mude a velocidade e o tom, toque junto com o metrônomo e monte suas playlists de estudo.

<br />

<a href="https://github.com/nunoazevedodev/trackroom/archive/refs/heads/main.zip">
  <img src="assets/download-button.svg" alt="Baixar o TRACK ROOM para Windows" width="360" />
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
| 🎚️ **Separação com IA** | Sempre em máxima qualidade, em 6 faixas: **guitarra base**, **guitarra solo**, vocal, bateria, baixo e outros (Demucs v4 + Mel-Band RoFormer). |
| 🎼 **Tom e BPM** | Detecta a tonalidade e o andamento, com nível de confiança e alternativas. |
| ⏩ **Velocidade e tom** | Mude a velocidade sem mudar o tom (50–150%) e o tom sem mudar a velocidade (±12 semitons). |
| 🥁 **Metrônomo nas batidas** | Segue as batidas reais da gravação, entrando no tempo certo da música. |
| 🔁 **Timeline e loop** | Formas de onda por instrumento, zoom, seleção e repetição de trechos. |
| 🎛️ **Mixer** | Volume, mudo e solo por instrumento, com medidor de nível. |
| 📚 **Biblioteca e playlists** | Organizada por banda, com capas dos discos automáticas e playlists com ordem livre. |
| ▶️ **Importar do YouTube** | Cole o link do vídeo, informe música e banda, e a separação começa sozinha. |
| 🔍 **Pesquisa** | Encontre música, artista e álbum no MusicBrainz e importe com os dados preenchidos. |
| 🖥️ **App de PC** | Janela própria, sem navegador. Tudo roda no seu computador, sem conta e sem nuvem. |

## Instalação

> Leva uns 15 minutos na primeira vez (baixa cerca de 5 GB). Depois, é só abrir o app.

1. **Instale o [Node.js](https://nodejs.org)** (versão LTS). Ele é usado só para montar a interface.
2. **[Baixe o TRACK ROOM](https://github.com/nunoazevedodev/trackroom/archive/refs/heads/main.zip)** e extraia o `.zip` numa pasta, por exemplo `C:\TRACK ROOM`.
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
| Disco | 8 GB livres | SSD |

Tempo para separar uma música de 4 minutos: cerca de 1–2 min com GPU NVIDIA, e alguns minutos só no processador.

## Como usar

1. **Importar:** arraste um arquivo de áudio ou vídeo (MP3, WAV, FLAC, M4A, MP4…) ou cole um **link do YouTube**.
2. Aguarde a separação. O progresso aparece na barra lateral.
3. **Toque:** espaço = play/pause, ← / → = voltar/avançar 5 s, **L** = loop. Arraste sobre as ondas para selecionar um trecho.
4. Na barra de baixo: **velocidade**, **tom**, **BPM** e **metrônomo**.
5. **Organize:** o **+** ao lado de uma música a coloca numa playlist. Arrastar também funciona.

As músicas, as faixas separadas e as playlists ficam na pasta `data` do projeto. Para levar a biblioteca para outro PC, copie essa pasta.

## Guitarra base × solo

A guitarra é separada da música pelo Demucs (htdemucs_6s) e depois dividida por um modelo comunitário
**Mel-Band RoFormer "lead/rhythm guitar"** (checkpoint de *listra92*, o mesmo usado pelo projeto aberto
[Sound Razor](https://github.com/pedromtcosta/sound-razor)): o modelo extrai a guitarra solo, e a base é o
restante (`base = guitarra − solo`), então as duas somadas são exatamente a guitarra original.

- Os pesos (~321 MB) são baixados no primeiro uso para `%USERPROFILE%\.cache\trackroom`, conferidos por SHA-256
  e carregados só como tensores (`weights_only`). A autoria e a licença desses pesos **não são verificadas**.
- É um modelo de IA, não mágica: em trechos com as duas guitarras tocando forte juntas pode haver vazamento
  de uma na outra. Se o download falhar, a música é separada normalmente com uma faixa única de guitarra.

## Privacidade e direitos

- Tudo roda no seu computador. A internet só é usada para baixar as capas dos discos (iTunes / Cover Art Archive), para a pesquisa no MusicBrainz e para importar do YouTube.
- Use o TRACK ROOM com músicas que você tem o direito de usar. Os Termos do YouTube restringem downloads.

## Créditos

[Demucs](https://github.com/facebookresearch/demucs) (separação) · [librosa](https://librosa.org) (análise) · [Signalsmith Stretch](https://signalsmith-audio.co.uk/code/stretch/) (velocidade e tom) · [yt-dlp](https://github.com/yt-dlp/yt-dlp) · [MusicBrainz](https://musicbrainz.org) · [pywebview](https://pywebview.flowrl.com) · fonte [Space Grotesk](https://github.com/floriankarsten/space-grotesk)

<div align="center">
<br />
<sub>Licença <a href="LICENSE">MIT</a> · feito por <a href="https://github.com/nunoazevedodev">nunoazevedodev</a></sub>
</div>
