import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from batch import Batch

class BatchTest(unittest.TestCase):
    def test_saves_each_image_without_a_browser_and_preserves_existing_json(self):
        with tempfile.TemporaryDirectory() as path:
            folder=Path(path)
            sub=folder/"sub"
            sub.mkdir()
            for photo in (folder/"a.jpg",sub/"b.png",sub/"b.jpg",folder/"old.png"):
                photo.write_bytes(b"image")
            (folder/"old.json").write_text("keep")
            started=threading.Event()
            resume=threading.Event()
            def classify(data,level,top):
                self.assertEqual((data,level,top),(b"image","section",8))
                started.set()
                if not resume.wait(3):
                    raise RuntimeError("test timed out")
                return {"classes":[{"code":"18.3.21"}],"details":[]}
            queue=Batch(classify)
            with patch("batch.choose_folder",return_value=folder):
                self.assertTrue(queue.start("section",8))
                self.assertTrue(started.wait(3))
                self.assertFalse(queue.start("section",8))
                self.assertEqual(queue.status()["state"],"running")
                resume.set()
                deadline=time.monotonic()+3
                while queue.status()["state"]=="running" and time.monotonic()<deadline:
                    time.sleep(.01)
            self.assertEqual(queue.status()["state"],"complete")
            self.assertEqual(queue.status()["saved"],3)
            self.assertEqual(queue.status()["skipped"],1)
            self.assertEqual((folder/"old.json").read_text(),"keep")
            for output in (folder/"a.json",sub/"b.png.json",sub/"b.jpg.json"):
                self.assertEqual(json.loads(output.read_text())["classes"][0]["code"],"18.3.21")
