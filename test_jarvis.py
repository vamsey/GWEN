import json
import unittest
import threading
from unittest.mock import patch
from jarvis_tools import media, router
import planner
from brain import Brain


class Integration(unittest.TestCase):
    def test_media(self):
        for command, action in [("pause Spotify","pause"),("next track","next"),
                                ("previous song","previous"),("resume music","play"),
                                ("what's playing","status"),("spotify volume to 30","set")]:
            task=router.route(command,{"media_control":True,"app_volume":True})
            self.assertEqual(task[0][1]["action"],action)
        self.assertFalse(router.route("open notepad",{"media_control":True}))

    def test_verified_pause(self):
        before=media.Session("Spotify","Example","Artist","playing")
        after=media.Session("Spotify","Example","Artist","paused")
        with patch.object(media,"available",return_value=True), \
             patch.object(media,"sessions",side_effect=[[before],[after]]), \
             patch.object(media,"_command",return_value=True):
            self.assertTrue(media.control("pause","spotify")[0])

    def test_shortcut(self):
        with patch.object(planner.worker,"ask",side_effect=AssertionError):
            steps=planner.propose("Open Notepad and then list apps",threading.Event())
            self.assertEqual(steps,["open notepad","list apps"])
        self.assertIsNone(planner.direct_plan("Open Chrome and delete files"))

    @patch.dict("os.environ", GWEN_PROVIDER="groq",GROQ_API_KEY="test")
    @patch("requests.post")
    def test_chat(self,post):
        response=post.return_value.__enter__.return_value
        response.iter_lines.return_value=["data: "+json.dumps({"choices":[{"delta":{"content":word}}]})
                                          for word in ("Hello"," Gwen")]+["data: [DONE]"]
        fragments=[]
        self.assertEqual(Brain().answer("Hi",fragments.append),("Hello Gwen",""))
        self.assertEqual(fragments,["Hello"," Gwen"])


if __name__=="__main__":
    unittest.main()
