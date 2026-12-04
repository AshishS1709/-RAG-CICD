import json
import logging
import os
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel

from app.captioning import caption_image
from app.embeddings import embed
from app.ingest import extract_pdf
from app.llm import generate_answer, get_groq_api_key, list_groq_models
from app.metrics import metrics
from app.query import query_rag
from app.vector_store import VectorStore

logger = logging.getLogger(__name__)

app = FastAPI(title="Multimodal RAG System")
store = VectorStore()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],   # for local testing
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def prometheus_metrics_middleware(request: Request, call_next):
    path = request.url.path
    if path.startswith("/images/"):
        path = "/images/{image_name}"
    metrics.inc_in_flight(1)
    start = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    finally:
        metrics.inc_in_flight(-1)
        if path != "/metrics":
            metrics.record_http(request.method, path, status_code, time.perf_counter() - start)

class IngestRequest(BaseModel):
    pdf_paths: list[str]

class QueryRequest(BaseModel):
    question: str
    pdf_filter: str | None = None
    top_k: int = 10
    api_key: str | None = None
    model: str | None = None


@app.get("/")
def serve_frontend():
    """Serve the web frontend when present, otherwise return backend service metadata"""
    frontend_path = Path(__file__).resolve().parent.parent / "frontend" / "index.html"
    if not frontend_path.exists():
        return {"service": "multimodel-backend", "status": "running", "docs": "/docs"}
    return FileResponse(str(frontend_path))

@app.post("/ingest")
def ingest_pdf(req: IngestRequest):
    """Ingest PDFs into the vector store"""
    print(f"\n Starting ingestion of {len(req.pdf_paths)} PDF(s)...")
    
    all_records = []
    
    for pdf_path in req.pdf_paths:
        try:
            records = extract_pdf(pdf_path)
            all_records.extend(records)
        except (OSError, RuntimeError, ValueError) as e:
            return {"error": f"Failed to process {pdf_path}: {e!s}"}

    texts = []
    metas = []

    print(f"\n Processing {len(all_records)} chunks...")

    for r in all_records:
        if not r or not r.get("text"):
            continue

        combined_text = f"""
PDF: {r.get('pdf_name')}
Section: {r.get('section')}
Title: {r.get('title', '')}

{r.get('text')}
"""

        texts.append(combined_text)

        metas.append({
            "type": "text",
            "pdf_name": r.get("pdf_name"),
            "section": r.get("section"),
            "subsection": r.get("subsection"),
            "title": r.get("title"),
            "page": r.get("page"),
            "text": r.get("text"),
            "images": r.get("images", [])
        })

        # IMAGE CHUNKS
        for img_id in r.get("images", []):
            caption = caption_image(f"data/images/{img_id}")
            texts.append(caption)
            metas.append({
                "type": "image",
                "image_id": img_id,
                "pdf_name": r.get("pdf_name"),
                "page": r.get("page"),
                "text": caption
            })

    if not texts:
        return {"error": "No valid content extracted from PDFs"}

    print(f"\n Generating embeddings for {len(texts)} items...")
    
    #  SINGLE CALL - Let embed() handle everything
    vectors = embed(texts, batch_size=32)  #  Smaller batch for CPU
    
    print(f"Generated embeddings with shape: {vectors.shape}")
    
    store.add(vectors, metas)
    store.save()
    return {
        "status": "success",
        "pdfs_processed": len(req.pdf_paths),
        "chunks_indexed": len(metas),
        "message": "Ingestion complete"
    }

@app.post("/query")
def query(req: QueryRequest):
    """
    Query the RAG system
    """
    print(f"\n Query: {req.question}")
    
    t_ret = time.perf_counter()
    try:
        result = query_rag(
            req.question,
            pdf_filter=req.pdf_filter or None,
            top_k=req.top_k,
        )
    except (RuntimeError, ValueError, OSError) as e:
        retrieval_s = time.perf_counter() - t_ret
        metrics.record_query("retrieval_error", retrieval_s, None, 0, 0)
        return {"error": f"Retrieval failed: {e!s}"}
    retrieval_s = time.perf_counter() - t_ret

    if "error" in result:
        metrics.record_query("no_index", retrieval_s, None, 0, 0)
        return result

    print(f" Found {len(result['context'])} relevant chunks")
    print(f" Retrieved {len(result['images'])} images")

    sources = [
        {
            "title": c.get("title"),
            "section": c.get("section"),
            "subsection": c.get("subsection"),
            "page": c.get("page"),
            "pdf_name": c.get("pdf_name"),
            "context_type": c.get("context_type"),
            "text": c.get("text"),
        }
        for c in result["context"]
    ]

    if not get_groq_api_key(req.api_key):
        metrics.record_query("missing_api_key", retrieval_s, None, len(sources), len(result["images"]))
        return {
            "answer": None,
            "error_code": "MISSING_API_KEY",
            "error": "GROQ_API_KEY is not configured. Add it to .env or enter a session key in Settings to generate LLM answers. Showing retrieved sources and images.",
            "images": result["images"],
            "source_pdf": result.get("source_pdf"),
            "num_sources": len(result["context"]),
            "sources": sources,
        }

    t_llm = time.perf_counter()
    try:
        answer = generate_answer(
            result["context"],
            req.question,
            api_key=req.api_key,
            model=req.model,
        )
        llm_s = time.perf_counter() - t_llm
    except (RuntimeError, ValueError, OSError) as e:
        llm_s = time.perf_counter() - t_llm
        metrics.record_query("llm_error", retrieval_s, llm_s, len(sources), len(result["images"]))
        return {
            "answer": None,
            "error_code": "LLM_ERROR",
            "error": str(e),
            "images": result["images"],
            "source_pdf": result.get("source_pdf"),
            "num_sources": len(result["context"]),
            "sources": sources,
        }

    metrics.record_query("success", retrieval_s, llm_s, len(sources), len(result["images"]))
    return {
        "answer": answer,
        "images": result["images"],
        "source_pdf": result.get("source_pdf"),
        "num_sources": len(result["context"]),
        "sources": sources,
    }

@app.get("/images/{image_name}")
def get_image(image_name: str):
    safe_name = os.path.basename(image_name)
    image_path = os.path.join("data", "images", safe_name)
    if not os.path.exists(image_path):
        raise HTTPException(status_code=404, detail="Image not found")
    return FileResponse(image_path)

@app.get("/metrics")
def prometheus_metrics():
    """Prometheus scrape endpoint for Grafana monitoring"""
    if store.exists() and metrics.vector_store_entries == 0:
        try:
            local_store = VectorStore()
            local_store.load()
            metrics.set_vector_store_entries(len(local_store.metadata))
        except (OSError, RuntimeError, ValueError) as exc:
            logger.debug("Could not inspect vector store for /metrics: %s", exc)
    return PlainTextResponse(
        metrics.export_prometheus(),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )


@app.get("/health")
def health():
    """Health check endpoint"""
    store_exists = store.exists()
    return {
        "status": "healthy",
        "vector_store_initialized": store_exists,
        "groq_configured": bool(get_groq_api_key()),
    }

@app.get("/models")
def models():
    """Return available Groq chat models"""
    return {"models": list_groq_models()}


@app.get("/stats")
def stats():
    """Return index statistics and available PDFs for the UI"""
    store_exists = store.exists()
    pdf_counts: dict[str, int] = {}
    text_chunks = 0
    image_chunks = 0
    total_entries = 0

    if store_exists:
        local_store = VectorStore()
        local_store.load()
        total_entries = len(local_store.metadata)
        metrics.set_vector_store_entries(total_entries)
        for m in local_store.metadata:
            if not isinstance(m, dict):
                continue
            pdf = m.get("pdf_name") or "Unknown"
            pdf_counts[pdf] = pdf_counts.get(pdf, 0) + 1
            if m.get("type") == "image":
                image_chunks += 1
            else:
                text_chunks += 1

    data_dir = Path("data")
    available_pdfs = sorted([p.name for p in data_dir.glob("*.pdf")]) if data_dir.exists() else []
    images_dir = data_dir / "images"
    extracted_images = len(list(images_dir.glob("*"))) if images_dir.exists() else 0

    return {
        "vector_store_initialized": store_exists,
        "groq_configured": bool(get_groq_api_key()),
        "total_vectors": total_entries,
        "text_chunks": text_chunks,
        "image_chunks": image_chunks,
        "extracted_images": extracted_images,
        "indexed_pdfs": [
            {"name": name, "chunks": count}
            for name, count in sorted(pdf_counts.items())
        ],
        "available_pdfs": available_pdfs,
    }
    
@app.get("/chunks")
def get_all_chunks():
    """Return all extracted chunks for inspection"""
    path = "data/chunks/raw_chunks.json"

    if not os.path.exists(path):
        return {"error": "No chunks found. Run /ingest first."}

    try:
        with open(path, encoding="utf8") as f:
            chunks = json.load(f)
        return {
            "total_chunks": len(chunks),
            "chunks": chunks
        }
    except (OSError, json.JSONDecodeError, ValueError) as e:
        return {"error": f"Failed to read chunks: {e!s}"}


'''@app.get("/debug/search/{query}")
def debug_search(query: str):
    """Debug endpoint to see what's being retrieved"""
    from app.embeddings import embed_query
    from app.vector_store import VectorStore
    
    store = VectorStore()
    store.load()
    
    q_vec = embed_query(query)
    results = store.search(q_vec, k=15)
    
    output = []
    for i, r in enumerate(results):
        if r.get("type") == "text":
            output.append({
                "rank": i + 1,
                "section": r.get("section"),
                "title": r.get("title"),
                "page": r.get("page"),
                "text_preview": r.get("text", "")[:150] + "...",
                "has_images": len(r.get("images", [])) > 0
            })
    
    return {"query": query, "results": output}'''