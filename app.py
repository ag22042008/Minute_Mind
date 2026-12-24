"""
MinuteMind
----------
Turn any meeting recording into instant summaries, action items, key
decisions, open questions, and a chatbot that remembers everything discussed.

Run with:
    streamlit run app.py

Expects to sit alongside your existing project structure:
    utils/audio_processor.py
    core/transcriber.py
    core/summarise.py
    core/extractor.py
    core/rag_engine.py
    .env
"""

import os
import re
import tempfile
import shutil

import streamlit as st
from dotenv import load_dotenv

from utils.audio_processor import process_input
from core.transcriber import transcribe_all
from core.summarise import summarize, generate_title
from core.extractor import actionable_items, extract_questions, key_decisions
from core.rag_engine import build_rag_chain, ask_questions

load_dotenv()

# ==========================================================================
# Page config
# ==========================================================================
st.set_page_config(
    page_title="MinuteMind",
    page_icon=":material/graphic_eq:",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ==========================================================================
# Small render helpers
# ==========================================================================
def sanitize_content(text: str) -> str:
    """Defensively clean up whatever the backend functions hand back.

    Some LLM prompts wrap their answer in a ```code fence```, or echo back
    raw HTML wrapper tags, or occasionally duplicate a fallback sentence.
    None of that is meant to be shown to the user, so strip it here rather
    than let it leak into the UI as literal text.
    """
    text = str(text).strip()
    text = re.sub(r"^```[a-zA-Z]*\s*\n?", "", text)     # leading ```lang fence
    text = re.sub(r"\n?```\s*$", "", text)               # trailing ``` fence
    text = re.sub(r"</?div[^>]*>", "", text, flags=re.IGNORECASE)  # stray <div>/</div>
    text = text.strip()

    # collapse "X.X." style exact-duplicate output into a single "X."
    n = len(text)
    if n > 1 and n % 2 == 0 and text[:n // 2] == text[n // 2:]:
        text = text[:n // 2]

    return text.strip()


def render_card(title: str, icon: str, body: str, stretch: bool = False):
    """Render a clean native Streamlit bordered card for a meeting section."""
    with st.container(border=True, height="stretch" if stretch else "content"):
        st.subheader(f"{icon} {title}")
        cleaned = sanitize_content(body)
        st.markdown(cleaned if cleaned else "—")


CHAIN_STEPS = [
    ("01", "Capture audio"),
    ("02", "Transcribe speech"),
    ("03", "Name the session"),
    ("04", "Summarize"),
    ("05", "Extract insights"),
    ("06", "Index for chat"),
]

# ==========================================================================
# Session state
# ==========================================================================
DEFAULTS = {
    "processed": False,
    "title": "",
    "transcript": "",
    "summary": "",
    "action_items": "",
    "key_decisions": "",
    "open_questions": "",
    "rag_chain": None,
    "chat_history": [],
    "is_running": False,
}
for k, v in DEFAULTS.items():
    if k not in st.session_state:
        st.session_state[k] = v


def reset_state():
    if st.session_state.get("is_running", False):
        st.session_state.is_running = False
        return
    for k, v in DEFAULTS.items():
        st.session_state[k] = v
    if os.path.exists("downloades"):
        try:
            shutil.rmtree("downloades")
        except Exception:
            pass


def run_pipeline(source: str) -> bool:
    """Runs the full pipeline. Returns True on success, False on failure
    (in which case a simple error message has already been shown)."""
    st.session_state.is_running = True
    status = st.status("Processing meeting recording…", expanded=True)
    try:
        status.write("01 · Capturing audio…")
        chunks = process_input(source)

        status.write("02 · Transcribing speech…")
        transcription = transcribe_all(chunks)

        status.write("03 · Naming the session…")
        title = generate_title(transcription)

        status.write("04 · Summarizing…")
        summary = summarize(transcription)

        status.write("05 · Extracting action items, decisions & questions…")
        actions = actionable_items(transcription)
        decisions = key_decisions(transcription)
        questions = extract_questions(transcription)

        status.write("06 · Indexing for chat…")
        rag_chain = build_rag_chain(transcription)

        status.update(label="Meeting notes ready.", state="complete", expanded=False)

        st.session_state.update(
            {
                "processed": True,
                "title": title,
                "transcript": transcription,
                "summary": summary,
                "action_items": actions,
                "key_decisions": decisions,
                "open_questions": questions,
                "rag_chain": rag_chain,
                "chat_history": [],
            }
        )
        return True

    except Exception as e:
        status.update(label="Pipeline failed", state="error", expanded=False)
        st.session_state.processed = False
        err = str(e)
        # Give a clear, actionable message for YouTube IP-blocking errors
        if any(kw in err for kw in ["403", "Forbidden", "format is not available", "PO Token", "n challenge", "page needs to be reloaded"]):
            st.error(
                "YouTube blocked this request from the cloud server IP.\n\n"
                "**Fix:** Download the video/audio locally first (use [yt-dlp](https://github.com/yt-dlp/yt-dlp) "
                "or any YouTube downloader), then upload the file directly in the sidebar.",
                icon=":material/warning:",
            )
        # ADDED: friendly message for free-tier quota (429) errors from Groq / Gemini
        elif any(kw in err for kw in ["429", "rate_limit_exceeded", "RESOURCE_EXHAUSTED", "rate-limited"]):
            st.error(
                "A free-tier API quota was reached (Groq Whisper or Gemini embeddings).\n\n"
                "Finished transcript chunks and embeddings are cached, so pressing **Analyze** "
                "again after the wait resumes where it stopped instead of starting over.\n\n"
                f"Details: {e}",
                icon=":material/hourglass_top:",
            )
        else:
            st.error(f"Something went wrong while processing this source: {e}", icon=":material/error:")
        return False

    finally:
        st.session_state.is_running = False


# ==========================================================================
# Sidebar — workspace controls
# ==========================================================================
with st.sidebar:
    st.markdown("### :material/graphic_eq: MinuteMind")
    st.caption("Meeting notes, action items & Q&A")

    # YouTube Cloud IP blocking makes direct URL downloads too unreliable on cloud hosts,
    # so we exclusively use the file upload method and instruct the user.
    st.info(
        "To transcribe a YouTube video, download it locally with "
        "[yt-dlp](https://github.com/yt-dlp/yt-dlp) or any downloader, then upload the file below.",
        icon=":material/info:",
    )

    source_value = None
    source_id = None

    uploaded = st.file_uploader(
        "Upload recording",
        type=["mp3", "wav", "m4a", "mp4", "mov", "mkv"],
        help="Supported formats: MP3, WAV, M4A, MP4, MOV, MKV",
    )
    if uploaded is not None:
        source_id = f"file:{uploaded.name}:{uploaded.size}"
        # a different file was picked than the one currently loaded —
        # clear old results immediately so they don't linger on screen
        if st.session_state.get("last_source_id") != source_id:
            reset_state()
        # UPDATED: Streamlit reruns this script on every click (e.g. each chat question).
        # Previously the whole upload was re-written to a new temp folder every rerun,
        # which is very slow for large recordings. Now it is written once per file.
        cached_path = st.session_state.get("upload_path")
        if st.session_state.get("upload_id") == source_id and cached_path and os.path.exists(cached_path):
            source_value = cached_path
        else:
            tmp_dir = tempfile.mkdtemp()
            tmp_path = os.path.join(tmp_dir, uploaded.name)
            with open(tmp_path, "wb") as f:
                f.write(uploaded.getbuffer())
            st.session_state.upload_id = source_id
            st.session_state.upload_path = tmp_path
            source_value = tmp_path

    run_clicked = st.button(
        "Analyze recording",
        type="primary",
        icon=":material/play_arrow:",
        width="stretch",
        disabled=not source_value,
    )
    st.button(
        "Reset console",
        type="secondary",
        icon=":material/refresh:",
        width="stretch",
        on_click=reset_state,
    )

    if run_clicked and source_value:
        reset_state()  # always start from a clean slate before loading the new source
        st.session_state.last_source_id = source_id
        run_pipeline(source_value)

    st.divider()
    st.caption("PIPELINE STATUS")
    for num, label in CHAIN_STEPS:
        done = st.session_state.processed
        if done:
            st.markdown(f":green[:material/check_circle:] `{num}` {label}")
        else:
            st.markdown(f":gray[:material/radio_button_unchecked:] `{num}` :gray[{label}]")


# ==========================================================================
# Main — header
# ==========================================================================
st.title("MinuteMind")
st.caption(
    "Turn any meeting recording into structured notes, action items, key decisions, "
    "and a searchable Q&A assistant."
)

# ==========================================================================
# Main — content
# ==========================================================================
if not st.session_state.processed:
    with st.container(border=True):
        st.subheader(":material/upload_file: Ready when you are")
        st.markdown(
            "Upload an audio or video recording in the sidebar and click **Analyze recording** "
            "to generate your meeting brief."
        )
        col1, col2, col3 = st.columns(3, gap="medium")
        with col1:
            st.markdown("**:material/description: Accurate transcript**")
            st.caption("Chunks long recordings automatically and caches progress.")
        with col2:
            st.markdown("**:material/checklist: Structured digest**")
            st.caption("Summary, action items with owners, decisions, and open questions.")
        with col3:
            st.markdown("**:material/forum: Grounded Q&A**")
            st.caption("Ask follow-up questions answered strictly from the transcript.")
else:
    header_col, badge_col = st.columns([5, 1], vertical_alignment="bottom")
    with header_col:
        st.header(sanitize_content(st.session_state.title))
    with badge_col:
        st.badge("Notes ready", icon=":material/check:", color="green")

    render_card("Summary", ":material/summarize:", st.session_state.summary)

    c1, c2, c3 = st.columns(3, gap="medium")
    with c1:
        render_card("Action items", ":material/task_alt:", st.session_state.action_items, stretch=True)
    with c2:
        render_card("Key decisions", ":material/gavel:", st.session_state.key_decisions, stretch=True)
    with c3:
        render_card("Open questions", ":material/help_outline:", st.session_state.open_questions, stretch=True)

    with st.expander("Full transcript", icon=":material/article:"):
        cleaned_transcript = sanitize_content(st.session_state.transcript)
        st.download_button(
            "Download transcript (.txt)",
            data=cleaned_transcript,
            file_name="transcript.txt",
            mime="text/plain",
            icon=":material/download:",
        )
        st.text_area(
            "Meeting transcript",
            value=cleaned_transcript,
            height=300,
            disabled=True,
            label_visibility="collapsed",
        )

    st.divider()
    chat_header_col, clear_col = st.columns([5, 1], vertical_alignment="bottom")
    with chat_header_col:
        st.subheader(":material/forum: Ask MinuteMind")
        st.caption("Ask anything about this meeting — answers are grounded in the transcript.")
    with clear_col:
        if st.session_state.chat_history:
            if st.button("Clear chat", type="secondary", icon=":material/delete_sweep:", width="stretch"):
                st.session_state.chat_history = []
                st.rerun()

    for role, msg in st.session_state.chat_history:
        with st.chat_message(role):
            st.markdown(msg if role == "user" else sanitize_content(msg))

    if question := st.chat_input("What did we decide about the launch date?"):
        question = question.strip()
        if question:
            st.session_state.chat_history.append(("user", question))
            with st.chat_message("user"):
                st.markdown(question)
            with st.chat_message("assistant"):
                with st.spinner("Searching transcript…"):
                    try:
                        answer = ask_questions(st.session_state.rag_chain, question)
                    except Exception as e:
                        answer = f"Couldn't answer that — {e}"
                st.markdown(sanitize_content(answer))
            st.session_state.chat_history.append(("assistant", answer))
            st.rerun()
