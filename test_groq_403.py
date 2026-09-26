import os
import json
from urllib import request, error
from dotenv import load_dotenv

load_dotenv(override=True)
api_key = os.environ.get("GROQ_API_KEY")

def test_req(model, add_user_agent):
    print(f"Testing model={model}, User-Agent={add_user_agent}")
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    if add_user_agent:
        headers["User-Agent"] = "magicpin-ai-judge/1.0"
        
    req = request.Request(
        "https://api.groq.com/openai/v1/chat/completions",
        data=json.dumps({"model": model, "messages": [{"role": "user", "content": "hi"}], "max_tokens": 10}).encode("utf-8"),
        headers=headers
    )
    try:
        resp = request.urlopen(req)
        print("SUCCESS:", resp.read().decode())
    except error.HTTPError as e:
        print("FAIL HTTP:", e.code, e.read().decode())
    except Exception as e:
        print("FAIL EXC:", e)

test_req("llama-3.1-70b-versatile", False)
test_req("llama-3.3-70b-versatile", False)
test_req("llama-3.3-70b-versatile", True)
