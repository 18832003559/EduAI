import json
import os
import hashlib
from bs4 import BeautifulSoup
import subprocess
import tempfile
import unittest
from collections import Counter
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile

import httpx
from docx import Document
from docx.shared import Mm

from diagnosis import KNOWLEDGE, MATERIAL, VERSIONS, diagnose, meter, validate
from word import paper
from zujuan import question, read

SOURCE = os.getenv("PHYSICSOS_SOURCE")
HERE = Path(__file__).resolve().parent
def image_paths(nodes):
    for node in nodes:
        if node["kind"] == "image":
            yield node["src"]
        yield from image_paths(node.get("children", []))



class Contracts(unittest.TestCase):
    @unittest.skipUnless(SOURCE, "PHYSICSOS_SOURCE required for real files")
    def test_real_batches(self):
        batches = [read(Path(SOURCE)/"tmp"/f"zujuan-{n}.json") for n in (136255,136268,196241)]
        a, b, old = batches
        self.assertEqual([(x["declared"], x["actual"], x["errors"]) for x in batches],
                         [(10,10,[]), (10,10,[]), (40,11,[])])
        self.assertEqual(Counter(r["kind"] for r in a["rows"]),
                         {"single_choice":8,"multiple_choice":1,"blank":1})
        self.assertTrue(all(r["kind"]=="solution" for r in b["rows"]))
        rows = {r["id"]:r for r in a["rows"]+b["rows"]}
        self.assertEqual(len(rows), 20)
        self.assertTrue(all(r["answer_status"]=="needs_review" and r["analysis"]["text"]
                            and r["answer"]["text"] and not r["issues"] for r in rows.values()))
        self.assertTrue(all(r["answer_status"]=="missing" for r in old["rows"]))
        self.assertEqual(rows["37056049"]["choices"], list("ABC"))
        self.assertEqual(sum(n["kind"]=="blank" for n in rows["37069754"]["stem"]), 4)
        sample = rows["37063332"]
        images = list(image_paths(sample["stem"]))
        original = BeautifulSoup(sample["source"]["stemHtml"], "html.parser")
        self.assertEqual(images, [i["src"] for i in original.find_all("img")])
        self.assertEqual(set(images), set(sample["source"]["images"]))
        self.assertEqual((len(images),len(set(images))), (9,7))

    def test_sources(self):
        root=HERE.parent/"vendor"/"physicsos"
        hashes=json.loads((root/"manifest.json").read_text())["sha256"]
        for name,digest in hashes.items():
            self.assertEqual(hashlib.sha256((root/name).read_bytes()).hexdigest(),digest,name)

    def test_missing_lists_and_comment(self):
        row = question(dict(answerAvailable=True, answerHtml="<!-- empty -->", options=None))
        self.assertEqual(row["answer_status"], "missing")
        self.assertIn("answer_flag_mismatch", row["issues"])
        self.assertEqual(row["knowledge"], [])

    def test_lever(self):
        subprocess.run(["node","--experimental-strip-types",str(HERE/"lever.mjs")],check=True)

    def test_gateway(self):
        receipts = {}
        def mock(request):
            payload = json.loads(json.loads(request.content)["messages"][0]["content"])
            ref, item = next(iter(payload["evidence"].items()))
            report = dict(**VERSIONS, findings=[dict(pointId=item["pointId"], evidence=[ref],
                          level="needs_practice", sampleCount=1, confidence="low",
                          observation=item["observation"], action="补做非等时分段运动题")])
            return httpx.Response(200, json={"id":"mock-1","usage":{"prompt_tokens":120,
                "completion_tokens":48},"choices":[{"message":{"content":json.dumps(report)}}]})
        with httpx.Client(transport=httpx.MockTransport(mock),base_url="https://mock.invalid") as client:
            report = diagnose(client,receipts)
            diagnose(client,receipts)
        self.assertEqual(receipts, {"mock-1":{"counts":(120,48),"cost":None}})
        self.assertEqual(report["findings"][0]["level"],"needs_practice")
        with self.assertRaises(ValueError):
            validate(report, {}, KNOWLEDGE)
        with self.assertRaises(ValueError):
            validate(report, MATERIAL, {})
        invalid = {k:dict(v,score=4) for k,v in MATERIAL.items()}
        with self.assertRaises(ValueError):
            validate(report, invalid, KNOWLEDGE)

    def test_timeout(self):
        def timeout(request):
            raise httpx.ReadTimeout("demo timeout", request=request)
        receipts = {}
        with httpx.Client(transport=httpx.MockTransport(timeout),base_url="https://mock.invalid") as client:
            with self.assertRaises(httpx.ReadTimeout):
                diagnose(client,receipts)
        self.assertFalse(receipts)

    def test_cost(self):
        receipts = {}
        reply = dict(id="demo",usage=dict(prompt_tokens=120,completion_tokens=48))
        meter(receipts,reply,("2","5"))
        self.assertEqual(receipts["demo"]["cost"], Decimal("0.00048"))
        reply["usage"]["prompt_tokens"] = 121
        with self.assertRaises(ValueError):
            meter(receipts,reply)

    def test_word(self):
        with tempfile.TemporaryDirectory() as folder:
            for teacher in [True, False]:
                path = Path(folder)/"example.docx"
                paper(path,teacher)
                doc = Document(path)
                section = doc.sections[0]
                for actual, expected in [(section.page_width,210),(section.page_height,297),
                                         (section.left_margin,20),(section.top_margin,20)]:
                    self.assertAlmostEqual(actual.mm,expected,places=1)
                text = "".join(p.text for p in doc.paragraphs)
                self.assertIn("林小满", text)
                self.assertEqual("答案 B" in text,teacher)
                self.assertEqual(len(doc.inline_shapes),1)
                with ZipFile(path) as archive:
                    self.assertIn(b"<m:f>",archive.read("word/document.xml"))
                    self.assertIn(b"PAGE",archive.read("word/footer1.xml"))


if __name__ == "__main__":
    unittest.main()

