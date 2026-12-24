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
    initial_sidebar_state="collapsed",
)

# Colourful warm sunrise-editorial palette (terracotta, golden amber, forest sage)
# blended with warm cream and white — no blue, purple, or black.
st.html(
    """
<style>
.stApp {
    background: linear-gradient(135deg, #FCE9D8 0%, #FDF4EB 45%, #F4F7F0 100%);
}
.mm-brand {
    display: inline-flex;
    align-items: center;
    gap: 0.5rem;
    font-weight: 800;
    font-size: 1.1rem;
    letter-spacing: -0.02em;
    color: #2B1E18;
}
.mm-brand-dot {
    width: 11px;
    height: 11px;
    border-radius: 50%;
    background: linear-gradient(135deg, #C85527, #E09132);
    display: inline-block;
}
.mm-hero-banner {
    background: linear-gradient(135deg, #FFF7EF 0%, #FDEBD9 55%, #EFF6F0 100%);
    border: 1px solid #EBCFB8;
    border-radius: 14px;
    padding: 1.8rem 2rem 1.5rem 2rem;
    margin-bottom: 1.25rem;
}
.mm-hero-tag {
    display: inline-block;
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: #B8471B;
    background: #FCE0CC;
    padding: 0.25rem 0.65rem;
    border-radius: 999px;
    margin-bottom: 0.85rem;
}
.mm-hero {
    font-size: clamp(2rem, 3.8vw, 3rem);
    font-weight: 800;
    line-height: 1.08;
    letter-spacing: -0.03em;
    color: #2B1E18;
    margin: 0 0 0.85rem 0;
}
.mm-subtitle {
    font-size: 1rem;
    line-height: 1.6;
    color: #5E4B41;
    max-width: 540px;
    margin: 0;
}
.mm-section-head {
    font-size: 0.95rem;
    font-weight: 700;
    color: #2B1E18;
    padding-bottom: 0.5rem;
    border-bottom: 2px solid #C85527;
    margin-bottom: 0.75rem;
}
.mm-section-head.sage { border-bottom-color: #2D6A4F; color: #1E4D38; }
.mm-section-head.amber { border-bottom-color: #C47A12; color: #7C4A07; }
.mm-section-head.coral { border-bottom-color: #D96B38; color: #8A3914; }
.mm-panel {
    background: #FFFFFF;
    border: 1px solid #EBD7C5;
    border-radius: 12px;
    padding: 1.25rem 1.4rem;
    margin-bottom: 1rem;
    box-shadow: 0 2px 10px rgba(154, 79, 36, 0.05);
}
.mm-panel.sage {
    background: linear-gradient(180deg, #F1F8F4 0%, #FFFFFF 42%);
    border-color: #CBE3D5;
}
.mm-panel.amber {
    background: linear-gradient(180deg, #FEF7E8 0%, #FFFFFF 42%);
    border-color: #EED9AF;
}
.mm-panel.coral {
    background: linear-gradient(180deg, #FDF2EB 0%, #FFFFFF 38%);
    border-color: #EFCFB9;
}
.mm-step-card {
    background: #FFFFFF;
    border: 1px solid #EBD7C5;
    border-radius: 12px;
    padding: 1.2rem 1.3rem;
    box-shadow: 0 2px 10px rgba(154, 79, 36, 0.05);
}
.mm-step-row {
    display: flex;
    align-items: flex-start;
    gap: 0.8rem;
    padding: 0.7rem 0;
    border-bottom: 1px solid #F3E6DA;
    font-size: 0.9rem;
    line-height: 1.45;
    color: #3D2E27;
}
.mm-step-row:last-child { border-bottom: none; }
.mm-step-num {
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.75rem;
    font-weight: 700;
    color: #FFFFFF;
    min-width: 24px;
    height: 24px;
    border-radius: 50%;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
}
.mm-step-num.s1 { background: #C85527; }
.mm-step-num.s2 { background: #D48817; }
.mm-step-num.s3 { background: #2D6A4F; }
.mm-step-num.s4 { background: #7A8B3C; }
.mm-item-row {
    padding: 0.6rem 0;
    border-bottom: 1px solid #F1E7DE;
    font-size: 0.92rem;
    line-height: 1.55;
    color: #3D2E27;
}
.mm-item-row:last-child { border-bottom: none; }
.mm-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.92rem;
}
.mm-table th {
    text-align: left;
    font-size: 0.74rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: #8A4A28;
    background: #FDF2EB;
    padding: 0.55rem 0.65rem;
    border-bottom: 1.5px solid #E6C4AE;
}
.mm-table td {
    padding: 0.75rem 0.65rem;
    border-bottom: 1px solid #F3E8DF;
    vertical-align: top;
    color: #3D2E27;
}
.mm-owner {
    font-weight: 600;
    color: #1E4D38;
    background: #EAF5EE;
    padding: 0.18rem 0.55rem;
    border-radius: 6px;
    display: inline-block;
    white-space: nowrap;
    font-size: 0.84rem;
}
.mm-no-owner {
    font-weight: 600;
    color: #A83E14;
    background: #FCE6D8;
    padding: 0.18rem 0.55rem;
    border-radius: 6px;
    display: inline-block;
    white-space: nowrap;
    font-size: 0.84rem;
}
.mm-due { color: #785F51; white-space: nowrap; font-size: 0.88rem; }
.mm-meta {
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.78rem;
    font-weight: 600;
    color: #7C4A07;
    background: #FEF3D9;
    border: 1px solid #EDD39B;
    padding: 0.3rem 0.7rem;
    border-radius: 999px;
    display: inline-block;
}
.mm-accent-bar {
    height: 7px;
    border-radius: 999px;
    background: linear-gradient(90deg, #C85527 0%, #E09132 35%, #529471 70%, #D9E8DE 100%);
    margin: 0.55rem 0 1.4rem 0;
}
</style>
"""
)

# ==========================================================================
# Sample meeting (for instant UI preview without uploading a file)
# ==========================================================================
SAMPLE_MEETING = {
    "title": "Sample: Product sync",
    "transcript": (
        "Priya: Let's ship the pilot without calendar sync so we don't slip another week. "
        "Manual upload covers our first ten users.\n"
        "Rahul: Agreed. I'll fix the upload timeout on large files by Monday.\n"
        "Priya: Great, I'll draft the onboarding emails by Friday. We should also keep "
        "the 200 MB upload limit for now.\n"
        "Alex: Someone still needs to book the demo with the pilot team. Also, who signs "
        "off on pricing, and do pilot users need speaker names?"
    ),
    "summary": (
        "The team agreed to narrow the pilot, fix large uploads before inviting users, "
        "and prepare onboarding emails. Pricing sign-off was raised but not settled."
    ),
    "action_items": (
        "1. Draft the onboarding emails\n"
        "   Owner: Priya\n"
        "   Deadline: Friday\n"
        "2. Fix the upload timeout on large files\n"
        "   Owner: Rahul\n"
        "   Deadline: Monday\n"
        "3. Book the demo with the pilot team\n"
        "   Owner: Not specified\n"
        "   Deadline: Not specified"
    ),
    "key_decisions": (
        "1. Ship the pilot without calendar sync.\n"
        "2. Keep the 200 MB upload limit for now."
    ),
    "open_questions": (
        "1. Who signs off on pricing?\n"
        "2. Do pilot users need speaker names?"
    ),
}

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


def parse_action_items(raw: str) -> list[dict]:
    """Parse numbered action items produced by core/extractor.py into rows."""
    cleaned = sanitize_content(raw)
    if not cleaned or cleaned.lower().startswith("no action items"):
        return []

    rows = []
    # Matches blocks like:
    # 1. Task text
    #    Owner: Priya
    #    Deadline: Friday
    pattern = re.compile(
        r"^\s*\d+\.\s*(.+?)\n\s*Owner:\s*(.+?)\n\s*Deadline:\s*(.+?)(?=\n\s*\d+\.|\Z)",
        re.MULTILINE | re.DOTALL,
    )
    for m in pattern.finditer(cleaned):
        rows.append(
            {
                "task": m.group(1).strip(),
                "owner": m.group(2).strip(),
                "due": m.group(3).strip(),
            }
        )
    return rows


def parse_numbered_list(raw: str, empty_prefix: str) -> list[str]:
    """Parse numbered lines into clean list items."""
    cleaned = sanitize_content(raw)
    if not cleaned or cleaned.lower().startswith(empty_prefix):
        return []
    items = []
    for line in cleaned.splitlines():
        line = line.strip()
        if not line:
            continue
        line = re.sub(r"^(\d+\.|[-*])\s*", "", line)
        if line:
            items.append(line)
    return items


def escape_html(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def render_action_items_table(raw: str):
    """Render Action items as a crisp Owner | Task | Due editorial table."""
    rows = parse_action_items(raw)
    if not rows:
        cleaned = sanitize_content(raw)
        content = escape_html(cleaned) if cleaned and not cleaned.lower().startswith("no action items") else "No action items found."
        st.html(
            f'<div class="mm-panel coral">'
            f'<div class="mm-section-head coral">Action items</div>'
            f'<div style="color:#5E4B41;font-size:0.92rem;">{content}</div>'
            f'</div>'
        )
        return

    body_html = []
    for r in rows:
        owner = r["owner"]
        is_missing = owner.lower() in ("not specified", "none", "unassigned", "")
        owner_cls = "mm-no-owner" if is_missing else "mm-owner"
        owner_label = "No owner" if is_missing else owner
        due = "Not set" if r["due"].lower() in ("not specified", "none", "") else r["due"]
        body_html.append(
            f"<tr>"
            f'<td><span class="{owner_cls}">{escape_html(owner_label)}</span></td>'
            f"<td>{escape_html(r['task'])}</td>"
            f'<td class="mm-due">{escape_html(due)}</td>'
            f"</tr>"
        )

    st.html(
        f"""
        <div class="mm-panel coral">
          <div class="mm-section-head coral">Action items</div>
          <table class="mm-table">
            <thead>
              <tr>
                <th style="width:22%;">Owner</th>
                <th>Task</th>
                <th style="width:18%;">Due</th>
              </tr>
            </thead>
            <tbody>{"".join(body_html)}</tbody>
          </table>
        </div>
        """
    )


def render_editorial_list(title: str, raw: str, empty_prefix: str, empty_label: str, accent: str = "sage"):
    items = parse_numbered_list(raw, empty_prefix)
    if not items:
        inner = f'<div style="color:#785F51;font-size:0.9rem;">{escape_html(empty_label)}</div>'
    else:
        inner = "".join(f'<div class="mm-item-row">{escape_html(item)}</div>' for item in items)
    st.html(
        f'<div class="mm-panel {accent}">'
        f'<div class="mm-section-head {accent}">{escape_html(title)}</div>'
        f'{inner}'
        f'</div>'
    )


# ==========================================================================
# Session state
# ==========================================================================
DEFAULTS = {
    "processed": False,
    "is_sample": False,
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


def load_sample():
    reset_state()
    st.session_state.update(
        {
            "processed": True,
            "is_sample": True,
            "title": SAMPLE_MEETING["title"],
            "transcript": SAMPLE_MEETING["transcript"],
            "summary": SAMPLE_MEETING["summary"],
            "action_items": SAMPLE_MEETING["action_items"],
            "key_decisions": SAMPLE_MEETING["key_decisions"],
            "open_questions": SAMPLE_MEETING["open_questions"],
            "rag_chain": None,
            "chat_history": [
                ("user", "Why was calendar sync dropped?"),
                ("assistant", "It would have delayed the pilot, and manual upload covers the first users."),
            ],
        }
    )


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
                "is_sample": False,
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
                "or any YouTube downloader), then upload the file directly.",
                icon=":material/warning:",
            )
        # ADDED: friendly message for free-tier quota (429) errors from Groq / Gemini
        elif any(kw in err for kw in ["429", "rate_limit_exceeded", "RESOURCE_EXHAUSTED", "rate-limited"]):
            st.error(
                "A free-tier API quota was reached (Groq Whisper or Gemini embeddings).\n\n"
                "Finished transcript chunks and embeddings are cached, so pressing **Analyze recording** "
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
# Top navigation bar
# ==========================================================================
nav_left, nav_right = st.columns([5, 1.4], vertical_alignment="center")
with nav_left:
    st.markdown('<div class="mm-brand"><span class="mm-brand-dot"></span>MinuteMind</div>', unsafe_allow_html=True)
with nav_right:
    if st.session_state.processed:
        st.button(
            "New recording",
            type="secondary",
            width="stretch",
            on_click=reset_state,
        )
    else:
        st.button(
            "Open sample meeting",
            type="secondary",
            width="stretch",
            on_click=load_sample,
        )
st.html('<div style="border-bottom:1.5px solid #E2C6AE; margin: -0.4rem 0 1.4rem 0;"></div>')

# ==========================================================================
# View 1 — Landing / Upload
# ==========================================================================
if not st.session_state.processed:
    left_col, right_col = st.columns([2.2, 1], gap="large")

    with left_col:
        st.html(
            """
            <div class="mm-hero-banner">
              <span class="mm-hero-tag">Meeting Intelligence</span>
              <h1 class="mm-hero">Who agreed to do what,<br>and when they said it.</h1>
              <p class="mm-subtitle">
                Drop in a meeting recording. You get decisions, action items with owners,
                open questions, and a transcript you can question.
              </p>
            </div>
            """
        )

        source_value = None
        source_id = None

        with st.container(border=True):
            uploaded = st.file_uploader(
                "Drop audio or video here",
                type=["mp3", "wav", "m4a", "mp4", "mov", "mkv"],
                help="MP3, WAV, M4A, MP4, MOV, MKV · up to 200 MB",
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
                disabled=not source_value,
            )

        # YouTube Cloud IP blocking makes direct URL downloads too unreliable on cloud hosts,
        # so we exclusively use the file upload method and instruct the user.
        st.caption(
            "Have a YouTube link? Download it with [yt-dlp](https://github.com/yt-dlp/yt-dlp), then upload the file."
        )

        if run_clicked and source_value:
            reset_state()  # always start from a clean slate before loading the new source
            st.session_state.last_source_id = source_id
            if run_pipeline(source_value):
                st.rerun()

    with right_col:
        st.html(
            """
            <div class="mm-step-card">
              <div class="mm-section-head">What happens to your file</div>
              <div class="mm-step-row">
                <span class="mm-step-num s1">1</span>
                <span>Audio is extracted</span>
              </div>
              <div class="mm-step-row">
                <span class="mm-step-num s2">2</span>
                <span>Speech is transcribed in chunks; progress is cached</span>
              </div>
              <div class="mm-step-row">
                <span class="mm-step-num s3">3</span>
                <span>Decisions, actions and open questions are pulled out</span>
              </div>
              <div class="mm-step-row">
                <span class="mm-step-num s4">4</span>
                <span>The transcript is indexed for questions</span>
              </div>
            </div>
            """
        )

# ==========================================================================
# View 2 — Meeting Brief + Ask the Recording
# ==========================================================================
else:
    title_col, meta_col = st.columns([4, 1], vertical_alignment="bottom")
    with title_col:
        st.header(sanitize_content(st.session_state.title))
    with meta_col:
        word_count = len(sanitize_content(st.session_state.transcript).split())
        read_min = max(1, round(word_count / 180))
        st.markdown(
            f'<div style="text-align:right;"><span class="mm-meta">{word_count:,} words · ~{read_min} min read</span></div>',
            unsafe_allow_html=True,
        )

    st.html('<div class="mm-accent-bar"></div>')

    brief_col, chat_col = st.columns([2.05, 1], gap="large")

    # ---- Left: Action items, Decisions, Still open, Summary, Transcript ----
    with brief_col:
        render_action_items_table(st.session_state.action_items)

        dec_col, open_col = st.columns(2, gap="medium")
        with dec_col:
            render_editorial_list(
                "Decisions",
                st.session_state.key_decisions,
                "no key decisions",
                "No key decisions found.",
                accent="sage",
            )
        with open_col:
            render_editorial_list(
                "Still open",
                st.session_state.open_questions,
                "no open questions",
                "No open questions found.",
                accent="amber",
            )

        with st.container(border=True):
            st.markdown('<div class="mm-section-head coral">Summary</div>', unsafe_allow_html=True)
            st.markdown(sanitize_content(st.session_state.summary))

        st.space("small")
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
                height=260,
                disabled=True,
                label_visibility="collapsed",
            )

    # ---- Right: Ask the recording ----
    with chat_col:
        with st.container(border=True):
            st.markdown('<div class="mm-section-head">Ask the recording</div>', unsafe_allow_html=True)

            if st.session_state.chat_history:
                for role, msg in st.session_state.chat_history:
                    if role == "user":
                        st.markdown(f"**{msg}**")
                    else:
                        st.markdown(sanitize_content(msg))
                        st.divider()
            else:
                st.caption("Ask anything about this meeting — answers come strictly from the transcript.")

            with st.form("ask_form", clear_on_submit=True, border=False):
                q_col, btn_col = st.columns([3.2, 1], vertical_alignment="bottom")
                with q_col:
                    question = st.text_input(
                        "Your question",
                        placeholder="What did we commit to?",
                    )
                with btn_col:
                    submitted = st.form_submit_button("Ask", type="primary", width="stretch")

            if submitted and question.strip():
                q_clean = question.strip()
                if st.session_state.get("is_sample") or st.session_state.rag_chain is None:
                    answer = "This is a preview meeting. Click **New recording** at the top right and upload a real file to ask live questions."
                else:
                    with st.spinner("Searching transcript…"):
                        try:
                            answer = ask_questions(st.session_state.rag_chain, q_clean)
                        except Exception as e:
                            answer = f"Couldn't answer that — {e}"
                st.session_state.chat_history.append(("user", q_clean))
                st.session_state.chat_history.append(("assistant", answer))
                st.rerun()

            if st.session_state.chat_history:
                if st.button("Clear chat", type="secondary", width="stretch"):
                    st.session_state.chat_history = []
                    st.rerun()
