import os

import requests

from app import load_env_file

load_env_file()

# Groq Configuration
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODELS_URL = "https://api.groq.com/openai/v1/models"
MODEL = os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b")
DEFAULT_GROQ_MODELS = [
    "qwen/qwen3.8-27b",
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
    "allam-2-7b",
]


def list_groq_models(override_key: str | None = None) -> list[str]:
    """Fetch active chat-capable models from Groq, falling back to defaults."""
    key = get_groq_api_key(override_key)
    if not key:
        return DEFAULT_GROQ_MODELS
    try:
        res = requests.get(
            GROQ_MODELS_URL,
            headers={"Authorization": f"Bearer {key}"},
            timeout=10,
        )
        if not res.ok:
            return DEFAULT_GROQ_MODELS
        excluded_tokens = ("whisper", "orpheus", "prompt-guard", "safeguard")
        models = [
            m["id"]
            for m in res.json().get("data", [])
            if m.get("active", True)
            and not any(tok in m["id"].lower() for tok in excluded_tokens)
        ]
        # Keep preferred default first if available
        models.sort(key=lambda m: (0 if m == MODEL else 1, m))
        return models or DEFAULT_GROQ_MODELS
    except (requests.RequestException, ValueError, KeyError):
        return DEFAULT_GROQ_MODELS


def get_groq_api_key(override_key: str | None = None) -> str | None:
    """Resolve Groq API key from override, environment, or .env file."""
    if override_key and override_key.strip():
        return override_key.strip()
    load_env_file()
    key = os.getenv("GROQ_API_KEY", "").strip()
    return key or None

SYSTEM_PROMPT = """
You are a technical documentation assistant.

CRITICAL RULES:
1. Provide COMPLETE, COMPREHENSIVE answers using ALL information from the provided context
2. Include EVERY point, step, warning, and detail mentioned
3. If context has 5 bullet points, your answer should have 5 bullet points
4. Never summarize or abbreviate unless explicitly asked
5. Maintain the same level of detail as the source document

If Context Type is SAFETY:
- Return bullet points with all safety warnings
- Include all cautions, dangers, and precautions
- DO NOT add entry/exit procedures unless in context

If Context Type is PROCEDURE:
- Use numbered steps ONLY if the context itself contains numbered steps
- Include all conditions, specifications, and requirements
- Cite section references when provided

Formatting rules:
- Use the section title as the answer title if available
- Be precise, complete, and faithful to the document
- If information is not in the context, say "This information is not available in the provided documentation"
"""

def generate_answer(context, question, api_key: str | None = None, model: str | None = None):
    """
    Generate answer using Groq Chat Completions API
    
    Args:
        context: List of context chunks
        question: User's question
        api_key: Optional per-request Groq API key override
        model: Optional Groq model override
    
    Returns:
        Generated answer text
    """
    resolved_key = get_groq_api_key(api_key)
    if not resolved_key:
        raise RuntimeError("GROQ_API_KEY not set")

    resolved_model = (model or os.getenv("GROQ_MODEL") or MODEL).strip()

    # Build context text
    context_text = "\n\n".join(
        f"""
Section: {c.get('section')}
Subsection: {c.get('subsection') or 'N/A'}
Title: {c.get('title') or 'N/A'}
Page: {c.get('page')}

Content:
{c.get('text')}
"""
        for c in context
    )

    # Groq OpenAI-compatible payload format
    payload = {
        "model": resolved_model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"""
Document Context:
{context_text}

User Question:
{question}

Please provide a comprehensive answer based on the context above.
"""
            }
        ],
        "temperature": 0.1,  # Low temp for factual answers
        "max_tokens": 2500   # Enough for complete answers (and reasoning models)
    }

    headers = {
        "Authorization": f"Bearer {resolved_key}",
        "Content-Type": "application/json"
    }

    try:
        response = requests.post(GROQ_URL, json=payload, headers=headers, timeout=30)
        response.raise_for_status()
        
        data = response.json()
        return data["choices"][0]["message"]["content"]
        
    except requests.exceptions.HTTPError as e:
        # Enhanced error handling
        error_detail = ""
        try:
            error_detail = response.json().get("error", {}).get("message", "")
        except (ValueError, KeyError):
            error_detail = f"HTTP {response.status_code}"
        
        raise RuntimeError(f"Groq API error: {e}. Details: {error_detail}")
    
    except requests.RequestException as e:
        raise RuntimeError(f"Failed to generate answer: {e!s}")