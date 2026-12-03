import datetime
import hashlib
import json
import os
import threading
import time

import requests
from dotenv import load_dotenv
from groq import Groq

load_dotenv()
CACHE_DIR = "data/llm_cache"
USAGE_FILE = "data/llm_usage.json"
NVIDIA_URL = "https://integrate.api.nvidia.com/v1/chat/completions"
NVIDIA_KEY = os.environ["NVIDIA_API_KEY"]
groq = Groq(api_key=os.environ["GROQ_API_KEY"])

# free-tier limits; NVIDIA publishes none, 40 rpm is the commonly reported cap
LIMITS = {
    "nvidia": {"rpm": int(os.environ.get("NVIDIA_RPM", 20)), "rpd": 10**9, "tpm": 10**9, "tpd": 10**9},
    "groq": {"rpm": 30, "rpd": 1000, "tpm": 8000, "tpd": int(os.environ.get("GROQ_TPD", 200_000))},
}
recent = {"nvidia": [], "groq": []}
lock = threading.Lock()


class QuotaExhausted(Exception):
    pass


def load_usage(provider):
    usage = json.load(open(USAGE_FILE)) if os.path.exists(USAGE_FILE) else {}
    today = usage.setdefault(str(datetime.date.today()), {})
    return usage, today.setdefault(provider, {"requests": 0, "tokens": 0})


def wait_for_slot(provider, expected_tokens):
    limits = LIMITS[provider]
    while True:
        with lock:
            _, today = load_usage(provider)
            if today["requests"] >= limits["rpd"] or today["tokens"] + expected_tokens > limits["tpd"]:
                raise QuotaExhausted(f"{provider} daily limit reached: {today}")
            now = time.time()
            recent[provider] = [(t, n) for t, n in recent[provider] if now - t < 60]
            used = sum(n for _, n in recent[provider])
            if len(recent[provider]) < limits["rpm"] and used + expected_tokens <= limits["tpm"]:
                recent[provider].append((now, expected_tokens))
                return
        time.sleep(1)


def record(provider, tokens):
    with lock:
        usage, today = load_usage(provider)
        today["requests"] += 1
        today["tokens"] += tokens
        os.makedirs("data", exist_ok=True)
        json.dump(usage, open(USAGE_FILE, "w"), indent=1)


def with_retries(send):
    for attempt in range(5):
        try:
            return send()
        except Exception as e:
            text = str(e).lower()
            retry = any(word in text for word in ["429", "rate", "timed out", "502", "503", "504", "connection"])
            if attempt == 4 or not retry:
                raise
            time.sleep(30 * (attempt + 1))


def cache_path(model, request):
    text = json.dumps({"model": model, "request": request}, sort_keys=True)
    return f"{CACHE_DIR}/{hashlib.sha256(text.encode()).hexdigest()}.json"


def save(path, model, request, response):
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(path, "w") as f:
        json.dump({"model": model, "request": request, "response": response}, f)


def post_nvidia(body):
    r = requests.post(NVIDIA_URL, headers={"Authorization": f"Bearer {NVIDIA_KEY}"}, json=body, timeout=300)
    r.raise_for_status()
    return r.json()


def call_nvidia(model, messages, tools=None, max_tokens=2000):
    request = {"messages": messages, "tools": tools, "max_tokens": max_tokens}
    path = cache_path(model, request)
    if os.path.exists(path):
        return json.load(open(path))["response"]

    wait_for_slot("nvidia", 0)
    body = {"model": model, "messages": messages, "temperature": 0, "max_tokens": max_tokens}
    if tools:
        body["tools"] = tools
    response = with_retries(lambda: post_nvidia(body))
    record("nvidia", response.get("usage", {}).get("total_tokens", 0))
    save(path, model, request, response)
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


if __name__ == "__main__":
    messages = [{"role": "user", "content": "Reply with one word: ready"}]
    for attempt in range(2):
        start = time.time()
        reply = call_nvidia("mistralai/mistral-large-4-1t-a52b", messages)
        print("nvidia:", repr(reply["choices"][0]["message"]["content"]), f"{time.time() - start:.2f}s")
    print(json.load(open(USAGE_FILE)))
