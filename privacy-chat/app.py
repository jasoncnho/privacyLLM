import os
import re
import uuid
import json
from datetime import datetime

SESSION_DIR = "data/sessions"
os.makedirs(SESSION_DIR, exist_ok=True)

# Load environment variables from .env if present
print(f"DEBUG: Current Working Directory is: {os.getcwd()}")
if os.path.exists(".env"):
    print("DEBUG: Found .env file, loading...")
    with open(".env", "r") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, val = line.split("=", 1)
                os.environ[key.strip()] = val.strip()
                print(f"DEBUG: Loaded env var {key.strip()}")
else:
    print("DEBUG: .env file NOT found in current directory")
from typing import Dict, Any, List
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
import requests

# Import Presidio
from presidio_analyzer import AnalyzerEngine
import logging

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

app = FastAPI(title="Privacy Chat MVP")

# Serve static files and templates
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

# Initialize Presidio Analyzer configured to use the small spaCy model
from presidio_analyzer.nlp_engine import NlpEngineProvider

provider = NlpEngineProvider(nlp_configuration={
    "nlp_engine_name": "spacy",
    "models": [{"lang_code": "en", "model_name": "en_core_web_sm"}]
})
nlp_engine = provider.create_engine()
analyzer = AnalyzerEngine(nlp_engine=nlp_engine)

def load_session(session_id: str) -> Dict[str, Any]:
    path = os.path.join(SESSION_DIR, f"{session_id}.json")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {
        "session_id": session_id,
        "title": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "created_at": datetime.now().isoformat(),
        "updated_at": datetime.now().isoformat(),
        "token_map": {},
        "counter": 1,
        "messages": []
    }

def save_session(session_data: Dict[str, Any]):
    session_data["updated_at"] = datetime.now().isoformat()
    path = os.path.join(SESSION_DIR, f"{session_data['session_id']}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(session_data, f, ensure_ascii=False, indent=2)

class ChatRequest(BaseModel):
    session_id: str
    message: str
    sensitive_terms: str
    model: str = "openai/gpt-3.5-turbo"  # default fallback

class TermsRequest(BaseModel):
    terms: str

def get_boundary_pattern(term: str) -> str:
    """
    Constructs a regex pattern to prevent partial replacement collisions.
    If the term starts or ends with an alphanumeric character, we use word boundaries (\b).
    This ensures "cat" is not replaced inside "concatenate", but "@john" can still be replaced.
    """
    escaped_term = re.escape(term)
    prefix = r'\b' if term and term[0].isalnum() else r''
    suffix = r'\b' if term and term[-1].isalnum() else r''
    return f'{prefix}{escaped_term}{suffix}'

def tokenize_message(session_data: dict, message: str, custom_terms: str) -> str:
    """
    Tokenization logic:
    1. Parse and sort custom terms by length descending.
    2. Replace custom terms using regex with word boundaries to prevent partial matches.
    3. Run Presidio to detect standard PII (PERSON, EMAIL_ADDRESS, PHONE_NUMBER).
    4. Maintain whitespace and punctuation.
    """
    token_map = session_data["token_map"]
    
    # Track original to token mappings in this request to reuse tokens for the same entity
    local_value_to_token = {v: k for k, v in token_map.items()}
    
    sanitized_message = message

    # --- 1. Custom Sensitive Terms Tokenization ---
    # Parse terms, filter empty, and sort by length descending to ensure longer terms 
    # are replaced before shorter ones (e.g., "John Doe" before "John")
    terms = [t.strip() for t in re.split(r'[\n,]+', custom_terms) if t.strip()]
    terms = sorted(list(set(terms)), key=len, reverse=True)

    for term in terms:
        if term not in local_value_to_token:
            token_name = f"CLIENT__{session_data['counter']}"
            session_data['counter'] += 1
            local_value_to_token[term] = token_name
            token_map[token_name] = term
            
        token_name = local_value_to_token[term]
        
        # Prevent partial replacement and preserve whitespace using regex
        pattern = get_boundary_pattern(term)
        sanitized_message = re.sub(pattern, token_name, sanitized_message, flags=re.IGNORECASE)

    # --- 2. Presidio PII Tokenization ---
    # Detect PII using Microsoft Presidio
    results = analyzer.analyze(
        text=sanitized_message,
        entities=["PERSON", "EMAIL_ADDRESS", "PHONE_NUMBER"],
        language='en'
    )
    
    # Sort results in reverse order to replace from end to start.
    # This prevents index shifting when replacing substrings.
    results = sorted(results, key=lambda x: x.start, reverse=True)
    
    for result in results:
        entity_value = sanitized_message[result.start:result.end]
        
        # If we already tokenized this exact string, reuse the token
        if entity_value not in local_value_to_token:
            token_name = f"{result.entity_type}__{session_data['counter']}"
            session_data['counter'] += 1
            local_value_to_token[entity_value] = token_name
            token_map[token_name] = entity_value
            
        token_name = local_value_to_token[entity_value]
        
        # Replace the entity in the string
        sanitized_message = sanitized_message[:result.start] + token_name + sanitized_message[result.end:]

    return sanitized_message

def rehydrate_message(session_data: dict, message: str) -> str:
    """
    Rehydration logic:
    Restores original sensitive values from the semantic placeholders.
    Ensures that only tokens existing in the session's token map are replaced.
    """
    token_map = session_data["token_map"]
    
    # Find all potential tokens in the text (e.g., CLIENT__1, PERSON__2)
    # Using regex to find word characters followed by __ and digits
    token_pattern = re.compile(r'\b[A-Z_]+__\d+\b')
    
    def replace_token(match):
        token = match.group(0)
        # Only restore if the token actually exists in the map
        if token in token_map:
            return token_map[token]
        return token
        
    return token_pattern.sub(replace_token, message)

@app.get("/", response_class=HTMLResponse)
async def get_index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})

@app.get("/models", response_class=HTMLResponse)
async def get_models(request: Request):
    return templates.TemplateResponse("models.html", {"request": request})

@app.get("/api/models")
async def api_models():
    """Proxy OpenRouter's public model list to avoid CORS issues from the browser."""
    try:
        resp = requests.get(
            "https://openrouter.ai/api/v1/models",
            timeout=10
        )
        resp.raise_for_status()
        data = resp.json()
        return {"models": data.get("data", [])}
    except Exception as e:
        logger.error(f"Failed to fetch OpenRouter models: {e}")
        return {"models": [], "error": str(e)}

@app.get("/api/terms")
async def api_get_terms():
    """Load sensitive terms from disk."""
    if os.path.exists("sensitive_terms.txt"):
        with open("sensitive_terms.txt", "r", encoding="utf-8") as f:
            return {"terms": f.read()}
    return {"terms": ""}

@app.post("/api/terms")
async def api_save_terms(request: TermsRequest):
    """Save sensitive terms to disk."""
    try:
        with open("sensitive_terms.txt", "w", encoding="utf-8") as f:
            f.write(request.terms)
        return {"status": "success"}
    except Exception as e:
        logger.error(f"Failed to save terms: {e}")
        return {"status": "error", "message": str(e)}

@app.get("/api/chats")
async def api_get_chats():
    chats = []
    if os.path.exists(SESSION_DIR):
        for fname in os.listdir(SESSION_DIR):
            if fname.endswith(".json"):
                with open(os.path.join(SESSION_DIR, fname), "r", encoding="utf-8") as f:
                    try:
                        data = json.load(f)
                        chats.append({
                            "session_id": data.get("session_id"),
                            "title": data.get("title", "Unknown"),
                            "updated_at": data.get("updated_at", "")
                        })
                    except:
                        pass
    chats.sort(key=lambda x: x["updated_at"], reverse=True)
    return {"chats": chats}

@app.get("/api/chats/{session_id}")
async def api_get_chat(session_id: str):
    return load_session(session_id)

@app.delete("/api/chats/{session_id}")
async def api_delete_chat(session_id: str):
    path = os.path.join(SESSION_DIR, f"{session_id}.json")
    if os.path.exists(path):
        os.remove(path)
    return {"status": "success"}

@app.post("/chat")
async def chat(request: ChatRequest):
    session_id = request.session_id
    if not session_id:
        session_id = str(uuid.uuid4())
        
    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        return {"error": "OPENROUTER_API_KEY environment variable not set"}

    session_data = load_session(session_id)

    # 1. Tokenize sensitive data
    sanitized_message = tokenize_message(session_data, request.message, request.sensitive_terms)

    # Add user message to session
    session_data["messages"].append({
        "role": "user",
        "content": request.message,
        "sanitized_message": sanitized_message
    })
    save_session(session_data)

    logger.info(f"--- Debug Info for Session {session_id} ---")
    logger.info(f"Original Message: {request.message}")
    logger.info(f"Sanitized Message: {sanitized_message}")
    logger.info(f"Token Map: {session_data['token_map']}")

    # 2. Call OpenRouter API
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "http://localhost:8000", 
        "X-Title": "Privacy Chat MVP",
    }
    
    selected_model = request.model or "openai/gpt-3.5-turbo"
    logger.info(f"Using model: {selected_model}")

    payload = {
        "model": selected_model,
        "messages": [
            {"role": "system", "content": "You are a helpful assistant. You will receive anonymized text containing placeholders like CLIENT__1 or PERSON__2. Respond naturally, and if you need to refer to those entities, use the exact placeholders provided."},
            {"role": "user", "content": sanitized_message}
        ]
    }

    try:
        response = requests.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers=headers,
            json=payload
        )
        response.raise_for_status()
        response_data = response.json()
        assistant_reply_sanitized = response_data['choices'][0]['message']['content']
        
    except Exception as e:
        return {"error": f"Error calling OpenRouter: {str(e)}", "sanitized_message": sanitized_message}

    # 3. Rehydrate response
    assistant_reply_rehydrated = rehydrate_message(session_data, assistant_reply_sanitized)

    # Add assistant message to session
    session_data["messages"].append({
        "role": "assistant",
        "content": assistant_reply_rehydrated,
        "sanitized_message": sanitized_message,
        "assistant_reply_sanitized": assistant_reply_sanitized
    })
    save_session(session_data)

    logger.info(f"Rehydrated Response: {assistant_reply_rehydrated}")
    logger.info("-------------------------------------------")

    return {
        "session_id": session_id,
        "original_message": request.message,
        "sanitized_message": sanitized_message,
        "assistant_reply_sanitized": assistant_reply_sanitized,
        "assistant_reply_rehydrated": assistant_reply_rehydrated
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
