#!/usr/bin/env python3
"""
app.py — painel local do PMSP Content Studio.

Mostra a missão do dia, os specs disponíveis em content/ (com botão pra
gerar as imagens sem usar o terminal) e uma galeria do que já foi
renderizado em output/.

Uso:
    python app.py            # sobe em http://127.0.0.1:5000 e abre o navegador
"""
import json
import os
import subprocess
import sys
import threading
import webbrowser
from datetime import date
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, abort, flash, redirect, render_template, request, send_from_directory, url_for

import instagram
from schedule import assignment

load_dotenv()

ROOT = Path(__file__).resolve().parent
CONTENT = ROOT / "content"
OUTPUT = ROOT / "output"
RENDER = ROOT / "render.py"
AUTO_GENERATE = ROOT / "auto_generate.py"

app = Flask(__name__, template_folder="webui/templates", static_folder="webui/static")
app.secret_key = "pmsp-content-studio-local"  # painel local, sem exposição externa


def slug_for(spec: dict) -> str:
    return f"{spec.get('date', 'sem-data')}_{spec.get('kind', 'conteudo')}"


def list_specs():
    specs = []
    for path in sorted(CONTENT.glob("*.json")) + sorted(CONTENT.glob("examples/*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        slug = slug_for(data)
        out_dir = OUTPUT / slug
        pngs = sorted(out_dir.glob("*.png")) if out_dir.exists() else []
        specs.append({
            "path": path.relative_to(ROOT).as_posix(),
            "name": path.name,
            "is_example": "examples" in path.parts,
            "date": data.get("date", "?"),
            "format": data.get("format", "?"),
            "kind": data.get("kind", "?"),
            "slug": slug,
            "rendered": bool(pngs),
            "image_count": len(pngs),
        })
    specs.sort(key=lambda s: s["date"], reverse=True)
    return specs


def list_outputs():
    outputs = []
    if not OUTPUT.exists():
        return outputs
    for folder in sorted(OUTPUT.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if not folder.is_dir():
            continue
        pngs = sorted(folder.glob("*.png"))
        if not pngs:
            continue
        video = folder / "reels.mp4"
        caption_file = folder / "caption.txt"
        if video.exists():
            publish_mode = "Reels"
        elif len(pngs) == 1:
            publish_mode = "Imagem única"
        else:
            publish_mode = f"Carrossel ({len(pngs)} imagens)"
        outputs.append({
            "slug": folder.name,
            "folder": str(folder),
            "images": [p.name for p in pngs],
            "has_preview": (folder / "preview.html").exists(),
            "video": video.name if video.exists() else None,
            "caption": caption_file.read_text(encoding="utf-8") if caption_file.exists() else "",
            "publish_mode": publish_mode,
        })
    return outputs


@app.route("/")
def index():
    mission = assignment(date.today())
    mission["already_generated"] = (ROOT / mission["suggested_spec"]).is_file()
    mission["is_atualidades"] = mission["kind"] == "questao_atualidades"
    mission["has_api_key"] = bool(os.environ.get("ANTHROPIC_API_KEY"))
    return render_template(
        "dashboard.html",
        mission=mission,
        specs=list_specs(),
        outputs=list_outputs(),
    )


@app.route("/render", methods=["POST"])
def render():
    spec_rel = request.form.get("spec", "")
    spec_path = (ROOT / spec_rel).resolve()
    if not spec_path.is_file() or CONTENT.resolve() not in spec_path.parents:
        abort(400)

    result = subprocess.run(
        [sys.executable, str(RENDER), str(spec_path)],
        capture_output=True, text=True, cwd=str(ROOT),
    )
    if result.returncode == 0:
        flash(f"Imagens geradas a partir de {spec_path.name}.", "ok")
    else:
        flash(f"Falha ao gerar {spec_path.name}: {result.stderr.strip()[-400:]}", "erro")
    return redirect(url_for("index"))


@app.route("/auto_generate", methods=["POST"])
def auto_generate():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        flash("Falta ANTHROPIC_API_KEY no .env — preencha e reinicie o painel.", "erro")
        return redirect(url_for("index"))

    result = subprocess.run(
        [sys.executable, str(AUTO_GENERATE)],
        capture_output=True, text=True, cwd=str(ROOT),
    )
    if result.returncode == 0:
        flash("Conteúdo do dia gerado e renderizado — revise antes de publicar.", "ok")
    elif "questao_atualidades" in result.stdout:
        flash(result.stdout.strip()[-500:], "erro")
    else:
        flash(f"Falha ao gerar automaticamente: {result.stderr.strip()[-500:]}", "erro")
    return redirect(url_for("index"))


@app.route("/publish/<path:slug>", methods=["POST"])
def publish(slug):
    out_dir = (OUTPUT / slug).resolve()
    if OUTPUT.resolve() not in out_dir.parents or not out_dir.is_dir():
        abort(404)

    caption = request.form.get("caption", "").strip()
    (out_dir / "caption.txt").write_text(caption, encoding="utf-8")

    try:
        result = instagram.publish_output(slug, caption)
    except instagram.PublishError as exc:
        flash(f"Falha ao publicar {slug}: {exc}", "erro")
    except Exception as exc:  # erro inesperado (rede, subprocess, etc.)
        flash(f"Falha ao publicar {slug}: {str(exc)[-400:]}", "erro")
    else:
        link = result.get("permalink") or f"media id {result.get('media_id')}"
        flash(f"Publicado no Instagram: {link}", "ok")
    return redirect(url_for("index"))


@app.route("/img/<path:filename>")
def img(filename):
    full = (OUTPUT / filename).resolve()
    if OUTPUT.resolve() not in full.parents or not full.is_file():
        abort(404)
    return send_from_directory(OUTPUT, filename)


@app.route("/open/<path:slug>")
def open_folder(slug):
    folder = (OUTPUT / slug).resolve()
    if OUTPUT.resolve() not in folder.parents or not folder.is_dir():
        abort(404)
    if sys.platform == "win32":
        os.startfile(folder)  # noqa: S606 — painel local, uso interno
    return redirect(url_for("index"))


def main():
    if os.environ.get("WERKZEUG_RUN_MAIN") != "true":
        threading.Timer(1.0, lambda: webbrowser.open("http://127.0.0.1:5000/")).start()
    app.run(port=5000, debug=False)


if __name__ == "__main__":
    main()
