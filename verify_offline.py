"""Only run local test fixtures. Block non-loopback DNS, sockets and HTTP in this interpreter."""
import os
import sys
import unittest


def offline(event,args):
    if event in ("socket.connect","socket.sendto","socket.getaddrinfo","socket.gethostbyname"):
        host = args[1][0] if event.startswith(("socket.connect","socket.sendto")) else args[0]
        if host not in ("localhost","127.0.0.1","::1",None):
            raise PermissionError("External sockets disabled in offline tests")


if __name__ == "__main__":
    os.environ["QT_QPA_PLATFORM"]="offscreen"
    os.environ["GWEN_PROVIDER"]="local"
    for key in ("GWEN_API_KEY","GROQ_API_KEY","OPENROUTER_API_KEY","DEEPSEEK_API_KEY"):
        os.environ.pop(key,None)
    sys.addaudithook(offline)
    import requests
    from unittest.mock import patch
    from jarvis_tools import cloud
    fixtures = dict(cloud.PROVIDERS,local=("Offline","mock","https://offline.invalid",None))
    with (patch.object(requests.sessions.Session,"request",side_effect=PermissionError("Offline test")),
          patch.object(cloud,"PROVIDERS",fixtures)):
        suite = unittest.defaultTestLoader.discover(".",pattern="test_*.py")
        result = unittest.TextTestRunner().run(suite)
    raise SystemExit(not result.wasSuccessful())
