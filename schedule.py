#!/usr/bin/env python3
"""
schedule.py — diz o que postar HOJE (ou numa data).

Regra padrão: dias alternam entre REELS e POST simples.
Dentro de cada tipo, os formatos giram numa fila (round-robin) para não repetir.
O Claude lê este briefing e produz o spec JSON do dia.

Uso:
    python schedule.py                 # hoje
    python schedule.py --date 2026-07-20
    python schedule.py --days 7        # próximos 7 dias (planejamento)
    python schedule.py --json          # saída em JSON (pro Claude Code parsear)
"""
import argparse, json
from datetime import date, timedelta

# Âncora: a partir daqui contamos os dias. Dia par -> reels, ímpar -> post.
ANCHOR = date(2026, 7, 13)

REELS_KINDS = [
    ("temas_provaveis",  "3 temas prováveis de redação (com recortes) + CTA Avança"),
    ("dicas_redacao",    "dicas práticas para uma boa redação VUNESP (o que pontua / o que zera)"),
    ("organizar_ideias", "como organizar as IDEIAS antes de escrever (tese + 2 argumentos)"),
    ("organizar_texto",  "como estruturar o TEXTO (introdução, desenvolvimento, conclusão, coesão)"),
]

POST_KINDS = [
    ("questao_portugues",   "Língua Portuguesa e interpretação de texto"),
    ("questao_matematica",  "Matemática / raciocínio (porcentagem, razão, regra de três)"),
    ("questao_atualidades", "Conhecimentos gerais / atualidades (checar fatos recentes)"),
    ("questao_informatica", "Noções de informática"),
    ("questao_adm_publica", "Noções de administração pública"),
]


def assignment(d: date) -> dict:
    delta = (d - ANCHOR).days
    is_reels = (delta % 2 == 0)
    if is_reels:
        idx = (delta // 2) % len(REELS_KINDS)
        kind, brief = REELS_KINDS[idx]
        fmt = "reels"
    else:
        idx = (delta // 2) % len(POST_KINDS)
        kind, brief = POST_KINDS[idx]
        fmt = "post"
    return {
        "date": d.isoformat(),
        "weekday": d.strftime("%A"),
        "format": fmt,
        "kind": kind,
        "brief": brief,
        "suggested_spec": f"content/{d.isoformat()}.{fmt}.{kind.split('_')[-1]}.json",
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", help="YYYY-MM-DD (padrão: hoje)")
    ap.add_argument("--days", type=int, default=1, help="quantos dias a partir da data")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    start = date.fromisoformat(args.date) if args.date else date.today()
    plan = [assignment(start + timedelta(days=i)) for i in range(args.days)]

    if args.json:
        print(json.dumps(plan if args.days > 1 else plan[0], ensure_ascii=False, indent=2))
        return

    for a in plan:
        print(f"\n{a['date']} ({a['weekday']})")
        print(f"  tipo   : {a['format'].upper()}  ·  {a['kind']}")
        print(f"  briefing: {a['brief']}")
        print(f"  salvar em: {a['suggested_spec']}")


if __name__ == "__main__":
    main()
