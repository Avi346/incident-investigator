import datetime
import hashlib
import json
import os
import time

from dotenv import load_dotenv
from google import genai
from google.genai import types
from groq import Groq

load_dotenv()
CACHE_DIR = "data/llm_cache"
USAGE_FILE = "data/llm_usage.json"
gemini = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
groq = Groq(api_key=os.environ["GROQ_API_KEY"])

# free-tier limits; Gemini numbers are from the roadmap until checked in AI Studio
LIMITS = {
    "gemini": {"rpm": 10, "rpd": 500, "tpm": 250_000, "tpd": 10**9},
    "groq": {"rpm": 30, "rpd": 1000, "tpm": 8000, "tpd": 200_000},
}
recent = {"gemini": [], "groq": []}


class QuotaExhausted(Exception):
    pass


def load_usage(provider):
    usage = json.load(open(USAGE_FILE)) if os.path.exists(USAGE_FILE) else {}
    today = usage.setdefault(str(datetime.date.today()), {})
    return usage, today.setdefault(provider, {"requests": 0, "tokens": 0})


def wait_for_slot(provider, expected_tokens):
    limits = LIMITS[provider]
    _, today = load_usage(provider)
    if today["requests"] >= limits["rpd"] or today["tokens"] + expected_tokens > limits["tpd"]:
        raise QuotaExhausted(f"{provider} daily limit reached: {today}")
    while True:
        now = time.time()
        recent[provider] = [(t, n) for t, n in recent[provider] if now - t < 60]
        used = sum(n for _, n in recent[provider])
        if len(recent[provider]) < limits["rpm"] and used + expected_tokens <= limits["tpm"]:
            return
        time.sleep(1)


def record(provider, tokens):
    recent[provider].append((time.time(), tokens))
    usage, today = load_usage(provider)
    today["requests"] += 1
    today["tokens"] += tokens
    os.makedirs("data", exist_ok=True)
    json.dump(usage, open(USAGE_FILE, "w"), indent=1)


def with_retries(send):
    for attempt in range(4):
        try:
            return send()
        except Exception as e:
            if attempt == 3 or not ("429" in str(e) or "rate" in str(e).lower()):
                raise
            time.sleep(20 * (attempt + 1))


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

    wait_for_slot("gemini", len(json.dumps(request, default=str)) // 4)
    response = with_retries(lambda: gemini.models.generate_content(model=model, contents=contents, config=config))
    record("gemini", response.usage_metadata.total_token_count or 0)
    save(path, model, request, response.model_dump(mode="json", exclude_none=True))
    return response


def call_groq(model, messages, **options):
    request = {"messages": messages, **options}
    path = cache_path(model, request)
    if os.path.exists(path):
        return json.load(open(path))["response"]

    wait_for_slot("groq", len(json.dumps(request)) // 4 + options.get("max_tokens", 1000))
    response = with_retries(lambda: groq.chat.completions.create(model=model, messages=messages, temperature=0, **options))
    record("groq", response.usage.total_tokens)
    response = response.model_dump(mode="json")
    save(path, model, request, response)
    return response


def save(path, model, request, response):
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(path, "w") as f:
        json.dump({"model": model, "request": request, "response": response}, f)


if __name__ == "__main__":
    contents = [types.Content(role="user", parts=[types.Part(text="Reply with one word: ready")])]
    config = types.GenerateContentConfig(temperature=0)
    print("gemini:", repr(call_gemini("gemini-3.5-flash-lite", contents, config).text))

    reply = call_groq("openai/gpt-oss-120b", [{"role": "user", "content": "Reply with one word: ready"}], max_tokens=200)
    print("groq:", repr(reply["choices"][0]["message"]["content"]), reply["usage"]["total_tokens"], "tokens")
    print(json.load(open(USAGE_FILE)))
