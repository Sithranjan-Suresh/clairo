import re
from uuid import uuid4

from app.rag.loader import load_pdf_text
from app.rag.embedder import get_embeddings
from app.rag import vectorstore


EMBED_BATCH = 32


def ingest_policy(payer: str, file_path: str):

    raw_text = load_pdf_text(file_path)

    chunks = split_text(raw_text)

    for start in range(0, len(chunks), EMBED_BATCH):
        batch = chunks[start:start + EMBED_BATCH]
        vectorstore.collection.add(
            ids=[str(uuid4()) for _ in batch],
            embeddings=get_embeddings(batch),
            documents=batch,
            metadatas=[
                {"payer": payer, "source": file_path, "chunk_index": start + i}
                for i in range(len(batch))
            ],
        )


def _split_long_sentence(sentence: str, chunk_size: int, overlap: int) -> list[str]:
    """Break up text with no sentence punctuation (tables, bullet lists).

    The embedder only reads the first 256 tokens of a chunk, so anything past
    that in an oversized chunk would be unsearchable.
    """
    pieces: list[str] = []
    start = 0
    while start < len(sentence):
        end = start + chunk_size
        if end < len(sentence):
            space = sentence.rfind(" ", start + chunk_size // 2, end)
            end = space if space > 0 else end
        pieces.append(sentence[start:end].strip())
        if end >= len(sentence):
            break
        start = max(end - overlap, start + 1)
        next_space = sentence.find(" ", start, end)   # don't start mid-word
        start = next_space + 1 if next_space > 0 else end
    return pieces


def split_text(text: str, chunk_size: int = 800, overlap: int = 150) -> list[str]:
    """Pack whole sentences into chunks of up to `chunk_size` characters.

    Appeals quote these chunks, so coverage criteria shouldn't be cut
    mid-sentence. The last `overlap` characters of each chunk are repeated at
    the start of the next, so a criterion that crosses a boundary is usually
    complete in one of them.
    """
    text = re.sub(r"(?:\s*\.){4,}", " ", text)   # dot leaders from tables of contents
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []

    sentences = re.split(r"(?<=[.!?])\s+", text)

    chunks: list[str] = []
    current = ""

    for sentence in sentences:
        if not sentence:
            continue
        # A single sentence longer than chunk_size can't be packed whole:
        # flush what we have and split it on word boundaries.
        if len(sentence) > chunk_size:
            if current:
                chunks.append(current.strip())
                current = ""
            chunks.extend(_split_long_sentence(sentence.strip(), chunk_size, overlap))
            continue

        candidate = f"{current} {sentence}".strip() if current else sentence
        if len(candidate) > chunk_size and current:
            chunks.append(current.strip())
            # Carry the tail of the previous chunk forward for context overlap.
            tail = current[-overlap:]
            if len(current) > overlap and not current[-overlap - 1].isspace():
                tail = tail.partition(" ")[2]   # don't start mid-word
            tail = tail.strip()
            current = f"{tail} {sentence}".strip() if tail else sentence
        else:
            current = candidate

    if current:
        chunks.append(current.strip())

    return chunks
