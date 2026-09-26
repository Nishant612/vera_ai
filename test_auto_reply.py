import json
import urllib.request

def test_auto_reply():
    for i in range(1, 5):
        req = urllib.request.Request(
            "http://127.0.0.1:8082/v1/reply",
            data=json.dumps({
                "conversation_id": "conv_test",
                "merchant_id": "m_001",
                "message": "Thank you for contacting us! Our team will respond shortly."
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"}
        )
        resp = urllib.request.urlopen(req)
        print(f"Turn {i}: {resp.read().decode('utf-8')}")

if __name__ == "__main__":
    test_auto_reply()
