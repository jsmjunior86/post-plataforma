# PMSP Content Studio — instruções para o Claude Code

Este projeto gera **1 conteúdo por dia** para as redes de um preparatório do concurso
da **PM-SP (Soldado / VUNESP)**, promovendo a plataforma **Avança** (correção de redação com IA).

A divisão de trabalho é proposital:
- **O código** (`render.py`, `schedule.py`) cuida da agenda e da renderização em PNG no tamanho do Instagram.
- **Você (Claude)** cuida do conteúdo: escolher o tema, escrever o texto, montar a questão. É aqui que está o valor.

Nunca invente capacidade nova no código sem necessidade — o fluxo abaixo já resolve o dia.

---

## Rotina diária (o loop)

Quando o usuário pedir "faz o conteúdo de hoje" (ou de uma data), siga nesta ordem:

1. **Descubra a missão do dia**
   `python schedule.py --json` → devolve `{date, format, kind, brief, suggested_spec}`.
   Dias alternam entre **reels** (redação) e **post simples** (questão de matéria).

2. **Evite repetição**
   Olhe `content_bank.yaml` (o que já foi `usados`) e a pasta `output/` (o que já saiu).
   Escolha um item ainda não usado. Ao usar, mova-o para `usados:` com a data no `content_bank.yaml`.

3. **Escreva o spec JSON** seguindo o schema abaixo e as regras editoriais.
   Salve em `content/<data>.<format>.<kind-curto>.json`.

4. **Renderize**
   `python render.py content/<arquivo>.json`
   Saída: PNGs 1080×1920 (reels) ou 1080×1350 (post) em `output/<data>_<kind>/`.
   Para **reels**, também gera `reels.mp4` (mesma resolução, crossfade entre slides,
   áudio mudo) — é o arquivo pra publicar como Reels de verdade, não como carrossel.
   Cada tipo de slide tem um tempo de tela padrão (`cover`/`point`/`cta` em `render.py`);
   dá pra sobrescrever num slide específico com `"hold": <segundos>` no spec.

5. **Mostre o resultado** ao usuário (as imagens) e uma **legenda pronta pra colar** + 4-6 hashtags.
   Pergunte se quer ajustar antes de publicar. Salve também a legenda final em
   `output/<slug>/caption.txt` — o painel local (`app.py`) lê esse arquivo pra pré-preencher
   o campo de legenda do botão "Publicar no Instagram".

---

## Regras editoriais (não negociáveis)

**Tom.** PT-BR direto, motivacional de concurseiro, sem clichê. Frases curtas. Trata o leitor por "você".
Nada de emoji nas artes. Sentence case nos títulos.

**Redação / VUNESP.** Dissertativo-argumentativo, até 30 linhas, escala 0–40 (habilita com 20).
Temas de **atualidade e comportamento social**; a banca evita política-partidária direta.
Estrutura ideal: introdução (tese) + 2 argumentos + conclusão.

**Apostas são apostas.** Todo tema de redação é uma previsão — rotule sempre como
"tema provável", nunca como certeza. Notas nos selos da Avança (ex.: "36/40") são **ilustrativas**.

**⚠️ Direitos autorais — leia com atenção.**
NÃO copie questões reais de provas da VUNESP nem enunciados de terceiros. As questões dos posts
devem ser **originais, criadas por você no estilo da banca**. Se se inspirar numa questão real,
reescreva enunciado e alternativas por completo. O mesmo vale para textos motivadores de redação:
resuma/parafraseie, não cole trechos longos.

**⚠️ Atualidades = verificar.** Para posts de "atualidades" ou temas ligados a fatos recentes,
confirme os fatos (datas, nomes, números) antes de afirmar. Se não tiver certeza, escolha outro recorte.

**Segurança pública com cuidado.** Ao tratar violência, feminicídio, racismo etc., foque em
causas sociais e cidadania — nunca em detalhes gráficos ou instruções.

**Marca.** Duas identidades convivem: **PMSP** (vermelho institucional + preto) e **Avança**
(preto + dourado, com o ícone de cume). Regra de leitura: **vermelho = corporação, dourado = Avança**.
A logo e o ícone da Avança já estão embutidos (`assets/logo-avanca.png`, `assets/mark-avanca.png`) e
aparecem sozinhos no selo dos slides `point`, no slide `cta` e no card de resposta dos posts.
O site `www.plataformaavanca.com.br` vem do campo `brand.site` (com esse padrão) e é renderizado
automaticamente no CTA e na resposta. Não mude as cores nem troque os logos sem pedir.

---

## Schema do spec

Todo campo de texto aceita HTML inline simples (`<br>`, `<b>`, `<span class='red'>`, `<span class='ai'>`).
Use `<b>` para destacar palavra-chave (vira dourado) e `<span class='ai'>` para "Avança".

### Reels (`format: "reels"`) — 3 a 5 slides
```json
{
  "date": "AAAA-MM-DD",
  "format": "reels",
  "kind": "temas_provaveis | dicas_redacao | organizar_ideias | organizar_texto",
  "brand": { "concurso": "PM · SÃO PAULO", "cargo": "Soldado · VUNESP", "site": "www.plataformaavanca.com.br" },
  "slides": [
    { "type": "cover", "eyebrow": "...", "title": "linha1<br><span class='red'>linha2</span>",
      "lede": "1 frase de gancho", "badge": {"big": "20<br>SET"}, "badge_note": "<b>...</b><br>Arrasta →" },

    { "type": "point", "kicker": "Dica 01", "kicker_style": "solid | line",
      "label": "#01 · rótulo curto", "title": "Título<br>do slide",
      "why": "1-2 frases. Use <b>destaque</b>.",
      "items": [ {"i":"A","t":"..."}, {"i":"B","t":"..."} ],
      "chip": { "sub": "linha da Avança", "score": "34", "score_label": "exemplo" } },

    { "type": "cta", "eyebrow": "gancho final", "title": "Treine na <span class='ai'>Avança</span>...",
      "footnote": "linha de reforço" }
  ]
}
```
Regras de composição: **1 slide cover + 2 a 3 slides point + 1 slide cta**.
`chip` é opcional (use em 1-2 slides, não em todos). `items`: 2 a 3 por slide, texto curto (uma linha).

### Post simples (`format: "post"`) — 1 ou 2 quadros
```json
{
  "date": "AAAA-MM-DD",
  "format": "post",
  "kind": "questao_portugues | questao_matematica | ...",
  "theme": "dark | light",
  "brand": { "concurso": "PM · SP", "cargo": "Soldado · VUNESP", "site": "www.plataformaavanca.com.br" },
  "post": {
    "eyebrow": "Questão do dia",
    "materia": "Língua Portuguesa",
    "enunciado": "Enunciado ORIGINAL no estilo VUNESP.",
    "alternativas": [ {"k":"A","t":"..."}, {"k":"B","t":"..."}, {"k":"C","t":"..."},
                      {"k":"D","t":"..."}, {"k":"E","t":"..."} ],
    "gabarito": "B",
    "correct_text": "repete a alternativa certa (opcional)",
    "comentario": "por que é a B — curto e didático",
    "reveal": true
  }
}
```
`reveal: true` gera um 2º quadro com a resposta. Para post de **tema/mini-explicação** (não questão),
use o mesmo formato com poucas alternativas ou só enunciado + comentário.

`theme` é opcional — se omitido, o post sai no padrão escuro de sempre. Use `"theme": "light"`
pra gerar em **fundo branco** mantendo o mesmo padrão de arte (grade, arcos, selos) com as cores
de texto ajustadas pra contraste. Escolha por post, sem pedir confirmação — as duas opções convivem.
(Reels não tem essa variante; continuam sempre no fundo escuro.)

---

## Comandos

```bash
python schedule.py                 # missão de hoje (legível)
python schedule.py --json          # idem, em JSON (parseável)
python schedule.py --days 7        # planejar a semana
python render.py content/x.json    # gera os PNGs (+ reels.mp4 se for reels)
python render.py content/x.json --no-images   # só o preview.html
python render.py content/x.json --no-video    # reels: só os PNGs, sem o MP4
python app.py                      # painel local: gerar/ver sem terminal (http://127.0.0.1:5000)
python auto_generate.py            # gera o conteúdo de hoje sozinho, via API (sem abrir o Claude Code)
python auto_generate.py --date 2026-07-23
python auto_generate.py --no-render   # só o JSON, sem chamar o render.py
```

Setup (uma vez): `pip install -r requirements.txt && python -m playwright install chromium`.
Pra publicar direto no Instagram pelo painel, copie `.env.example` pra `.env` e preencha
`IG_USER_ID`, `IG_ACCESS_TOKEN` e `BLOB_READ_WRITE_TOKEN` — nunca comite o `.env`.
Pra usar o `auto_generate.py`, preencha também `ANTHROPIC_API_KEY` no `.env`.

**`auto_generate.py`** faz a mesma parte editorial que você faz comigo numa conversa —
mas chamando a API da Claude direto, sem terminal do Claude Code aberto. Ele só GERA e
RENDERIZA, nunca publica sozinho (revise imagem e legenda antes). Dias de
"questao_atualidades" ficam de fora — a checagem de fatos recentes exige atenção humana,
então esse dia continua sendo gerado numa conversa normal comigo.

## Onde mexer
- Texto/cor da marca → `brand.css`
- Layout dos slides → `templates/reels.html`, `templates/post.html`
- Regra da agenda (quais dias, qual rotação) → `schedule.py`
- Banco de temas/dicas/matérias e controle de repetição → `content_bank.yaml`
- Painel local (galeria + botão de gerar) → `app.py`, `webui/templates/dashboard.html`, `webui/static/style.css`
- Publicação no Instagram (upload pro Vercel Blob + Graph API) → `instagram.py`
- Geração automática via API (sem Claude Code) → `auto_generate.py`
