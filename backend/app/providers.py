"""Sources of legally distributed multitracks.

Only sources whose distribution is authorised by the rights holders are
listed. None of them offers a public API, and Cambridge-MT refuses automated
access, so TRACK ROOM does not scrape or download from them. It links to the
source, the user downloads in the browser (accepting that site's terms), then
imports the folder with "Importar multitrack". Availability of a given song is
never assumed: the UI says to check on the site.
"""
from __future__ import annotations

PROVIDERS = [
    {
        "id": "cambridge-mt",
        "name": "Cambridge-MT — Mixing Secrets Multitrack Library",
        "url": "https://www.cambridge-mt.com/ms/mtk/",
        "about": "Centenas de multitracks completos (WAV) disponibilizados gratuitamente pelos artistas para estudo de mixagem.",
        "terms": "Uso conforme os termos do site, em geral educacional e não comercial. Confira antes de baixar.",
        "how": "Baixe o .zip do multitrack pelo navegador, extraia e use “Importar multitrack” escolhendo a pasta.",
    },
    {
        "id": "tracklib",
        "name": "Tracklib",
        "url": "https://www.tracklib.com/",
        "about": "Catálogo de gravações originais com stems para sampling, por assinatura e com licenciamento.",
        "terms": "Não encontramos API pública. O acesso é pelo site, conforme o plano e a licença da Tracklib.",
        "how": "Se você tiver acesso, baixe os stems pelo site e use “Importar multitrack”.",
    },
    {
        "id": "own",
        "name": "Seus próprios arquivos",
        "url": None,
        "about": "Stems ou multitracks que você gravou, comprou ou recebeu com autorização (ex.: stems oficiais de remix).",
        "terms": "Você é responsável por ter os direitos de uso.",
        "how": "Use “Importar multitrack” e selecione os arquivos ou a pasta.",
    },
]
