import gc  # Garbage collection
import logging
import os

import numpy as np
import torch
from PIL import Image
from sentence_transformers import SentenceTransformer
from tqdm import tqdm
from transformers import CLIPModel, CLIPProcessor, PreTrainedModel

logger = logging.getLogger(__name__)

# Compatibility shim for NomicBertModel on transformers >= 5.0 where get_extended_attention_mask was removed.
if not hasattr(PreTrainedModel, "get_extended_attention_mask"):
    def _get_extended_attention_mask(self, attention_mask, input_shape, device=None, dtype=None):
        if dtype is None:
            dtype = self.dtype if hasattr(self, "dtype") else torch.float32
        if attention_mask.dim() == 3:
            extended = attention_mask[:, None, :, :]
        elif attention_mask.dim() == 2:
            extended = attention_mask[:, None, None, :]
        else:
            raise ValueError(f"Wrong shape for attention_mask ({attention_mask.shape})")
        extended = extended.to(dtype=dtype)
        return (1.0 - extended) * torch.finfo(dtype).min

    PreTrainedModel.get_extended_attention_mask = _get_extended_attention_mask

# Initialize model (can be skipped in CI/unit tests via RAG_SKIP_MODEL_LOAD=1)
if os.getenv("RAG_SKIP_MODEL_LOAD") == "1":
    model = None
    clip_model = None
    clip_processor = None
else:
    print("Loading Nomic Embed model...")
    model = SentenceTransformer(
        "nomic-ai/nomic-embed-text-v1.5",
        trust_remote_code=True,
        device="cpu"  
    )

    model.eval()
    print(f"[OK] Model loaded on {model.device}")

    clip_model = CLIPModel.from_pretrained(
        "openai/clip-vit-base-patch32",
        revision="3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268",
    )
    clip_processor = CLIPProcessor.from_pretrained(
        "openai/clip-vit-base-patch32",
        revision="3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268",
    )


def embed(texts: list[str], batch_size=16):  #  Smaller batch for low RAM
    """
    Memory-efficient embedding generation
    
    Args:
        texts: List of texts to embed
        batch_size: Small batches to avoid OOM (16 is safe for 8GB RAM)
    
    Returns:
        numpy array of embeddings [N, 768]
    """
    if not texts:
        return np.array([])
    
    # Truncate very long texts to avoid memory issues
    MAX_LENGTH = 2000  # characters
    truncated_texts = [text[:MAX_LENGTH] if len(text) > MAX_LENGTH else text for text in texts]
    
    all_embeddings = []
    total_batches = (len(truncated_texts) + batch_size - 1) // batch_size
    
    print(f" Embedding {len(truncated_texts)} texts in {total_batches} batches (batch_size={batch_size})...")
    
    with tqdm(total=len(truncated_texts), desc="Embedding", unit="text", ncols=100) as pbar:
        for i in range(0, len(truncated_texts), batch_size):
            batch = truncated_texts[i:i+batch_size]
            
            try:
                # Add task prefix
                prefixed_batch = [f"search_document: {text}" for text in batch]
                
                # Encode batch
                with torch.no_grad():
                    batch_embeddings = model.encode(
                        prefixed_batch,
                        convert_to_numpy=True,
                        normalize_embeddings=True,
                        show_progress_bar=False,
                        batch_size=batch_size  # Respect batch size
                    )
                
                all_embeddings.append(batch_embeddings)
                pbar.update(len(batch))
                
                # Free memory after each batch
                del prefixed_batch
                torch.cuda.empty_cache() if torch.cuda.is_available() else None
                gc.collect()
                
            except RuntimeError as e:
                if "out of memory" in str(e) or "not enough memory" in str(e):
                    print(f"\n  Memory error at batch {i//batch_size + 1}. Skipping...")
                    # Create zero embeddings as fallback
                    batch_embeddings = np.zeros((len(batch), 768))
                    all_embeddings.append(batch_embeddings)
                    pbar.update(len(batch))
                else:
                    raise
    
    embeddings = np.vstack(all_embeddings)
    print(f" Generated {len(embeddings)} embeddings (dim={embeddings.shape[1]})")
    
    return embeddings


def embed_query(query: str):
    """Generate query embedding"""
    # Truncate long queries
    query = query[:500]
    prefixed_query = f"search_query: {query}"
    
    with torch.no_grad():
        embedding = model.encode(
            [prefixed_query],
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=False
        )
    
    return embedding


def get_relevant_images(question: str, image_paths: list, top_k=2):
    """Use CLIP to find most relevant images"""
    if not image_paths:
        return []
    
    #  Limit images to avoid memory issues
    image_paths = image_paths[:20]  # Max 20 images
    
    images = []
    valid_paths = []
    
    for img_path in image_paths:
        full_path = f"data/images/{img_path}"
        if os.path.exists(full_path):
            try:
                img = Image.open(full_path).convert("RGB")
                #  Resize large images
                if img.size[0] > 512 or img.size[1] > 512:
                    img.thumbnail((512, 512))
                images.append(img)
                valid_paths.append(img_path)
            except (OSError, ValueError) as exc:
                logger.debug("Skipping unreadable image %s: %s", img_path, exc)
                continue
    
    if not images:
        return []
    
    try:
        inputs = clip_processor(
            text=[question],
            images=images,
            return_tensors="pt", # type: ignore
            padding=True # type: ignore
        )
        
        with torch.no_grad():
            outputs = clip_model(**inputs)
            logits = outputs.logits_per_text
            probs = logits.softmax(dim=1)[0]
        
        top_k = min(top_k, len(valid_paths))
        top_indices = probs.argsort(descending=True)[:top_k]
        
        return [valid_paths[i] for i in top_indices]
        
    except (RuntimeError, ValueError, OSError) as e:
        print(f"  CLIP error: {e}")
        return valid_paths[:top_k]