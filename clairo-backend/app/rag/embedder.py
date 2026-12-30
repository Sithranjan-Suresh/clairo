"""Text embeddings from ChromaDB's ONNX build of all-MiniLM-L6-v2 (384 dimensions).

Not sentence-transformers: that pulls in PyTorch, which holds 300-500 MB just
from being imported and got the API killed on a 512 MB server.
"""
import os
from functools import cached_property

from chromadb.utils.embedding_functions.onnx_mini_lm_l6_v2 import ONNXMiniLM_L6_V2


class _Embedder(ONNXMiniLM_L6_V2):
    # Kept beside the index, not in ~/.cache, so the copy downloaded while building
    # is still there at runtime. Otherwise the first search downloads 80 MB.
    DOWNLOAD_PATH = os.path.abspath(os.environ.get("EMBED_MODEL_PATH", "embedding_model"))

    @cached_property
    def model(self):
        options = self.ort.SessionOptions()
        options.log_severity_level = 3
        # The arena keeps its largest-ever allocation forever, which a small server can't spare.
        options.enable_cpu_mem_arena = False
        options.enable_mem_pattern = False
        return self.ort.InferenceSession(
            os.path.join(self.DOWNLOAD_PATH, self.EXTRACTED_FOLDER_NAME, "model.onnx"),
            providers=["CPUExecutionProvider"],
            sess_options=options,
        )


_embedder = None


def get_embedding_function():
    # One shared instance. Chroma's DefaultEmbeddingFunction builds a new one, and
    # so reloads the model from disk, on every call.
    global _embedder
    if _embedder is None:
        _embedder = _Embedder()
    return _embedder


def get_embeddings(texts: list[str]) -> list[list[float]]:
    """Batch version, used when building the index."""
    return [vector.tolist() for vector in get_embedding_function()(texts)]


def get_embedding(text: str) -> list[float]:
    return get_embeddings([text])[0]
