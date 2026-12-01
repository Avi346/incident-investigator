import hashlib
import json
import os

from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()
CACHE_DIR = "data/llm_cache"
gemini = genai.Client(api_key=os.environ["GEMINI_API_KEY"])


def cache_path(model, request):
    text = json.dumps({"model": model, "request": request}, sort_keys=True, default=str)
    return f"{CACHE_DIR}/{hashlib.sha256(text.encode()).hexdigest()}.json"


def call_gemini(model, contents, config):
    request = {"contents": [c.model_dump(exclude_none=True) for c in contents],
               "config": config.model_dump(exclude_none=True)}
    path = cache_path(model, request)
    if os.path.exists(path):
        saved = json.load(open(path))
        return types.GenerateContentResponse.model_validate(saved["response"])

    response = gemini.models.generate_content(model=model, contents=contents, config=config)
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(path, "w") as f:
        json.dump({"model": model, "request": request,
                   "response": response.model_dump(mode="json", exclude_none=True)}, f)
    return response


if __name__ == "__main__":
    import time
    contents = [types.Content(role="user", parts=[types.Part(text="Reply with one word: ready")])]
    config = types.GenerateContentConfig(temperature=0)
    for attempt in range(2):
        start = time.time()
        response = call_gemini("gemini-3.5-flash-lite", contents, config)
        print(repr(response.text), response.usage_metadata.total_token_count, "tokens", f"{time.time() - start:.2f}s")
