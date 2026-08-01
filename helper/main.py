import glob
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.parse
import urllib.request

from fastapi import FastAPI, HTTPException
from faster_whisper import WhisperModel
from PIL import Image
from pydantic import BaseModel
import pytesseract
import yt_dlp

app = FastAPI()

_whisper_model: WhisperModel | None = None


def get_whisper_model() -> WhisperModel:
    global _whisper_model
    if _whisper_model is None:
        _whisper_model = WhisperModel("small", device="cpu", compute_type="int8")
    return _whisper_model


class ProcessRequest(BaseModel):
    url: str


class ProcessResponse(BaseModel):
    caption: str
    transcript: str
    ocr_text: str


COOKIES_FILE = os.environ.get("IG_COOKIES_FILE")


def download_reel(url: str, workdir: str) -> tuple[str, str]:
    video_path = os.path.join(workdir, "reel.mp4")
    ydl_opts = {
        "outtmpl": video_path,
        "format": "mp4/best",
        "quiet": True,
        "no_warnings": True,
    }
    if COOKIES_FILE:
        ydl_opts["cookiefile"] = COOKIES_FILE
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
    caption = info.get("description") or info.get("title") or ""
    if not os.path.exists(video_path):
        matches = glob.glob(os.path.join(workdir, "reel.*"))
        if not matches:
            raise HTTPException(status_code=502, detail="yt-dlp did not produce a video file")
        video_path = matches[0]
    return video_path, caption


def extract_audio(video_path: str, workdir: str) -> str:
    audio_path = os.path.join(workdir, "audio.wav")
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", video_path,
            "-ar", "16000", "-ac", "1", "-vn", audio_path,
        ],
        check=True,
        capture_output=True,
    )
    return audio_path


def transcribe(audio_path: str) -> str:
    model = get_whisper_model()
    segments, _ = model.transcribe(audio_path, beam_size=1)
    return " ".join(segment.text.strip() for segment in segments).strip()


def sample_frames(video_path: str, workdir: str, interval_seconds: float = 1.5) -> list[str]:
    frames_dir = os.path.join(workdir, "frames")
    os.makedirs(frames_dir, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", video_path,
            "-vf", f"fps=1/{interval_seconds}",
            os.path.join(frames_dir, "frame_%03d.jpg"),
        ],
        check=True,
        capture_output=True,
    )
    return sorted(glob.glob(os.path.join(frames_dir, "*.jpg")))


def ocr_frames(frame_paths: list[str]) -> str:
    seen = set()
    lines = []
    for frame_path in frame_paths:
        text = pytesseract.image_to_string(Image.open(frame_path)).strip()
        for line in text.splitlines():
            line = line.strip()
            if line and line not in seen:
                seen.add(line)
                lines.append(line)
    return "\n".join(lines)


@app.post("/process", response_model=ProcessResponse)
def process(req: ProcessRequest) -> ProcessResponse:
    workdir = tempfile.mkdtemp(prefix="reel_")
    try:
        video_path, caption = download_reel(req.url, workdir)
        audio_path = extract_audio(video_path, workdir)
        transcript = transcribe(audio_path)
        frame_paths = sample_frames(video_path, workdir)
        ocr_text = ocr_frames(frame_paths)
        return ProcessResponse(caption=caption, transcript=transcript, ocr_text=ocr_text)
    except subprocess.CalledProcessError as exc:
        raise HTTPException(status_code=502, detail=f"ffmpeg failed: {exc.stderr.decode(errors='ignore')}")
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


class ResolveRequest(BaseModel):
    names: list[str]
    context: str = ""


GITHUB_SEARCH = "https://api.github.com/search/repositories"


def search_one(name: str, context: str) -> str:
    """Best-effort lookup of a tool's repo. Keyless GitHub search; unauthenticated
    callers get ~10 requests/minute, which is ample for a few reels a day.

    Returns "" rather than a doubtful link — an empty result is far better than
    pointing at the wrong project.
    """
    name = name.strip()
    if not name:
        return ""
    query = f"{name} {context}".strip()
    # Default relevance ordering: sorting by stars surfaces unrelated popular repos.
    url = f"{GITHUB_SEARCH}?" + urllib.parse.urlencode({"q": query, "per_page": "10"})
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "instagram-tool-bot",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
    except Exception:
        return ""

    slug = re.sub(r"[^a-z0-9]", "", name.lower())
    if not slug:
        return ""
    for item in data.get("items", []):
        repo_name = re.sub(r"[^a-z0-9]", "", item.get("name", "").lower())
        # Only accept a repo whose own name actually matches the tool name;
        # keyword-only matches are usually unrelated projects.
        if repo_name == slug:
            return item.get("html_url", "")
    return ""


@app.post("/resolve")
def resolve(req: ResolveRequest) -> dict:
    return {"links": {name: search_one(name, req.context) for name in req.names}}


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}
