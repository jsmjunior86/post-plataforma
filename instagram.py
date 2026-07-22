#!/usr/bin/env python3
"""
instagram.py — publica o conteúdo já renderizado (output/<slug>/) direto no Instagram.

Usa a Graph API de Publicação de Conteúdo da Meta. Duas peças de infraestrutura que a API
exige e que este módulo resolve:
  1. As mídias precisam estar num link público HTTPS — sobem pro Vercel Blob via CLI
     (`vercel blob put`), já que a Vercel só documenta upload oficial via SDK/CLI, não REST cru.
  2. Imagens só em JPEG — os PNGs do render.py são convertidos antes do upload.

Credenciais vêm de variáveis de ambiente (carregadas de .env por app.py):
  IG_USER_ID, IG_ACCESS_TOKEN, BLOB_READ_WRITE_TOKEN, IG_GRAPH_VERSION (opcional).
"""
import os
import re
import subprocess
import time
from pathlib import Path

import requests
from PIL import Image

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "output"

GRAPH_VERSION = os.environ.get("IG_GRAPH_VERSION", "v25.0")
GRAPH_URL = f"https://graph.facebook.com/{GRAPH_VERSION}"

BLOB_URL_RE = re.compile(r"https://\S+\.public\.blob\.vercel-storage\.com/\S+")


class PublishError(RuntimeError):
    """Erro claro (sem stack trace da Graph API) pra mostrar no flash do painel."""


def _require_env():
    missing = [
        name for name in ("IG_USER_ID", "IG_ACCESS_TOKEN", "BLOB_READ_WRITE_TOKEN")
        if not os.environ.get(name)
    ]
    if missing:
        raise PublishError(
            "Faltam variáveis de ambiente: " + ", ".join(missing) +
            ". Preencha o .env (veja .env.example)."
        )


def upload_to_blob(path: Path, pathname: str) -> str:
    token = os.environ["BLOB_READ_WRITE_TOKEN"]
    result = subprocess.run(
        [
            "vercel", "blob", "put", str(path),
            "--access", "public",
            "--allow-overwrite",
            "--pathname", pathname,
            "--rw-token", token,
        ],
        capture_output=True, text=True, cwd=str(ROOT), shell=(os.name == "nt"),
    )
    match = BLOB_URL_RE.search(result.stdout) or BLOB_URL_RE.search(result.stderr)
    if not match:
        raise PublishError(
            f"Falha ao subir {path.name} pro Vercel Blob: "
            + (result.stderr.strip() or result.stdout.strip())[-400:]
        )
    return match.group(0)


def to_jpeg(png_path: Path, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    jpg_path = out_dir / (png_path.stem + ".jpg")
    with Image.open(png_path) as im:
        im.convert("RGB").save(jpg_path, "JPEG", quality=92)
    return jpg_path


def _graph_request(method: str, path: str, **params) -> dict:
    params["access_token"] = os.environ["IG_ACCESS_TOKEN"]
    kwargs = {"params": params} if method == "GET" else {"data": params}
    resp = requests.request(method, f"{GRAPH_URL}/{path}", timeout=60, **kwargs)
    body = resp.json()
    if "error" in body:
        raise PublishError(body["error"].get("message", str(body["error"])))
    return body


def create_media_container(ig_user_id: str, *, image_url: str = None, video_url: str = None,
                            media_type: str = None, caption: str = None,
                            is_carousel_item: bool = False) -> str:
    params = {}
    if image_url:
        params["image_url"] = image_url
    if video_url:
        params["video_url"] = video_url
    if media_type:
        params["media_type"] = media_type
    if caption:
        params["caption"] = caption
    if is_carousel_item:
        params["is_carousel_item"] = "true"
    body = _graph_request("POST", f"{ig_user_id}/media", **params)
    return body["id"]


def create_carousel_container(ig_user_id: str, children_ids: list, caption: str) -> str:
    body = _graph_request(
        "POST", f"{ig_user_id}/media",
        media_type="CAROUSEL", children=",".join(children_ids), caption=caption,
    )
    return body["id"]


def wait_until_ready(container_id: str, timeout: int = 180) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        body = _graph_request("GET", container_id, fields="status_code")
        status = body.get("status_code")
        if status == "FINISHED":
            return
        if status in ("ERROR", "EXPIRED"):
            raise PublishError(f"Processamento da mídia falhou (status: {status}).")
        time.sleep(3)
    raise PublishError("Tempo esgotado esperando o vídeo processar no Instagram.")


def publish_container(ig_user_id: str, creation_id: str) -> str:
    body = _graph_request("POST", f"{ig_user_id}/media_publish", creation_id=creation_id)
    return body["id"]


def get_permalink(media_id: str) -> str:
    body = _graph_request("GET", media_id, fields="permalink")
    return body.get("permalink", "")


def publish_output(slug: str, caption: str) -> dict:
    _require_env()
    ig_user_id = os.environ["IG_USER_ID"]

    out_dir = OUTPUT / slug
    if not out_dir.is_dir():
        raise PublishError(f"Pasta não encontrada: output/{slug}")

    video = out_dir / "reels.mp4"
    pngs = sorted(out_dir.glob("*.png"))

    if video.exists():
        video_url = upload_to_blob(video, f"{slug}/reels.mp4")
        creation_id = create_media_container(
            ig_user_id, video_url=video_url, media_type="REELS", caption=caption,
        )
        wait_until_ready(creation_id)
    elif len(pngs) == 1:
        jpg = to_jpeg(pngs[0], out_dir / "ig")
        image_url = upload_to_blob(jpg, f"{slug}/{jpg.name}")
        creation_id = create_media_container(ig_user_id, image_url=image_url, caption=caption)
    elif len(pngs) >= 2:
        children_ids = []
        for png in pngs:
            jpg = to_jpeg(png, out_dir / "ig")
            image_url = upload_to_blob(jpg, f"{slug}/{jpg.name}")
            children_ids.append(create_media_container(ig_user_id, image_url=image_url, is_carousel_item=True))
        creation_id = create_carousel_container(ig_user_id, children_ids, caption)
    else:
        raise PublishError(f"Nada pra publicar em output/{slug} (sem PNGs nem reels.mp4).")

    media_id = publish_container(ig_user_id, creation_id)
    return {"media_id": media_id, "permalink": get_permalink(media_id)}
