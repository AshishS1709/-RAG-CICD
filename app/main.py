from fastapi import FastAPI
from pydantic import BaseModel
from typing import List
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from app.ingest import extract_pdf
from app.captioning import caption_image
from app.embeddings import embed
from app.vector_store import VectorStore
from app.query import query_rag
from app.llm import generate_answer

app = FastAPI(title="Multimodal RAG System")
store = VectorStore()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],   # for local testing
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class IngestRequest(BaseModel):
    pdf_paths: List[str]

class QueryRequest(BaseModel):
    question: str

@app.post("/ingest")
def ingest_pdf(req: IngestRequest):
    """Ingest PDFs into the vector store"""
    print(f"\n Starting ingestion of {len(req.pdf_paths)} PDF(s)...")
    
    all_records = []
    
    for pdf_path in req.pdf_paths:
        try:
            records = extract_pdf(pdf_path)
            all_records.extend(records)
        except Exception as e:
            return {"error": f"Failed to process {pdf_path}: {str(e)}"}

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
    
    result = query_rag(req.question)

    if "error" in result:
        return result

    print(f" Found {len(result['context'])} relevant chunks")
    print(f" Retrieved {len(result['images'])} images")

    answer = generate_answer(result["context"], req.question)

    return {
        "answer": answer,
        "images": result["images"],
        "source_pdf": result.get("source_pdf"),
        "num_sources": len(result["context"])
    }

@app.get("/images/{image_name}")
def get_image(image_name: str):
    return FileResponse(f"data/images/{image_name}")
@app.get("/health")
def health():
    """Health check endpoint"""
    store_exists = store.exists()
    return {
        "status": "healthy",
        "vector_store_initialized": store_exists
    }
    
@app.get("/chunks")
def get_all_chunks():
    """Return all extracted chunks for inspection"""
    import os
    import json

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
    except Exception as e:
        return {"error": f"Failed to read chunks: {str(e)}"}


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