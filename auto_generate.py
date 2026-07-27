#!/usr/bin/env python3
"""
auto_generate.py — gera o conteúdo do dia sozinho, chamando a API da Claude direto
(sem precisar abrir o Claude Code / Cursor). Faz o mesmo trabalho editorial descrito
no CLAUDE.md — escolher o recorte, escrever o texto, montar a questão — mas via API.

Uso:
    python auto_generate.py                  # gera o conteúdo de hoje
    python auto_generate.py --date 2026-07-23
    python auto_generate.py --no-render       # só escreve o JSON, não chama o render.py

Importante:
  - Só GERA e RENDERIZA. Não publica no Instagram — isso continua manual (painel
    app.py ou o app do Instagram), pra dar chance de revisar imagem e legenda antes
    de ir ao ar.
  - Dias de "questao_atualidades" ficam de fora: a checagem de fatos recentes
    (datas, números, nomes) exige atenção humana ou busca na web em tempo real,
    que este script não faz — ver a regra em CLAUDE.md. Rode esse dia pelo Claude
    Code normalmente.
  - Precisa de ANTHROPIC_API_KEY no .env (veja .env.example).

Setup: pip install -r requirements.txt (inclui anthropic + ruamel.yaml)
"""
import argparse
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

import schedule

load_dotenv()

ROOT = Path(__file__).resolve().parent
CONTENT = ROOT / "content"
BANK_PATH = ROOT / "content_bank.yaml"
RENDER = ROOT / "render.py"

MODEL = "claude-opus-4-8"

BANK_NEEDS = {
    "temas_provaveis": ("redacao_temas", "tema", 3),
    "dicas_redacao": ("redacao_dicas", "dica", 4),
}

MATERIA_BY_KIND = {
    "questao_portugues": "Língua Portuguesa",
    "questao_matematica": "Matemática",
    "questao_informatica": "Noções de Informática",
    "questao_adm_publica": "Noções de Administração Pública",
}

EDITORIAL_RULES = """\
Você escreve conteúdo para as redes de um preparatório do concurso da PM-SP \
(Soldado / VUNESP), promovendo a plataforma Avança (correção de redação com IA). \
Siga estas regras à risca:

TOM: PT-BR direto, motivacional de concurseiro, sem clichê. Frases curtas. Trata o \
leitor por "você". Nada de emoji. Sentence case nos títulos (não use Title Case).

REDAÇÃO / VUNESP: dissertativo-argumentativo, até 30 linhas, escala 0-40 (habilita \
com 20). Temas de atualidade e comportamento social; a banca evita política-\
partidária direta. Estrutura ideal: introdução (tese) + 2 argumentos + conclusão. \
Todo tema de redação é uma PREVISÃO — rotule sempre como "tema provável", nunca \
como certeza.

DIREITOS AUTORAIS (não negociável): NÃO copie questões reais de provas da VUNESP \
nem enunciados de terceiros. Toda questão deve ser ORIGINAL, escrita por você no \
estilo da banca. Se inspirar numa questão real, reescreva enunciado e alternativas \
por completo.

SEGURANÇA PÚBLICA: ao tratar violência, feminicídio, racismo etc., foque em causas \
sociais e cidadania — nunca detalhes gráficos ou instruções.

MARCA: vermelho = corporação PM, dourado = Avança. Use <b> pra destacar palavra-\
chave (vira dourado) e <span class='ai'>Avança</span> quando mencionar a marca. \
Não precisa incluir logo, site ou nome da marca no texto — isso é renderizado \
automaticamente pelo template.

RESTRIÇÃO DE LAYOUT (importante, já causou bug real): o card de post tem altura \
FIXA e corta conteúdo que não caiba — não tem rolagem nem redimensionamento \
automático. Quando o post tiver 5 alternativas, o enunciado PRECISA ser curto: \
no máximo ~3 linhas / ~160 caracteres, ou a última alternativa (E) fica cortada \
fora da imagem. Prefira um enunciado direto ao invés de um cenário longo.
"""


def anthropic_client():
    import anthropic

    return anthropic.Anthropic()


def load_bank():
    from ruamel.yaml import YAML

    yaml = YAML()
    yaml.preserve_quotes = True
    # casa com a indentação já usada no arquivo (sequência recuada sob a chave)
    # e evita que linhas longas sejam quebradas ao salvar de volta.
    yaml.indent(mapping=2, sequence=4, offset=2)
    yaml.width = 100000
    with BANK_PATH.open("r", encoding="utf-8") as f:
        return yaml, yaml.load(f)


def save_bank(yaml, bank):
    with BANK_PATH.open("w", encoding="utf-8") as f:
        yaml.dump(bank, f)


def pick_bank_pool(bank, category_key, item_key, count):
    """Retorna (pool_disponivel_sem_repetidos, faltam) sem consumir nada ainda."""
    section = bank[category_key]
    used_texts = {u[item_key] for u in section["usados"]}
    pool = [x for x in section["disponiveis"] if x not in used_texts]
    missing = max(0, count - len(pool))
    return pool, missing


def apply_bank_consumption(bank, category_key, item_key, new_candidates, count, date_str):
    """Aplica os novos candidatos propostos pelo modelo (se houver), escolhe `count`
    itens ainda não usados e move pra `usados` com a data de hoje. Retorna os
    escolhidos (na ordem em que devem aparecer no conteúdo)."""
    section = bank[category_key]
    used_texts = {u[item_key] for u in section["usados"]}
    disp = list(section["disponiveis"])
    for cand in new_candidates:
        if cand and cand not in disp and cand not in used_texts:
            disp.append(cand)

    pool = [x for x in disp if x not in used_texts]
    chosen = pool[:count]

    section["disponiveis"] = [x for x in disp if x not in chosen]
    # data como objeto date (não string) pra serializar sem aspas, igual às entradas
    # existentes — uma instância nova por item, senão o ruamel usa &anchor/*alias
    # pra reaproveitar o mesmo objeto e o YAML sai com uma sintaxe estranha.
    section["usados"].extend({item_key: t, "data": date.fromisoformat(date_str)} for t in chosen)
    return chosen


def recent_enunciados(kind, limit=6):
    out = []
    for path in sorted(CONTENT.glob("*.json"), reverse=True):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if data.get("format") == "post" and data.get("kind") == kind:
            enun = data.get("post", {}).get("enunciado", "")
            if enun:
                out.append(enun[:140])
        if len(out) >= limit:
            break
    return out


POST_TOOL = {
    "name": "emit_post",
    "description": "Emite o conteúdo final do post do dia.",
    "input_schema": {
        "type": "object",
        "properties": {
            "theme": {"type": "string", "enum": ["dark", "light"]},
            "post": {
                "type": "object",
                "properties": {
                    "eyebrow": {"type": "string"},
                    "materia": {"type": "string"},
                    "enunciado": {"type": "string"},
                    "alternativas": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {"k": {"type": "string"}, "t": {"type": "string"}},
                            "required": ["k", "t"],
                        },
                    },
                    "gabarito": {"type": "string"},
                    "correct_text": {"type": "string"},
                    "comentario": {"type": "string"},
                    "reveal": {"type": "boolean"},
                },
                "required": ["eyebrow", "materia", "enunciado", "alternativas", "gabarito", "comentario", "reveal"],
            },
            "caption": {"type": "string", "description": "Legenda pronta pra colar, sem hashtags."},
            "hashtags": {"type": "array", "items": {"type": "string"}, "description": "4 a 6 hashtags, sem #."},
        },
        "required": ["post", "caption", "hashtags"],
    },
}

REELS_TOOL = {
    "name": "emit_reels",
    "description": "Emite os slides finais do reels do dia.",
    "input_schema": {
        "type": "object",
        "properties": {
            "slides": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "type": {"type": "string", "enum": ["cover", "point", "cta"]},
                        "eyebrow": {"type": "string"},
                        "title": {
                            "type": "string",
                            "description": (
                                "Título grande do slide (h2). Obrigatório em todo slide 'point' e "
                                "'cta' — sem ele o slide fica com um espaço vazio no lugar do título. "
                                "Aceita <br> pra quebrar linha."
                            ),
                        },
                        "lede": {"type": "string"},
                        "badge": {"type": "object", "properties": {"big": {"type": "string"}}},
                        "badge_note": {"type": "string"},
                        "kicker": {"type": "string"},
                        "kicker_style": {"type": "string", "enum": ["solid", "line"]},
                        "label": {"type": "string"},
                        "why": {
                            "type": "string",
                            "description": (
                                "1-2 frases logo abaixo do título de um slide 'point', explicando o "
                                "porquê/contexto. Obrigatório em todo slide 'point' — não deixe de fora."
                            ),
                        },
                        "items": {
                            "type": "array",
                            "description": "2-3 itens curtos por slide 'point', cada um com 'i' e 't'.",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "i": {
                                        "type": "string",
                                        "description": (
                                            "Rótulo CURTO do item — uma letra (A, B), número (1, 2) ou "
                                            "no máximo 2 palavras (ex.: 'Como', 'Evite'). NUNCA a frase "
                                            "inteira — isso vai num selo pequeno ao lado do texto."
                                        ),
                                    },
                                    "t": {
                                        "type": "string",
                                        "description": "O texto/explicação do item (1 frase curta) — isso é o conteúdo principal, não o 'i'.",
                                    },
                                },
                                "required": ["i", "t"],
                            },
                        },
                        "chip": {
                            "type": "object",
                            "properties": {
                                "sub": {"type": "string"},
                                "score": {"type": "string"},
                                "score_label": {"type": "string"},
                            },
                        },
                        "footnote": {"type": "string"},
                        "hold": {"type": "number"},
                    },
                    "required": ["type"],
                },
            },
            "caption": {"type": "string", "description": "Legenda pronta pra colar, sem hashtags."},
            "hashtags": {"type": "array", "items": {"type": "string"}, "description": "4 a 6 hashtags, sem #."},
            "new_bank_items": {
                "type": "array",
                "items": {"type": "string"},
                "description": (
                    "Novos temas/dicas pra repor o banco em content_bank.yaml — só preencha "
                    "quando o prompt disser explicitamente que faltam itens. Caso contrário, "
                    "deixe uma lista vazia."
                ),
            },
        },
        "required": ["slides", "caption", "hashtags"],
    },
}


def build_post_user_prompt(mission, date_str):
    kind = mission["kind"]
    materia = MATERIA_BY_KIND[kind]
    recentes = recent_enunciados(kind)
    recentes_txt = (
        "\n".join(f"- {r}" for r in recentes) if recentes else "(nenhuma questão anterior registrada)"
    )
    return f"""\
Data: {date_str}
Matéria de hoje: {materia}
Formato: post simples (1 ou 2 quadros), kind "{kind}".

Escreva UMA questão original no estilo VUNESP para a matéria acima (Soldado PM-SP), \
com 5 alternativas (A-E), gabarito e comentário curto e didático explicando por que \
a resposta certa é a certa (e opcionalmente por que as mais tentadoras erram). \
reveal deve ser true.

Enunciados de dias anteriores desta matéria (NÃO repita o mesmo recorte/pegadinha):
{recentes_txt}

Escolha um recorte diferente desses. Escreva também a legenda pronta pra colar \
(1-3 frases, sem hashtags) e 4-6 hashtags (sem #, inclua sempre PMSP, ConcursoPMSP \
e VUNESP entre elas). Chame a ferramenta emit_post com o resultado final."""


def used_items_txt(bank, category_key, item_key):
    used = [u[item_key] for u in bank[category_key]["usados"]]
    return "\n".join(f"- {u}" for u in used) or "(nenhum ainda)"


REELS_SLIDE_RULES = """

REGRAS DE CADA SLIDE (importante, já causou slide quebrado):
- Todo slide "point" PRECISA ter "title" (título grande) e "why" (1-2 frases de \
contexto/porquê) — sem os dois o slide fica com espaço vazio no lugar do título.
- Em "items", o campo "i" é um rótulo CURTO (uma letra, número, ou no máximo 2 \
palavras — ex.: "A", "1", "Como", "Evite"), nunca a frase inteira. O campo "t" é o \
texto/explicação (1 frase curta). Não inverta os dois."""


def build_reels_user_prompt(mission, date_str, bank):
    kind = mission["kind"]
    if kind == "temas_provaveis":
        pool, missing = pick_bank_pool(bank, "redacao_temas", "tema", 3)
        pool_txt = "\n".join(f"- {t}" for t in pool) or "(nenhum tema disponível ainda não usado)"
        extra = (
            f"\n\nATENÇÃO: só há {len(pool)} tema(s) ainda não usados no banco, e precisamos de 3. "
            f"Proponha pelo menos {missing} tema(s) NOVO(S) de redação (atualidade e comportamento "
            "social, sem política-partidária direta, cada um com um recorte específico) no campo "
            "new_bank_items, e use-os junto com os disponíveis para montar os 3 slides de tema. "
            "Os temas novos NÃO podem repetir nem reformular (com outras palavras) nenhum destes "
            f"já usados em dias anteriores:\n{used_items_txt(bank, 'redacao_temas', 'tema')}"
            if missing > 0
            else "\n\nHá temas disponíveis suficientes — não precisa propor novos (deixe new_bank_items vazio)."
        )
        return f"""\
Data: {date_str}
Formato: reels "temas_provaveis" (3 temas prováveis de redação + CTA Avança).

Temas disponíveis no banco (ainda não usados), escolha 3 e use no formato/ordem \
que preferir — 1 slide cover + 3 slides point (1 por tema) + 1 slide cta:
{pool_txt}{extra}

Para cada tema: explique em 1-2 frases por que é provável (fatos/contexto reais e \
atuais, sem inventar números), rotule como "tema provável" (nunca certeza), e dê \
2-3 recortes/ângulos curtos de argumento (items). Use no máximo 1-2 chips (Avança) \
no total, não em todos os slides. Escreva a legenda + 4-6 hashtags. Chame a \
ferramenta emit_reels com o resultado final.{REELS_SLIDE_RULES}"""

    if kind == "dicas_redacao":
        pool, missing = pick_bank_pool(bank, "redacao_dicas", "dica", 4)
        pool_txt = "\n".join(f"- {d}" for d in pool) or "(nenhuma dica disponível ainda não usada)"
        extra = (
            f"\n\nATENÇÃO: só há {len(pool)} dica(s) ainda não usada(s), e precisamos de 4. "
            f"Proponha pelo menos {missing} dica(s) NOVA(S) e prática(s) de redação VUNESP no "
            "campo new_bank_items, e use-as junto com as disponíveis. As dicas novas NÃO podem "
            "repetir nem reformular (com outras palavras) nenhuma destas já usadas em dias "
            f"anteriores:\n{used_items_txt(bank, 'redacao_dicas', 'dica')}"
            if missing > 0
            else "\n\nHá dicas suficientes disponíveis — não precisa propor novas (deixe new_bank_items vazio)."
        )
        return f"""\
Data: {date_str}
Formato: reels "dicas_redacao" (dicas práticas de redação VUNESP + CTA Avança).

Dicas disponíveis no banco (ainda não usadas), escolha e agrupe em 1 slide cover + \
2-3 slides point (agrupe dicas relacionadas por slide, 2-3 itens curtos cada) + 1 \
slide cta:
{pool_txt}{extra}

Escreva a legenda + 4-6 hashtags. Chame a ferramenta emit_reels com o resultado final.{REELS_SLIDE_RULES}"""

    # organizar_ideias / organizar_texto — conteúdo estrutural estático, sem banco
    estrutura = bank["redacao_estrutura"][kind]
    estrutura_txt = "\n".join(f"- {e}" for e in estrutura)
    foco = "organizar as IDEIAS antes de escrever (tese + 2 argumentos)" if kind == "organizar_ideias" else \
        "estruturar o TEXTO (introdução, desenvolvimento, conclusão, coesão)"
    return f"""\
Data: {date_str}
Formato: reels "{kind}" — como {foco}.

Baseie-se nestes pontos (reescreva com suas palavras, não copie literalmente):
{estrutura_txt}

Monte 1 slide cover + 2-3 slides point + 1 slide cta. Escreva a legenda + 4-6 \
hashtags. Chame a ferramenta emit_reels com o resultado final (new_bank_items \
vazio — este kind não usa o banco).{REELS_SLIDE_RULES}"""


def call_claude(client, user_prompt, tool):
    response = client.messages.create(
        model=MODEL,
        max_tokens=8000,
        thinking={"type": "adaptive"},
        output_config={"effort": "high"},
        system=EDITORIAL_RULES,
        tools=[tool],
        tool_choice={"type": "tool", "name": tool["name"]},
        messages=[{"role": "user", "content": user_prompt}],
    )
    for block in response.content:
        if block.type == "tool_use" and block.name == tool["name"]:
            return block.input
    raise RuntimeError(f"Claude não chamou a ferramenta {tool['name']} (stop_reason={response.stop_reason})")


def render_content(spec_path):
    result = subprocess.run(
        [sys.executable, str(RENDER), str(spec_path)],
        capture_output=True, text=True, cwd=str(ROOT),
    )
    print(result.stdout)
    if result.returncode != 0:
        print(result.stderr, file=sys.stderr)
        raise RuntimeError(f"render.py falhou (código {result.returncode})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", help="AAAA-MM-DD (padrão: hoje)")
    ap.add_argument("--no-render", action="store_true", help="só gera o JSON, não chama o render.py")
    args = ap.parse_args()

    target_date = date.fromisoformat(args.date) if args.date else date.today()
    date_str = target_date.isoformat()
    mission = schedule.assignment(target_date)
    kind = mission["kind"]
    fmt = mission["format"]

    if kind == "questao_atualidades":
        print(
            "Hoje é dia de 'questao_atualidades'. Este script não verifica fatos "
            "recentes em tempo real (regra do CLAUDE.md) — gere esse dia pelo Claude "
            "Code numa conversa normal, pedindo pra checar as fontes antes de afirmar."
        )
        sys.exit(1)

    spec_path = ROOT / mission["suggested_spec"]
    client = anthropic_client()

    if fmt == "post":
        user_prompt = build_post_user_prompt(mission, date_str)
        result = call_claude(client, user_prompt, POST_TOOL)
        spec = {
            "date": date_str,
            "format": "post",
            "kind": kind,
            "brand": {"concurso": "PM · SP", "cargo": "Soldado · VUNESP", "site": "www.plataformaavanca.com.br"},
            "post": result["post"],
        }
        if result.get("theme"):
            spec["theme"] = result["theme"]
        caption = result["caption"]
        hashtags = result.get("hashtags", [])
    else:
        yaml, bank = load_bank()
        user_prompt = build_reels_user_prompt(mission, date_str, bank)
        result = call_claude(client, user_prompt, REELS_TOOL)
        spec = {
            "date": date_str,
            "format": "reels",
            "kind": kind,
            "brand": {"concurso": "PM · SÃO PAULO", "cargo": "Soldado · VUNESP", "site": "www.plataformaavanca.com.br"},
            "slides": result["slides"],
        }
        caption = result["caption"]
        hashtags = result.get("hashtags", [])

        if kind in BANK_NEEDS:
            category_key, item_key, count = BANK_NEEDS[kind]
            new_candidates = result.get("new_bank_items") or []
            chosen = apply_bank_consumption(bank, category_key, item_key, new_candidates, count, date_str)
            print(f"Banco ({category_key}) atualizado — usados hoje: {chosen}")
            save_bank(yaml, bank)

    spec_path.parent.mkdir(parents=True, exist_ok=True)
    spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Spec salvo em {spec_path}")

    if args.no_render:
        return

    render_content(spec_path)

    slug = f"{date_str}_{kind}"
    out_dir = ROOT / "output" / slug
    caption_full = caption.strip() + "\n\n" + " ".join(f"#{h.lstrip('#')}" for h in hashtags)
    (out_dir / "caption.txt").write_text(caption_full, encoding="utf-8")
    print(f"Legenda salva em {out_dir / 'caption.txt'}")
    print("\nPronto — revise as imagens e a legenda antes de publicar (app.py ou manual).")


if __name__ == "__main__":
    main()
