#!/usr/bin/env python3
"""
render.py — transforma um spec JSON num conjunto de imagens prontas pro Instagram.

Uso:
    python render.py content/2026-07-13.reels.temas.json
    python render.py content/exemplo.json --open   # abre o HTML de preview

O spec define format ("reels" | "post") e os slides/quadros. O código:
  1. injeta o design system (brand.css) e a logo (data URI) no template Jinja
  2. escreve um HTML standalone em output/<data>_<kind>/preview.html
  3. tira screenshot de cada .slide -> PNG 1080x1920 (reels) ou 1080x1350 (post)

Todo o texto vem do spec — a criatividade é do Claude, a montagem é daqui.
"""
import argparse, base64, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TEMPLATES = ROOT / "templates"
BRAND_CSS = ROOT / "brand.css"
LOGO = ROOT / "assets" / "logo-pmsp.png"
LOGO_AVANCA = ROOT / "assets" / "logo-avanca.png"
MARK_AVANCA = ROOT / "assets" / "mark-avanca.png"
OUTPUT = ROOT / "output"

# base 360px * device_scale_factor 3 = tamanho final exato do Instagram
SCALE = 3
DIMS = {"reels": (360, 640), "post": (360, 450)}

# quanto cada slide fica na tela (segundos) no vídeo do reels, por tipo
SLIDE_HOLD = {"cover": 3.2, "point": 3.6, "cta": 3.8}
TRANSITION = 0.45  # duração do crossfade entre slides


def data_uri(path: Path) -> str:
    b64 = base64.b64encode(path.read_bytes()).decode()
    return f"data:image/png;base64,{b64}"


def build_html(spec: dict) -> str:
    from jinja2 import Environment, FileSystemLoader, select_autoescape
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES)),
        autoescape=select_autoescape(enabled_extensions=[]),  # campos usam |safe conscientemente
    )
    fmt = spec.get("format", "reels")
    template = env.get_template(f"{fmt}.html")
    return template.render(
        spec=spec,
        styles=BRAND_CSS.read_text(),
        logo_uri=data_uri(LOGO),
        avanca_logo=data_uri(LOGO_AVANCA),
        avanca_mark=data_uri(MARK_AVANCA),
        site=spec.get("brand", {}).get("site", "www.plataformaavanca.com.br"),
    )


def shoot(html_path: Path, out_dir: Path, fmt: str) -> list[Path]:
    from playwright.sync_api import sync_playwright
    w, h = DIMS[fmt]
    paths = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": w + 60, "height": h}, device_scale_factor=SCALE)
        page.goto(html_path.as_uri())
        page.wait_for_timeout(1400)  # fontes do Google carregarem
        for i, slide in enumerate(page.query_selector_all(".slide"), start=1):
            out = out_dir / f"{i:02d}.png"
            slide.screenshot(path=str(out))
            paths.append(out)
        browser.close()
    return paths


def render_video(imgs: list[Path], slides: list[dict], out_path: Path) -> Path:
    """Monta um MP4 (1080x1920) a partir dos PNGs dos slides, com crossfade entre eles."""
    import subprocess
    from imageio_ffmpeg import get_ffmpeg_exe

    durations = [float(s.get("hold", SLIDE_HOLD.get(s.get("type"), 3.4))) for s in slides]
    n = len(imgs)
    trans = TRANSITION

    cmd = [get_ffmpeg_exe(), "-y"]
    for img, d in zip(imgs, durations):
        cmd += ["-loop", "1", "-t", f"{d:.3f}", "-i", str(img)]
    cmd += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]

    prev = "0:v"
    offset = 0.0
    filters = []
    for i in range(1, n):
        offset += durations[i - 1] - trans
        label = f"v{i}"
        filters.append(f"[{prev}][{i}:v]xfade=transition=fade:duration={trans:.3f}:offset={offset:.3f}[{label}]")
        prev = label
    total = offset + durations[-1] if n > 1 else durations[0]

    # fade final pra preto, pra não cortar seco no último slide
    fade_start = max(total - 0.3, 0.0)
    filters.append(f"[{prev}]fade=t=out:st={fade_start:.3f}:d=0.3[vout]")

    cmd += [
        "-filter_complex", ";".join(filters),
        "-map", "[vout]",
        "-map", f"{n}:a",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
        "-c:a", "aac", "-shortest",
        str(out_path),
    ]
    subprocess.run(cmd, check=True, capture_output=True)
    return out_path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("spec", help="caminho do spec .json")
    ap.add_argument("--no-images", action="store_true", help="só gera o HTML de preview")
    ap.add_argument("--no-video", action="store_true", help="reels: gera só os PNGs, sem o MP4")
    args = ap.parse_args()

    spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    fmt = spec.get("format", "reels")
    if fmt not in DIMS:
        sys.exit(f"format inválido: {fmt} (use 'reels' ou 'post')")

    slug = f"{spec.get('date','sem-data')}_{spec.get('kind','conteudo')}"
    out_dir = OUTPUT / slug
    out_dir.mkdir(parents=True, exist_ok=True)

    html = build_html(spec)
    html_path = out_dir / "preview.html"
    html_path.write_text(html, encoding="utf-8")
    print(f"HTML  -> {html_path}")

    if args.no_images:
        return
    imgs = shoot(html_path, out_dir, fmt)
    for pth in imgs:
        print(f"PNG   -> {pth}")

    if fmt == "reels" and not args.no_video:
        video_path = out_dir / "reels.mp4"
        render_video(imgs, spec.get("slides", []), video_path)
        print(f"MP4   -> {video_path}")

    print(f"\nPronto: {len(imgs)} imagem(ns) em {out_dir}")


if __name__ == "__main__":
    main()
