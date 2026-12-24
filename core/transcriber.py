# import whisper
# import os
# WHISPER_MODEL=os.getenv("WHISPER_MODEL","medium")
# # if we are running second time we have to prevent reload of the model
# _model=None
# SARVAM_API_KEY=os.getenv("SARVAM_API_KEY")
# def load_model():
#     global _model
#     if _model is None:
#         print("loading model...")
#         _model=whisper.load_model(WHISPER_MODEL)
#         print("WHISPER MODEL LOADED SUCCESSFULLY")
#     return _model
# def transcribe_chunk(chunk_path: str,translate:bool=False)->str: # returns transcription text
#     model=load_model()
#     task="translate"if translate else "transcribe" # ternary if else
#     # Transcribe this audio chunk using the Whisper model
# # chunk_path: path to the audio file to transcribe
# # task: "transcribe" (same language) or "translate" (to English)
#     result=model.transcribe(chunk_path,task=task) 
#     return result['text']

# # if there is a error in any chunk all fn will stop and error will known to us and if we wrap all in a single it will make us we will not be able to know error

# def transcribe_all(chunks:list,translate:bool=False)->str:
#     full_transcript=""
#     for i,chunk in enumerate(chunks):# i->index chunk->values
#         print(f"Transcribing chunk {i+1}")
#         text=transcribe_chunk(chunk,translate=translate)

#         full_transcript+=text+" "
#     print("Transcription completed")
#     return full_transcript
import hashlib  # ADDED: to name cached transcripts
import logging
import os
import re  # ADDED: to read Groq's "try again in 14m24s" hint
import threading  # ADDED: guards the shared local Whisper model
import time
from concurrent.futures import ThreadPoolExecutor  # ADDED: transcribe a few chunks at once

from dotenv import load_dotenv
from groq import Groq, RateLimitError  # CHANGED: handle 429 separately

# Ensure .env is prioritized over system variables.
load_dotenv(override=True)

CACHE_DIR = "transcript_cache"  # ADDED
# ADDED: tried in this order. Translation uses whisper-large-v3.
TRANSCRIBE_MODELS = ["whisper-large-v3-turbo", "whisper-large-v3"]
TRANSLATE_MODELS = ["whisper-large-v3"]

_exhausted = {}       # ADDED: model -> time until which we skip it
_local_model = None   # ADDED: local Whisper is loaded only if needed
_local_lock = threading.Lock()  # ADDED: only one thread loads/uses local Whisper at a time
# ADDED: how many chunks are sent to Groq at the same time (keep small for free tier RPM)
MAX_WORKERS = int(os.getenv("TRANSCRIBE_WORKERS", "3"))


# ADDED: figure out how long Groq wants us to wait instead of guessing.
# Uses the retry-after header if present, else parses "try again in 14m24s" / "1.5s" / "720ms".
def _retry_after_seconds(error, default: float) -> float:
    try:
        header = error.response.headers.get("retry-after")
        if header:
            return float(header)
    except Exception:
        pass
    match = re.search(r"try again in ([\d.hms]+)", str(error))
    if match:
        units = {"h": 3600, "m": 60, "s": 1, "ms": 0.001}
        total = sum(float(value) * units[unit]
                    for value, unit in re.findall(r"([\d.]+)(ms|h|m|s)", match.group(1)))
        if total > 0:
            return total
    return default


def get_groq_client():
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if not key:
        import streamlit as st
        try:
            key = st.secrets["GROQ_API_KEY"]
        except Exception:
            pass
    if not key:
        raise ValueError("Cannot transcribe: GROQ_API_KEY is missing from both "
                         "environment variables and Streamlit secrets.")
    return Groq(api_key=key, max_retries=0)  # CHANGED: we do the retries ourselves


def _call_groq(client, chunk_path: str, model: str, translate: bool) -> str:
    endpoint = client.audio.translations if translate else client.audio.transcriptions
    with open(chunk_path, "rb") as file:
        response = endpoint.create(file=file, model=model, response_format="text")
    return (response if isinstance(response, str) else response.text).strip()


# ADDED: free fallback that runs on your own machine
def _transcribe_local(chunk_path: str, translate: bool) -> str:
    global _local_model
    # CHANGED: lock so parallel chunks don't load the model twice / fight over the CPU
    with _local_lock:
        if _local_model is None:
            from faster_whisper import WhisperModel  # pip install faster-whisper
            _local_model = WhisperModel(os.getenv("WHISPER_MODEL", "small"),
                                        device="cpu", compute_type="int8")
        # CHANGED: vad_filter skips silence and beam_size=1 is ~2x faster on CPU
        segments, _ = _local_model.transcribe(
            chunk_path, task="translate" if translate else "transcribe",
            vad_filter=True, beam_size=1)
        return " ".join(s.text.strip() for s in segments)


# CHANGED: try each Groq model, then local Whisper
def _transcribe_uncached(chunk_path: str, translate: bool) -> str:
    size_mb = os.path.getsize(chunk_path) / (1024 * 1024)
    client = get_groq_client() if size_mb <= 24 else None

    models = TRANSLATE_MODELS if translate else TRANSCRIBE_MODELS
    for model in models if client else []:
        if time.time() < _exhausted.get(model, 0):
            continue
        for attempt in range(3):
            try:
                return _call_groq(client, chunk_path, model, translate)
            except RateLimitError as e:
                message = str(e)
                wait = _retry_after_seconds(e, 20)  # ADDED: Groq's own wait hint
                # daily or hourly limit: waiting a few seconds is useless
                # CHANGED: also treat any wait longer than a minute the same way
                if any(x in message for x in ("per day", "per hour")) or wait > 60:
                    logging.warning("%s quota used up for %.0fs, switching", model, wait)
                    # CHANGED: skip the model for exactly as long as Groq says (was a fixed 15 min before)
                    _exhausted[model] = time.time() + max(wait, 60)
                    break
                if attempt < 2:
                    time.sleep(wait + 1)  # per-minute limit: wait and retry
            except Exception as e:
                logging.warning("Groq attempt %d failed: %s", attempt + 1, e)
                if attempt < 2:
                    time.sleep(2 ** attempt)

    logging.warning("Groq unavailable for this chunk, using local Whisper")
    try:
        return _transcribe_local(chunk_path, translate)
    except ImportError:
        # ADDED: clear message instead of a bare "No module named faster_whisper"
        waits = [_exhausted.get(m, 0) - time.time() for m in models]
        minutes = max(1, int(min(waits) // 60) + 1) if waits and min(waits) > 0 else None
        hint = f" Groq quota resets in about {minutes} min." if minutes else ""
        raise RuntimeError(
            "All Groq Whisper models are rate-limited and the local fallback "
            "'faster-whisper' is not installed (pip install faster-whisper)." + hint +
            " Chunks already transcribed are cached, so re-running later resumes."
        )


def transcribe_chunk(chunk_path: str, translate: bool = False) -> str:
    # ADDED: cache by audio content, so reruns cost no requests
    with open(chunk_path, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    suffix = "en" if translate else "orig"
    cache_file = os.path.join(CACHE_DIR, f"{digest}_{suffix}.txt")
    if os.path.exists(cache_file):
        with open(cache_file, encoding="utf-8") as f:
            return f.read()

    text = _transcribe_uncached(chunk_path, translate)

    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(cache_file, "w", encoding="utf-8") as f:
        f.write(text)
    return text


def transcribe_all(chunks: list, translate: bool = False) -> str:
    """Processes all chunks sequentially."""
    # CHANGED: runs up to MAX_WORKERS chunks at once; pool.map keeps the original order
    def _one(item):
        i, chunk = item
        print(f"Transcribing chunk {i + 1}/{len(chunks)}")
        return transcribe_chunk(chunk, translate=translate)

    workers = max(1, min(MAX_WORKERS, len(chunks)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        texts = list(pool.map(_one, enumerate(chunks)))
    return " ".join(texts)

    return full_transcript

#  
