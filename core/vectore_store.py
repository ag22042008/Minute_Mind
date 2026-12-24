import hashlib  # ADDED: to make a unique collection name per meeting
import time     # ADDED: to pause between embedding batches

from langchain_chroma import Chroma
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
# CHANGED: removed unused "os", "Document" and model="mistral-embed"

# directory where we save everything
CHROMA_DIR = "vector_db"

BATCH_SIZE = 20     # ADDED: chunks embedded per batch
PAUSE_SECONDS = 15  # ADDED: keeps us around 80 chunks/minute (free limit is 100)


def embedding_model():
    return GoogleGenerativeAIEmbeddings(model="models/gemini-embedding-001")


# ADDED: same transcript gives the same name, different transcript a different one
def collection_for(transcript: str) -> str:
    return "meeting_" + hashlib.md5(transcript.encode()).hexdigest()[:16]


def build_vector_store(transcript: str) -> Chroma:
    print("Building Vector Store")
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=1500,    # CHANGED: was 500, fewer chunks = fewer requests
        chunk_overlap=200,  # CHANGED: was 50
    )
    chunks = splitter.split_text(transcript)

    # CHANGED: create the store first, instead of Chroma.from_documents()
    vector_store = Chroma(
        collection_name=collection_for(transcript),  # CHANGED: one per meeting
        embedding_function=embedding_model(),
        persist_directory=CHROMA_DIR,
    )

    # ADDED: skip chunks that are already saved (no duplicates, no re-embedding)
    done = set(vector_store.get()["ids"])
    todo = [(str(i), c) for i, c in enumerate(chunks) if str(i) not in done]

    # ADDED: embed in small batches, and retry on the 429 error
    for start in range(0, len(todo), BATCH_SIZE):
        batch = todo[start:start + BATCH_SIZE]
        for attempt in range(5):
            try:
                vector_store.add_texts(
                    texts=[c for _, c in batch],
                    ids=[i for i, _ in batch],
                    metadatas=[{"chunkindex": int(i)} for i, _ in batch],
                )
                break
            except Exception as e:
                if "429" not in str(e) or attempt == 4:
                    raise
                time.sleep(30)
        if start + BATCH_SIZE < len(todo):  # no pause after the last batch
            time.sleep(PAUSE_SECONDS)

    return vector_store


def load_vector_store(transcript: str) -> Chroma:  # CHANGED: needs the transcript
    return Chroma(
        collection_name=collection_for(transcript),  # CHANGED: same name as build
        persist_directory=CHROMA_DIR,
        embedding_function=embedding_model(),
    )


# top k elements as retrieved
def get_retriever(vector_store: Chroma, k: int = 4):
    return vector_store.as_retriever(
        search_type="mmr",
        search_kwargs={"k": k, "fetch_k": 15, "lambda_mult": 0.6},  # CHANGED: was 0.25
    )
