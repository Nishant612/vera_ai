import urllib.request
import json
import urllib.error
import os
from dotenv import load_dotenv

load_dotenv(override=True)
api_key = os.environ.get("GROQ_API_KEY")

req = urllib.request.Request(
    "https://api.groq.com/openai/v1/chat/completions",
    data=json.dumps({"model": "llama3-70b-8192", "messages": [{"role": "user", "content": "hi"}], "max_tokens": 1500}).encode("utf-8"),
    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json", "User-Agent": "magicpin-ai-judge/1.0"}
)
try:
    urllib.request.urlopen(req)
except urllib.error.HTTPError as e:
    print(e.code, e.read().decode())
