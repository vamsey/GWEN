import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import ai_settings as settings
import planner
import planner_worker
from brain import Brain


class Providers(unittest.TestCase):
    def setUp(self):
        folder=self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(settings,"KEY",Path(folder)/"groq.dpapi"))
        self.enterContext(patch.object(settings,"MODE",Path(folder)/"ai-mode"))
        self.enterContext(patch.object(planner,"session_key",None))
        self.enterContext(patch.dict(os.environ,{}))
        self.keys={p:prefix+"example"*5 for p,prefix in
                   [("groq","gsk_"),("openrouter","sk-or-v1-"),("deepseek","sk-")]}
        for name,key in self.keys.items():
            settings.save(key,name)

    def test_openrouter(self):
        with self.assertRaises(ValueError):
            settings.save(self.keys["openrouter"],"deepseek")
        with self.assertRaises(ValueError):
            settings.save(self.keys["deepseek"],"openrouter")
        self.assertEqual(settings.PROVIDERS["openrouter"][1:3],
                         ("deepseek/deepseek-v4.1-flash","https://openrouter.ai/api/v1"))

    def test_retired_provider_stays_offline(self):
        settings.MODE.write_bytes(b"gemini")
        self.assertFalse(settings.restore())
        self.assertEqual(os.environ["GWEN_PROVIDER"],"local")
        self.assertIsNone(planner.session_key)

    def test_restore(self):
        settings.MODE.write_bytes(b"online")
        self.assertTrue(settings.restore())
        self.assertEqual(planner.session_key,self.keys["groq"])
        for name,key in self.keys.items():
            self.assertNotIn(key.encode(),settings.key_path(name).read_bytes())
            settings.activate(True,provider=name)
            settings.activate(False,remember=False)
            self.assertTrue(settings.restore())
            self.assertEqual(os.environ["GWEN_PROVIDER"],name)
            self.assertEqual(planner.session_key,key)
        settings.key_path("deepseek").unlink()
        self.assertFalse(settings.restore())
        self.assertIsNone(planner.session_key)

    @patch("requests.post")
    def test_requests(self,post):
        for name,key in self.keys.items():
            settings.activate(True,provider=name)
            os.environ[name.upper()+"_API_KEY"]=key
            post.reset_mock()
            post.return_value.__enter__.return_value.iter_lines.return_value=[
                'data: {"choices":[{"delta":{"content":"Hello"}}]}','data: [DONE]']
            post.return_value.json.return_value={"choices":[{"message":{"content":"{}"}}]}
            self.assertEqual(Brain().answer("Hi",lambda s:None)[0],"Hello")
            self.assertEqual(planner_worker.complete([{"role":"user","content":"Test"}]),"{}")
            self.assertEqual(post.call_count,2)
            _,model,url,_=settings.PROVIDERS[name]
            for req in post.call_args_list:
                self.assertEqual(req.args[0],url+"/chat/completions")
                self.assertEqual(req.kwargs["json"]["model"],model)
                self.assertEqual(req.kwargs["headers"]["Authorization"],"Bearer "+key)
                self.assertFalse(req.kwargs["allow_redirects"])


if __name__=="__main__":
    unittest.main()
