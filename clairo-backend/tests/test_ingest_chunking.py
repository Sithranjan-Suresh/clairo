from app.rag.ingest import split_text


def test_split_text_empty():
    assert split_text("") == []
    assert split_text("   \n\n  ") == []


def test_split_text_keeps_sentences_whole():
    text = "First sentence is short. " * 40  # well over chunk_size
    chunks = split_text(text, chunk_size=200, overlap=20)

    assert len(chunks) > 1
    for chunk in chunks:
        # Every chunk should end on a sentence boundary, not mid-word.
        assert chunk.strip().endswith(".")
        assert len(chunk) <= 200 + 20 + 1  # allow for the carried-over tail


def test_split_text_overlap_carries_context_across_chunks():
    sentence = "Prior authorization is required for this procedure. "
    text = (sentence * 30).strip()
    chunks = split_text(text, chunk_size=150, overlap=50)

    assert len(chunks) >= 2
    # The tail of one chunk should reappear at the start of the next,
    # so a criterion split across the boundary still appears intact somewhere.
    assert chunks[0][-20:].strip() in chunks[1]


def test_split_text_breaks_up_oversized_sentences_without_losing_text():
    # Tables and bullet lists often have no full stops at all.
    words = [f"word{i}" for i in range(400)]
    chunks = split_text("Short one. " + " ".join(words) + ".", chunk_size=100, overlap=20)
    assert all(len(c) <= 100 for c in chunks)
    seen = {w.rstrip(".") for c in chunks for w in c.split()}
    assert set(words) <= seen


def test_split_text_handles_one_unbroken_string():
    chunks = split_text("x" * 1000 + ".", chunk_size=100, overlap=10)
    assert all(len(c) <= 100 for c in chunks) and sum(map(len, chunks)) >= 1001


def test_overlap_starts_on_a_word_boundary():
    words = {f"criterion{i}" for i in range(400)}
    text = " ".join(f"criterion{i}." if i % 9 == 0 else f"criterion{i}" for i in range(400))
    for chunk in split_text(text):
        assert chunk.split()[0].rstrip(".") in words


def test_table_of_contents_dot_leaders_are_dropped():
    text = "Knee arthroscopy ........................ 12 Knee replacement . . . . . . . 15"
    assert split_text(text) == ["Knee arthroscopy 12 Knee replacement 15"]
