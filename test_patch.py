import urllib.request
_orig = urllib.request.Request
class MyRequest(_orig):
    def __init__(self, *args, **kwargs):
        headers = kwargs.get('headers', {})
        headers['User-Agent'] = 'magicpin-ai-judge/1.0'
        kwargs['headers'] = headers
        super().__init__(*args, **kwargs)
urllib.request.Request = MyRequest

# Below the line...
from urllib import request as urlrequest
req = urlrequest.Request("https://api.groq.com")
print(req.headers)
