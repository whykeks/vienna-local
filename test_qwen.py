import base64, json, unittest
from pathlib import Path
from PIL import Image
from qwen import Qwen, QWEN_MODEL
from vienna import taxonomy

class TestQwen(unittest.TestCase):
    def test_selects_division_then_multiple_verified_sections(self):
        sent=[]
        def ask(payload):
            sent.append(payload)
            available=payload["format"]["properties"]["codes"]["items"]["enum"]
            self.assertEqual(payload["model"],QWEN_MODEL)
            self.assertTrue(base64.b64decode(payload["messages"][-1]["images"][0]).startswith(b"\xff\xd8"))
            if len(sent)==1:
                self.assertIn("1.1",available)
                self.assertNotIn("1.1.1",available)
                return {"message":{"content": json.dumps({"codes":["1.1","99.99"]})}}
            self.assertIn("1.1.1",available)
            self.assertNotIn("1.3.1",available)
            return {"message":{"content": json.dumps({"codes":["01.01.01","1.1.1","1.3.1","1.1.2"]})}}
        matches=Qwen(taxonomy(Path("full.xml")),ask)(Image.new("RGB",(30,30)),"section",5)
        self.assertEqual([(m["code"],m["rank"],m["score"]) for m in matches],[("1.1.1",1,None),("1.1.2",2,None)])
        self.assertEqual(len(sent),2)

    def test_gemma_observations_recover_section_outside_shortlist(self):
        calls=[]
        detail={"object":"metal frame","shape":"circular","colors":"gold",
                "position":"behind the sailor","features":"bolts","interpretation":"porthole"}
        def ask(payload):
            calls.append(payload)
            message=payload["messages"][0]
            self.assertTrue(message["images"])
            if payload["model"]=="gemma4:12b":
                self.assertEqual(payload["keep_alive"],0)
                self.assertIn("details",payload["format"]["properties"])
                return {"message":{"content":json.dumps({"details":[detail]})}}
            self.assertIn("porthole",message["content"])
            available=payload["format"]["properties"]["codes"]["items"]["enum"]
            if len(calls)==2:
                codes=["26.1"]
            else:
                self.assertIn("18.3.21",available)
                self.assertIn("26.1.1",available)
                codes=["18.3.21"]
            return {"message":{"content":json.dumps({"codes":codes})}}
        q=Qwen(taxonomy(Path("full.xml")),ask,review=True)
        result=q.analyze(Image.new("RGB",(30,30)),"section",8)
        self.assertEqual([p["model"] for p in calls],["gemma4:12b",QWEN_MODEL,QWEN_MODEL])
        self.assertEqual([r["code"] for r in result["classes"]],["18.3.21"])
        self.assertEqual(result["details"],[detail])

    def test_empty_legal_result_does_not_invent_codes(self):
        def ask(payload):
            return {"message":{"content": '{"codes":[]}'}}
        q=Qwen(taxonomy(Path("full.xml")),ask)
        self.assertEqual(q(Image.new("RGB",(30,30)),"category",5),[])
