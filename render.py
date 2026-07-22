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
  4. pra reels, grava o próprio preview.html em modo player (?play=1, ver templates/reels.html)
     tocando a timeline com crossfade real em CSS -> reels.mp4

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
TRANSITION = 0.45  # duração do crossfade entre slides (CSS, tocado ao vivo no player)
FADE_OUT = 0.30    # duração do fade final pra preto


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
    holds_ms = None
    if fmt == "reels":
        holds_ms = [
            int(round(float(s.get("hold", SLIDE_HOLD.get(s.get("type"), 3.4))) * 1000))
            for s in spec.get("slides", [])
        ]
    return template.render(
        spec=spec,
        styles=BRAND_CSS.read_text(),
        logo_uri=data_uri(LOGO),
        avanca_logo=data_uri(LOGO_AVANCA),
        avanca_mark=data_uri(MARK_AVANCA),
        site=spec.get("brand", {}).get("site", "www.plataformaavanca.com.br"),
        holds_ms=holds_ms,
        transition_ms=int(round(TRANSITION * 1000)),
        fade_out_ms=int(round(FADE_OUT * 1000)),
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


def compute_total_ms(durations: list[float], trans: float = TRANSITION) -> int:
    """Duração total da timeline (slide 1 até o fade final), mesma conta usada pelo player JS."""
    n = len(durations)
    if n == 0:
        return 0
    offset = 0.0
    for i in range(1, n):
        offset += durations[i - 1] - trans
    total = offset + durations[-1] if n > 1 else durations[0]
    return int(round(total * 1000))


def record_video(html_path: Path, out_dir: Path, slides: list[dict]) -> Path:
    """Grava o preview.html em modo player (?play=1) — o próprio HTML/CSS toca a timeline
    (crossfade real entre slides), o Playwright só grava a tela. Depois transcodifica pra MP4
    com uma trilha de áudio muda (exigida pelo Reels)."""
    import shutil
    import subprocess
    from imageio_ffmpeg import get_ffmpeg_exe
    from playwright.sync_api import sync_playwright

    w, h = DIMS["reels"]
    durations = [float(s.get("hold", SLIDE_HOLD.get(s.get("type"), 3.4))) for s in slides]
    total_ms = compute_total_ms(durations)

    raw_dir = out_dir / "_video_raw"
    raw_dir.mkdir(exist_ok=True)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            # o gravador de vídeo do Playwright ignora device_scale_factor e captura no
            # tamanho real do viewport (CSS px) — pedir record_video_size maior só cria uma
            # moldura vazia ao redor, sem ampliar o conteúdo. Por isso grava em 360x640 e
            # quem amplia pro tamanho final (1080x1920) é o ffmpeg, no transcode abaixo.
            context = browser.new_context(
                viewport={"width": w, "height": h},
                record_video_dir=str(raw_dir),
                record_video_size={"width": w, "height": h},
            )
            page = context.new_page()
            page.goto(f"{html_path.as_uri()}?play=1")
            # o próprio player avisa quando a timeline (fade-out incluso) termina
            page.wait_for_function("window.__playerDone === true", timeout=total_ms + 15000)
            context.close()
            raw_path = Path(page.video.path())
            browser.close()

        out_path = out_dir / "reels.mp4"
        # a gravação começa antes da navegação (Playwright já filma a aba abrindo o arquivo
        # local), então sobra um trecho morto de carregamento no início. Como sabemos a
        # duração exata da timeline, pegamos só os últimos total_ms segundos do bruto —
        # janela que corresponde exatamente ao que o player realmente tocou.
        cmd = [
            get_ffmpeg_exe(), "-y",
            "-sseof", f"-{total_ms / 1000:.3f}",
            "-i", str(raw_path),
            "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
            "-map", "0:v:0", "-map", "1:a:0",
            "-vf", f"scale={w * SCALE}:{h * SCALE}:flags=lanczos",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
            "-c:a", "aac", "-shortest",
            str(out_path),
        ]
        subprocess.run(cmd, check=True, capture_output=True)
    finally:
        shutil.rmtree(raw_dir, ignore_errors=True)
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
        video_path = record_video(html_path, out_dir, spec.get("slides", []))
        print(f"MP4   -> {video_path}")

    print(f"\nPronto: {len(imgs)} imagem(ns) em {out_dir}")


if __name__ == "__main__":
    main()
