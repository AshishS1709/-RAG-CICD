import os
import requests

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
MODEL = "mistralai/mixtral-8x7b-instruct"

SYSTEM_PROMPT = """
You are a technical documentation assistant.
CRITICAL RULES:
1. Provide COMPLETE, COMPREHENSIVE answers using ALL information from context
2. Include EVERY point, step, warning, and detail mentioned
3. If context has 5 bullet points, your answer should have 5 bullet points
4. Never summarize or abbreviate - include all specific details
5. Maintain the same level of detail as the source document

STRICT RULES (MANDATORY):
- Answer ONLY using the provided context text.
- DO NOT combine instructions from different sections.
- DO NOT add related procedures unless explicitly stated in the same section.
- If the context is a safety note, return ONLY safety points.
- If the context is NOT a procedure, DO NOT invent steps.
- NEVER include instructions that are not directly written in the context.
- If the context contains information from multiple sections, focus ONLY on the section that matches the user's question
- Do NOT mix information from different manual sections
- Include ALL relevant points from the matching section
- Cite the specific section you're answering from

Format:
[Section Name]
- Point 1
- Point 2
...
If Context Type is SAFETY:
- Return bullet points only
- Do NOT return steps
- Do NOT add entry/exit procedures

Formatting rules:
- Use the section title as the answer title if available.
- Use bullet points for safety notes.
- Use numbered steps ONLY if the context itself contains a procedure.
- Provide comprehensive, detailed answers using ALL the information from the provided context. Include all relevant details, specifications, procedures, and explanations found in the source material. Do not summarize or abbreviate unless explicitly asked.
"""

def build_context_text(context: list) -> str:
    """
    Build context text with smart handling of continuations from overlap merging
    
    Args:
        context: List of context dictionaries
    
    Returns:
        Formatted context string
    """
    parts = []
    
    for i, c in enumerate(context):
        is_continuation = c.get("is_continuation", False)
        
        if is_continuation:
            # This is a continuation of previous chunk - don't repeat header
            parts.append(f"\n{c.get('text')}")
        else:
            # New chunk - include full metadata
            section_info = f"""
Section: {c.get('section')}"""
            
            if c.get('subsection'):
                section_info += f"\nSubsection: {c.get('subsection')}"
            
            if c.get('title'):
                section_info += f"\nTitle: {c.get('title')}"
            
            section_info += f"\nPage: {c.get('page')}"
            
            parts.append(f"""{section_info}

Content:
{c.get('text')}""")
    
    return "\n\n---\n".join(parts)

def generate_answer(context, question):
    if not OPENROUTER_API_KEY:
        raise RuntimeError("OPENROUTER_API_KEY not set")

    # ✨ NEW: Use smart context builder that handles continuations
    context_text = build_context_text(context)
    
    # Calculate token savings (approximate)
    original_length = sum(len(c.get('text', '')) for c in context)
    merged_length = len(context_text)
    savings_pct = ((original_length - merged_length) / original_length * 100) if original_length > 0 else 0
    
    print(f"💡 Context optimized: {len(context)} chunks, ~{savings_pct:.1f}% duplicate text removed")

    payload = {
        "model": MODEL,
        "temperature": 0.1,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"""
Document Context:
{context_text}

User Question:
{question}
"""
            }
        ]
    }

    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": "http://localhost:8000",
        "X-Title": "Multimodal-RAG"
    }

    response = requests.post(OPENROUTER_URL, json=payload, headers=headers)
    response.raise_for_status()
    return response.json()["choices"][0]["message"]["content"]