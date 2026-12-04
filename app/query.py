import re
from app.embeddings import embed_query, get_relevant_images
from app.vector_store import VectorStore

def is_safety_section(text: str) -> bool:
    """Check if text contains safety-related keywords"""
    keywords = [
        "safely", "warning", "caution", "danger", 
        "be aware", "avoid", "breakable", "hazard"
    ]
    return any(k in text.lower() for k in keywords)

def _clean_text(text: str) -> str:
    """Remove doc IDs and extra whitespace"""
    text = re.sub(r"[A-Z]{2,}\d{3,},\d{5,}.*?\d/\d", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()

def find_overlap(text1: str, text2: str, min_overlap=30) -> int:
    """
    Find the length of overlap between end of text1 and start of text2
    Args:
        text1: First text
        text2: Second text
        min_overlap: Minimum character overlap to consider (default 30)    
    Returns:
        Length of overlap in characters, or 0 if no significant overlap found
    """
    # Try different overlap lengths from longest to shortest
    max_check = min(len(text1), len(text2), 200)  # Check up to 200 chars
    for overlap_len in range(max_check, min_overlap - 1, -1):
        if text1[-overlap_len:] == text2[:overlap_len]:
            return overlap_len
    
    return 0

def merge_overlapping_contexts(contexts: list) -> list:
    """
    Merge contexts that have overlapping text to avoid sending duplicate content to LLM
    Args:
        contexts: List of context dictionaries with 'text' field
    Returns:
        List of contexts with overlapping text removed
    """
    if len(contexts) <= 1:
        return contexts
    merged = []
    
    for i, ctx in enumerate(contexts):
        if i == 0:
            # First context - keep as is
            merged.append(ctx)
            continue    
        # Check if current context overlaps with previous one
        prev_text = merged[-1]["text"]
        curr_text = ctx["text"]        
        overlap_len = find_overlap(prev_text, curr_text)
        if overlap_len > 0:
            # Found overlap - remove duplicate portion from current text
            deduplicated_text = curr_text[overlap_len:].strip()
            # Only add if there's meaningful content left after deduplication
            if len(deduplicated_text) > 20:
                ctx_copy = ctx.copy()
                ctx_copy["text"] = deduplicated_text
                ctx_copy["is_continuation"] = True  # Mark as continuation
                merged.append(ctx_copy)
            # else: Skip this chunk as it's mostly duplicate
        else:
            # No overlap - add as is
            merged.append(ctx)
    
    return merged

def query_rag(question: str, pdf_filter: str | None = None, top_k: int = 10):
    """
    Query the RAG system with intelligent title/section matching    
    Args:
        question: User's question
        pdf_filter: Optional PDF filename to restrict retrieval
        top_k: Maximum context chunks to keep
    Returns:
        dict with context, images, and source_pdf
    """
    store = VectorStore()
    if not store.exists():
        return {"error": "Knowledge base not initialized. Please ingest documents first."}
    
    store.load()
    # Generate query embedding
    q_vec = embed_query(question)
    results = store.search(q_vec, k=60 if pdf_filter else 40)  # Get more candidates for better filtering
    # prioritization based on title/section matching
    question_lower = question.lower()
    question_words = set(word for word in question_lower.split() if len(word) > 3)
    exact_matches = []      # Title exactly contains query
    partial_matches = []    # Title contains query words
    other_results = []      # Rest of results

    for r in results:
        if r.get("type") != "text":
            continue
        if pdf_filter and r.get("pdf_name") != pdf_filter:
            continue
        
        title = (r.get("title") or "").lower()
        section = (r.get("section") or "").lower()
        
        # Priority 1: Exact match - title exactly equals query (no extra words)
        title_stripped = title.strip().replace("  ", " ")
        
        # Check if title is EXACTLY the query (or very close)
        if title_stripped == question_lower:
            exact_matches.append((r, 100))  # Perfect match - highest score
            continue
        
        # Check if query is in title (but title has more words)
        if title and question_lower in title:
            # Calculate how much longer the title is
            extra_words = len(title.split()) - len(question_lower.split())
            score = 50 - (extra_words * 5)  # Penalize longer titles
            exact_matches.append((r, score))
            continue
        
        # Priority 2: Partial match - title contains query words
        if title:
            title_words = set(title.split())
            word_overlap = len(question_words & title_words)
            
            if word_overlap >= 2:
                partial_matches.append((r, word_overlap))
            elif word_overlap == 1 and len(question_words) == 1:
                partial_matches.append((r, word_overlap))
            else:
                other_results.append(r)
        else:
            other_results.append(r)

    # Sort exact matches by score (descending)
    exact_matches.sort(key=lambda x: x[1], reverse=True)
    exact_match_chunks = [chunk for chunk, score in exact_matches]

    # Sort partial matches by overlap score (descending)
    partial_matches.sort(key=lambda x: x[1], reverse=True)
    partial_match_chunks = [chunk for chunk, score in partial_matches]

    # Combine in priority order
    prioritized_results = exact_match_chunks + partial_match_chunks + other_results

    
    # Find source PDF from top prioritized result
    source_pdf = None
    for r in prioritized_results:
        if r.get("pdf_name"):
            source_pdf = r.get("pdf_name")
            break
    
    # Build context from top prioritized results
    context = []
    all_images = set()
    page_images = {}

    for r in prioritized_results[:max(1, min(top_k, 15))]:  # Now uses smart-prioritized results
        cleaned = _clean_text(r.get("text", ""))
        if not cleaned:
            continue

        page = r.get("page")
        
        context.append({
            "section": r.get("section"),
            "subsection": r.get("subsection"),
            "title": r.get("title"),
            "page": page,
            "pdf_name": r.get("pdf_name"),
            "text": cleaned,
            "context_type": "safety" if is_safety_section(cleaned) else "procedure"
        })

        for img in r.get("images", []):
            all_images.add(img)
            if page not in page_images:
                page_images[page] = set()
            page_images[page].add(img)

    #  Merge overlapping contexts before sending to LLM
    context = merge_overlapping_contexts(context)
    
    # Debug logging
    print(f"Retrieval stats:")
    print(f"   - Exact title matches: {len(exact_matches)}")
    print(f"   - Partial title matches: {len(partial_match_chunks)}")
    print(f"   - Other results: {len(other_results)}")
    print(f"   - Total candidates: {len(prioritized_results)}")
    print(f"   - Final context chunks: {len(context)} (after deduplication)")
    
    if context:
        print(f"   - Top result: [{context[0].get('title')}] from page {context[0].get('page')}")

    # Prioritize images from first result's page
    priority_page = context[0]["page"] if context else None
    
    if priority_page and priority_page in page_images:
        priority_images = list(page_images[priority_page])
    else:
        priority_images = list(all_images)

    # Use CLIP to select most relevant images
    if priority_images:
        relevant_images = get_relevant_images(
            question=question,
            image_paths=priority_images,
            top_k=min(4, len(priority_images))
        )
    else:
        relevant_images = []

    return {
        "context": context,
        "images": relevant_images,
        "source_pdf": source_pdf
    }