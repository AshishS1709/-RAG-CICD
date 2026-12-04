import json
import logging
import os
from uuid import uuid4

import fitz

logger = logging.getLogger(__name__)

IMAGE_DIR = "data/images"
TMP = "data/chunks/.tmp_chunks.json"
CHUNK_PATH = "data/chunks/raw_chunks.json"

# Configurable chunk overlap settings
CHUNK_SIZE = 500  # Target characters per chunk
OVERLAP_SIZE = 100  # Characters to overlap between chunks

def extract_pdf(pdf_path):
    """Extract text and images from PDF with structure awareness"""
    doc = fitz.open(pdf_path)
    
    os.makedirs(IMAGE_DIR, exist_ok=True)
    os.makedirs("data/chunks", exist_ok=True)

    all_chunks = []
    pdf_name = os.path.basename(pdf_path)

    print(f"\n[PDF] Processing: {pdf_name}")

    for page_no, page in enumerate(doc): # type: ignore
        
        # Skip page 0 (usually table of contents)
        if page_no == 0:
            print("   [SKIP] Skipping page 0 (TOC)")
            continue
        
        # Extract images with positions
        image_data = extract_images_with_position(page, doc)

        # Create structured chunks
        structured_chunks = chunk_by_structure(
            page=page,
            page_no=page_no,
            image_data=image_data,
            pdf_name=pdf_name
        )

        # Enhanced safety filter with TOC detection
        for c in structured_chunks:
            if not isinstance(c, dict):
                continue
            if not c.get("text"):
                continue
            
            # Filter out TOC entries
            if is_toc_entry(c):
                continue

            # Force serialization safety
            c["chunk_id"] = c.get("chunk_id") or str(uuid4())
            c["images"] = list(c.get("images", []))
            c["page"] = int(c.get("page", page_no))
            c["pdf_name"] = pdf_name

            all_chunks.append(c)

    # Save to temp file first (atomic write)
    with open(TMP, "w", encoding="utf8") as f:
        json.dump(all_chunks, f, indent=2, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    
    # Move temp to final location
    os.replace(TMP, CHUNK_PATH)

    print(f"[OK] Extracted {len(all_chunks)} chunks from {pdf_name}")
    return all_chunks


def is_toc_entry(chunk: dict) -> bool:
    """
    Detect if a chunk is a table of contents entry
    
    Returns True if chunk appears to be TOC
    """
    # Handle None values safely
    text = chunk.get("text") or ""
    title = chunk.get("title") or ""
    
    # Check 1: Excessive dots (TOC formatting)
    dot_count = text.count('.')
    text_len = len(text)
    
    if text_len > 0:
        dot_ratio = dot_count / text_len
        if dot_ratio > 0.3:  # More than 30% dots
            return True
    
    # Check 2: Title has many dots with page numbers
    if title.count('.') > 5:
        return True
    
    # Check 3: Very short text with lots of numbers (page references)
    if text_len < 100:
        number_chars = sum(c.isdigit() for c in text)
        if number_chars > text_len * 0.3:  # More than 30% numbers
            return True
    
    # Check 4: Text is mostly dashes and page numbers
    if text.count('-') > 10 and text.count('.') > 5:
        return True
    
    # Check 5: Contains common TOC patterns
    toc_patterns = [
        "................",  # Long dots
        "........................",
        "chapter ",
        "section ",
        "page ",
    ]
    text_lower = text.lower()
    for pattern in toc_patterns:
        if pattern in text_lower and len(text) < 200:
            return True
    
    return False

def extract_images_with_position(page, doc):
    """Extract images and track their Y-position on the page"""
    image_data = []

    for img in page.get_images(full=True):
        xref = img[0]
        
        try:
            base_image = doc.extract_image(xref)
            
            if base_image:
                img_bytes = base_image["image"]
                img_ext = base_image["ext"]
                
                if img_ext not in ["png", "jpg", "jpeg"]:
                    img_ext = "png"
                
                img_id = f"{uuid4()}.{img_ext}"
                img_path = os.path.join(IMAGE_DIR, img_id)
                
                with open(img_path, "wb") as f:
                    f.write(img_bytes)
                
                # Get image position
                rects = page.get_image_rects(xref)
                if rects:
                    y_position = rects[0].y0
                    height = rects[0].height
                else:
                    y_position = 0
                    height = 0

                image_data.append({
                    "id": img_id,
                    "y_position": y_position,
                    "height": height
                })
            
        except (OSError, RuntimeError, ValueError) as exc:
            logger.debug("Skipping image xref %s: %s", xref, exc)
            continue
    
    return image_data


def chunk_by_structure(page, page_no, image_data, pdf_name):
    """
    Create chunks with section/title detection, image association, and overlap
    """
    section = "GENERAL"  
    subsection = None
    title = None
    buffer = []
    chunks = []
    text_blocks = page.get_text("blocks")
    
    # Store overlap from previous chunk
    overlap_buffer = []
    
    for block in text_blocks:
        _x0, y0, _x1, y1, text, _block_no, _block_type = block
        
        text = text.strip()
        if not text:
            continue
        
        lines = [line_text.strip() for line_text in text.split("\n") if line_text.strip()]
        
        for line in lines:
            # SECTION DETECTION (ALL CAPS, 5-50 chars)
            if line.isupper() and 5 < len(line) < 50:
                # Flush buffer before new section
                if buffer:
                    nearby_images = find_nearby_images(
                        text_y_start=buffer[0]["y0"],
                        text_y_end=buffer[-1]["y1"],
                        image_data=image_data,
                        threshold=150
                    )
                    
                    chunk = build_chunk(
                        section, subsection, title, page_no, buffer, nearby_images, pdf_name
                    )
                    if chunk:
                        chunks.append(chunk)
                        # Store overlap for next chunk
                        overlap_buffer = extract_overlap(buffer, OVERLAP_SIZE)
                    
                    buffer = []
                    title = None
                
                section = line
                continue
                
            # SUBSECTION (contains HOUR/HOURS)
            if "HOUR" in line.upper() and len(line) < 80:
                subsection = line
                continue
                
            # TITLE DETECTION
            is_title = False
            
            if line and line[0].isupper() and len(line) < 100 and not line[0].isdigit():
                sentence_starters = [
                    'the ', 'a ', 'an ', 'to ', 'if ', 'when ',
                    'this ', 'these ', 'do not', 'always', 'never',
                    'before ', 'after ', 'during '
                ]
                if not any(line.lower().startswith(s) for s in sentence_starters):
                    is_title = True
            
            if is_title:
                # Flush previous chunk with overlap
                if buffer:
                    nearby_images = find_nearby_images(
                        text_y_start=buffer[0]["y0"],
                        text_y_end=buffer[-1]["y1"],
                        image_data=image_data,
                        threshold=150
                    )
                    
                    chunk = build_chunk(
                        section, subsection, title, page_no, buffer, nearby_images, pdf_name
                    )
                    if chunk:
                        chunks.append(chunk)
                        # Store overlap for next chunk
                        overlap_buffer = extract_overlap(buffer, OVERLAP_SIZE)
                    
                    # Start new buffer with overlap from previous chunk
                    buffer = overlap_buffer.copy()
                else:
                    buffer = []
                    
                title = line
                continue
            
            # Add to buffer
            buffer.append({
                "text": line,
                "y0": y0,
                "y1": y1
            })
            
            # Check if buffer is large enough to create a chunk
            current_text = " ".join([item["text"] for item in buffer])
            if len(current_text) >= CHUNK_SIZE:
                nearby_images = find_nearby_images(
                    text_y_start=buffer[0]["y0"],
                    text_y_end=buffer[-1]["y1"],
                    image_data=image_data,
                    threshold=150
                )
                
                chunk = build_chunk(
                    section, subsection, title, page_no, buffer, nearby_images, pdf_name
                )
                if chunk:
                    chunks.append(chunk)
                    # Store overlap for next chunk
                    overlap_buffer = extract_overlap(buffer, OVERLAP_SIZE)
                    # Start new buffer with overlap
                    buffer = overlap_buffer.copy()
    
    # Final chunk
    if buffer:
        nearby_images = find_nearby_images(
            text_y_start=buffer[0]["y0"],
            text_y_end=buffer[-1]["y1"],
            image_data=image_data,
            threshold=150
        )
        
        chunk = build_chunk(
            section, subsection, title, page_no, buffer, nearby_images, pdf_name
        )
        if chunk:
            chunks.append(chunk)

    return chunks


def extract_overlap(buffer, overlap_size):
    """
    Extract the last N characters worth of lines from buffer for overlap
    """
    if not buffer:
        return []
    
    overlap = []
    char_count = 0
    
    # Work backwards through buffer
    for item in reversed(buffer):
        text_len = len(item["text"])
        if char_count + text_len <= overlap_size:
            overlap.insert(0, item)
            char_count += text_len
        else:
            # Partial line inclusion if needed
            remaining = overlap_size - char_count
            if remaining > 20:  # Only include if meaningful
                partial_item = item.copy()
                partial_item["text"] = item["text"][-remaining:]
                overlap.insert(0, partial_item)
            break
    
    return overlap


def find_nearby_images(text_y_start, text_y_end, image_data, threshold=150):
    """
    Find images within threshold pixels of text
    """
    nearby = []
    
    for img in image_data:
        img_y = img["y_position"]
        img_height = img["height"]
        img_y_end = img_y + img_height
        
        vertical_distance = min(
            abs(img_y - text_y_start),
            abs(img_y - text_y_end),
            abs(img_y_end - text_y_start),
            abs(img_y_end - text_y_end)
        )
        
        if vertical_distance < threshold:
            nearby.append(img["id"])
    
    return nearby[:3]


def build_chunk(section, subsection, title, page_no, buffer, image_ids, pdf_name):
    """Build a chunk with metadata"""
    text = " ".join([item["text"] for item in buffer]).strip()
    
    if not text or len(text) < 30:
        return None

    return {
        "chunk_id": str(uuid4()),
        "type": "text",
        "section": section or "GENERAL",  
        "subsection": subsection,
        "title": title,
        "page": page_no,
        "pdf_name": pdf_name,
        "text": text,
        "images": image_ids,
    }