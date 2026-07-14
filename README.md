# PMSP Content Studio

Gera **1 postagem por dia** para redes de preparatório PM-SP (Soldado / VUNESP), promovendo a
plataforma **Avança** (correção de redação com IA). Feito para rodar dentro do **Claude Code**.

- **Dia de Reels** (vertical 1080×1920): temas prováveis de redação, dicas, como organizar ideias/texto.
- **Dia de Post** (1080×1350): questão no estilo VUNESP com card de resposta.

O código monta e exporta as imagens; o Claude escreve o conteúdo. As instruções do agente estão no `CLAUDE.md`.

## Setup

```bash
pip install -r requirements.txt
python -m playwright install chromium
```

## Uso

```bash
python schedule.py                                   # o que postar hoje
python render.py content/examples/2026-07-13.reels.temas.json   # testa o pipeline
python app.py                                         # painel local (ver abaixo)
```

As imagens saem em `output/<data>_<kind>/`. Abra `preview.html` para ver tudo junto.

## Painel local

`python app.py` sobe um painel em `http://127.0.0.1:5000` (abre sozinho no navegador) com:

- a missão do dia (o que `schedule.py` diria);
- a lista de specs em `content/` com botão **Gerar imagens** (roda `render.py` sem terminal);
- uma galeria de tudo que já foi renderizado em `output/`, com atalho **Abrir pasta**.

É a forma recomendada de gerar e conferir o conteúdo no dia a dia, em vez de navegar pasta por pasta.

## No Claude Code

Peça: **"faz o conteúdo de hoje"**. O agente vai: consultar a agenda → escolher um item ainda não
usado → escrever o spec JSON → renderizar → te mostrar as imagens + legenda pronta.

## Estrutura

```
CLAUDE.md          # instruções do agente (o cérebro)
app.py             # painel local (Flask) — gerar/ver conteúdo sem terminal
webui/             # templates e CSS do painel
brand.css          # design system (cores, tipografia, componentes)
render.py          # spec JSON -> PNGs (Jinja2 + Playwright)
schedule.py        # decide reels x post e faz a rotação
content_bank.yaml  # banco de temas/dicas/matérias + controle de repetição
templates/         # reels.html, post.html
assets/            # logo da PMSP
content/           # specs do dia (examples/ tem 2 prontos)
output/            # imagens geradas (gitignored)
```

## Avisos

- **Temas de redação são apostas** — sempre rotuladas como "tema provável".
- **Questões são originais** no estilo da banca — não copie provas reais (direitos autorais).
- **Atualidades**: confira os fatos antes de publicar.
- A marca **Avança** (preto + dourado) e o site `www.plataformaavanca.com.br` já estão integrados
  nas artes (logo em `assets/`, site no campo `brand.site`).
