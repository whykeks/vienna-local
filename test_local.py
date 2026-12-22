import io, unittest
from pathlib import Path
from PIL import Image
from vienna import taxonomy, analyze, ranked

class TestVienna(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = taxonomy(Path("full.xml"))

    def test_exact_taxonomy_and_aux(self):
        self.assertEqual(len(self.t), 1955)
        codes = {x["code"]:x for x in self.t}
        self.assertEqual(codes["1.1.1"]["level"], "section")
        self.assertTrue(codes["1.1.2"]["auxiliary"])
        self.assertEqual(codes["1.1.2"]["parent"], "1.1")
        self.assertIn("1.1.1", codes["1.1.2"]["applies_to"])

    def test_multilabel_and_valid_image(self):
        b=io.BytesIO()
        Image.new("RGBA",(40,30),(255,0,0,100)).save(b,"PNG")
        def predict(image, level, top):
            self.assertEqual(image.mode,"RGB")
            self.assertEqual((level,top), ("section",2))
            return ranked(self.t[2:4], [.2,.7], 2)
        out=analyze(b.getvalue(),"section",2,predict)
        self.assertEqual(len(out["classes"]),2)
        self.assertEqual(out["classes"][0]["score"],.7)
        self.assertEqual([x["rank"] for x in out["classes"]],[1,2])

    def test_invalid_images_have_no_prediction(self):
        with self.assertRaises(ValueError):
            analyze(b"invalid","section",5,lambda *args: self.fail())
