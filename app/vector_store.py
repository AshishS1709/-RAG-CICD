import faiss
import pickle
import os
from typing import List, Dict

INDEX_PATH = "data/index/index.faiss"
META_PATH = "data/index/meta.pkl"

class VectorStore:
    def __init__(self, dim: int = 768):  #  Updated from 384 to 768
        self.dim = dim
        self.index = None
        self.metadata: List[Dict] = []

    def exists(self) -> bool:
        """Check if index exists"""
        return os.path.exists(INDEX_PATH) and os.path.exists(META_PATH)

    def load(self):
        """Load existing index and metadata"""
        if not self.exists():
            raise RuntimeError(
                "FAISS index not found. Please ingest documents first."
            )

        self.index = faiss.read_index(INDEX_PATH)

        with open(META_PATH, "rb") as f:
            self.metadata = pickle.load(f)
        
        print(f" Loaded index with {len(self.metadata)} entries")

    def add(self, vectors, metas: List[Dict]):
        """
        Add vectors and metadata to the store
        Args:
            vectors: numpy array [N, dim]
            metas: list of metadata dicts (MUST include 'text')
        """
        if len(vectors) != len(metas):
            raise ValueError("Vectors and metadata length mismatch")

        # Initialize index if first time
        if self.index is None:
            self.index = faiss.IndexFlatL2(self.dim)
            print(f"[OK] Created new FAISS index with dimension {self.dim}")

        # Validate metadata
        for i, meta in enumerate(metas):
            if "text" not in meta or not meta.get("text", "").strip():
                raise ValueError(
                    f"Metadata item {i} missing required 'text' field"
                )

        self.index.add(vectors) # type: ignore
        self.metadata.extend(metas)
        
        print(f"[OK] Added {len(vectors)} vectors to index")

    def save(self):
        """Save index and metadata to disk"""
        if self.index is None or len(self.metadata) == 0:
            raise RuntimeError("Nothing to save — index is empty")

        os.makedirs("data/index", exist_ok=True)

        faiss.write_index(self.index, INDEX_PATH)

        with open(META_PATH, "wb") as f:
            pickle.dump(self.metadata, f)
        
        print(f" Saved index with {len(self.metadata)} entries")

    def search(self, query_vector, k: int = 5) -> List[Dict]:
        """
        Search for similar vectors
        
        Args:
            query_vector: numpy array [1, dim]
            k: number of results to return
        
        Returns:
            List of metadata dicts
        """
        if self.index is None:
            raise RuntimeError("Vector index not initialized")

        # Search
        distances, ids = self.index.search(query_vector, k) # type: ignore

        results = []
        for idx in ids[0]:
            if idx < len(self.metadata):
                results.append(self.metadata[idx])

        return results