import os

# Avoid downloading 1.2GB HuggingFace models during fast CI integration/E2E runs.
os.environ.setdefault("RAG_SKIP_MODEL_LOAD", "1")
