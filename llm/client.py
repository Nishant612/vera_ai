import os
import json
from typing import Dict, Any

try:
    from groq import Groq
    
    # SECURITY: Ensure API key is loaded from the environment
    api_key = os.environ.get("GROQ_API_KEY")
    if api_key:
        client = Groq(api_key=api_key)
    else:
        print("[WARNING] GROQ_API_KEY environment variable not set. API calls will fail.")
        client = None
except ImportError:
    print("[WARNING] groq library is not installed. Please run: pip install groq")
    client = None

import time
def call_llm(prompt: str, retries: int = 8) -> Dict[str, Any]:
    """
    Calls the Groq API forcing JSON output with exponential backoff for 429s.
    """
    if not client:
        return _fallback_error("groq library is not installed or API key missing.")
        
    for attempt in range(retries):
        try:
            chat_completion = client.chat.completions.create(
                messages=[
                    {
                        "role": "user",
                        "content": prompt,
                    }
                ],
                model=os.environ.get("GROQ_MODEL", "llama3-70b-8192"),
                temperature=0.0, # Deterministic requirement
                response_format={"type": "json_object"},
            )
            
            # Parse the JSON response
            return json.loads(chat_completion.choices[0].message.content)
        except Exception as e:
            err_str = str(e).lower()
            if "429" in err_str or "rate limit" in err_str:
                if attempt < retries - 1:
                    time.sleep(min(2, 2 ** attempt)) # Cap backoff
                    continue
            print(f"[LLM_CLIENT] API Error: {e}")
            return _fallback_error(f"API Error: {e}")

def format_prompt_for_llm(system_instructions: str, user_payload: str) -> str:
    """
    Combines system rules and user context into a single structured prompt.
    """
    return f"--- SYSTEM INSTRUCTIONS ---\n{system_instructions}\n\n--- CURRENT SCENARIO ---\n{user_payload}"

def _fallback_error(reason: str) -> Dict[str, Any]:
    """Helper to return a safe fallback dict if the LLM call fails."""
    return {
        "body": "Fallback triggered: Unable to generate message.",
        "cta": "none",
        "send_as": "vera",
        "suppression_key": "error_fallback",
        "rationale": reason
    }
