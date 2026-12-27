import time
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import integrations as i
import tool_bridge


class Integrations(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(patch.object(i,"DATA",Path(temp.name)))
        self.addCleanup(tool_bridge.registry.cache_clear)
        self.reload()

    def reload(self):
        tool_bridge.registry.cache_clear()
        self.box=tool_bridge.registry()
        self.assertIsNotNone(self.box)

    def ask(self,text,yes=True):
        return i.run(i.route(text,self.box),self.box,lambda _:yes,Mock(),threading.Event(),Mock())

    def test_memory(self):
        self.ask("remember that my project is PlacementSheet")
        self.assertNotIn(b"PlacementSheet",(i.DATA/"facts.dpapi").read_bytes())
        self.reload()
        self.assertIn("PlacementSheet",self.ask("recall project"))
        self.assertEqual("Cancelled.",self.ask("forget project",False))
        self.ask("forget project")
        self.assertNotIn("PlacementSheet",self.ask("list memories"))

    def test_routine(self):
        for steps in i.routines().values():i.checked_steps(steps)
        self.assertIn("Use up to",self.ask("save routine risky as run powershell"))
        self.assertIn("Saved",self.ask("save routine focus as open notepad then timer 25"))
        self.reload()
        with patch.object(i.planner.desktop,"execute",return_value="Failed.") as execute:
            self.assertEqual("Cancelled.",self.ask("activate focus",False))
            execute.assert_not_called()
            self.assertIn("Stopped",self.ask("activate focus"))
            execute.assert_called_once()

    def test_routes(self):
        for cmd in ("pause spotify","resume spotify","set spotify volume to 40","open chrome"):
            self.assertIsNone(i.route(cmd,self.box))
        self.assertEqual("chrome_tabs",i.route("list tabs",self.box)[0])
        self.assertEqual("workout",i.route("shuffle my workout playlist",self.box)[1]["query"])
        self.assertFalse(i.EXTRA & {s["name"] for s in tool_bridge.schemas("list memories")})

    def test_playlist_match_before_playback(self):
        client=Mock()
        client.find.return_value={"name":"S","uri":"spotify:playlist:1"}
        args={"query":"nonexistentxyz987","kind":"playlist"}
        self.assertEqual("No matching Spotify item.",i.playback(client,args))
        client._player.assert_not_called()
        client.find.return_value["name"]="Evening Workout Mix"
        args["query"]="work"
        self.assertEqual("No matching Spotify item.",i.playback(client,args))
        client._player.assert_not_called()
        args["query"]="workout"
        client.state.return_value={"is_playing":True,"context":client.find.return_value}
        with patch.object(i.time,"sleep"):
            self.assertIn("Playing Evening Workout Mix",i.playback(client,args))
        client._player.assert_called_once()

    def test_spotify(self):
        from jarvis import spotify
        (i.DATA/"spotify.id").write_text("a"*32)
        spotify.save_token(dict(access_token="fake",refresh_token="private"),spotify.token_path())
        self.assertNotIn(b"private",spotify.token_path().read_bytes())
        client=spotify.client(self.box.cfg)
        self.assertTrue(client.connected())
        with patch.object(spotify,"client",return_value=Mock()) as factory,patch.object(i.time,"sleep"):
            mock=factory.return_value
            mock.find.return_value={"uri":"spotify:playlist:1","name":"Workout"}
            mock.state.return_value={"is_playing":True,"context":{"uri":"spotify:playlist:2"}}
            self.assertIn("couldn't verify",self.ask("play my workout playlist"))
            mock.state.return_value["context"]["uri"]="spotify:playlist:1"
            self.assertIn("Playing Workout",self.ask("play my workout playlist"))
            self.assertEqual("Cancelled.",self.ask("like this song",False))

    def test_bridge(self):
        from jarvis import chrome_bridge as c
        from websockets.sync.client import connect
        from websockets.exceptions import InvalidStatus
        bridge=c.Bridge(0).start()
        self.addCleanup(bridge.stop)
        url=f"ws://127.0.0.1:{bridge._server.socket.getsockname()[1]}/chrome"
        with self.assertRaises(InvalidStatus) as error:
            connect(url,origin="https://example.org")
        self.assertEqual(error.exception.response.status_code,403)
        with connect(url,origin="chrome-extension://"+c.EXTENSION_ID),patch.object(c,"get",return_value=bridge):
            deadline=time.monotonic()+2
            while not bridge.connected and time.monotonic()<deadline:
                time.sleep(.01)
            self.assertTrue(bridge.connected)
            self.assertIn("connected",self.ask("chrome status"))
            self.assertEqual("Cancelled.",self.ask("close tab",False))
            with patch.object(bridge,"call",return_value=[{"title":"Example","url":"https://example.org"}]):
                self.assertIn("Example",self.ask("list tabs"))
