import urllib.request
import json
import os
from dotenv import load_dotenv

load_dotenv(override=True)
api_key = os.environ.get("GROQ_API_KEY")

req = urllib.request.Request(
    "https://api.groq.com/openai/v1/models",
    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json", "User-Agent": "magicpin-ai-judge/1.0"}
)
try:
    resp = urllib.request.urlopen(req)
    data = json.loads(resp.read().decode())
    print([m["id"] for m in data["data"]])
except Exception as e:
    print("Error:", e)
