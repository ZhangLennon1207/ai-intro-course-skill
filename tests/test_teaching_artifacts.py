"""Real artifact smoke checks in isolated directories; no WorkBuddy or network calls."""
from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock
import zipfile
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
ADDONS = ROOT / "addons"
ARTIFACT_DEPS = all(importlib.util.find_spec(name) for name in ("pptx", "docx", "matplotlib", "PIL", "lxml"))


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@unittest.skipUnless(ARTIFACT_DEPS, "Artifact checks require the optional teaching development dependencies")
class TeachingArtifactTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="teaching-artifacts-")
        self.addCleanup(self.temp.cleanup)
        self.stage = Path(self.temp.name)

    def run_script(self, skill, name, *args):
        return subprocess.run([sys.executable, "-X", "utf8", str(ADDONS / skill / "scripts" / name), *map(str, args)],
                              cwd=self.stage, capture_output=True, text=True, encoding="utf-8", timeout=60)

    def write_json(self, name, obj):
        path = self.stage / name
        path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
        return path

    def handout_source(self):
        src = json.loads((ADDONS / "ai-course-handout/assets/sample-handout.json").read_text(encoding="utf-8"))
        for section in src["sections"]:
            section["kp_ids"] = ["U7-01"]
        src["sections"][0]["exercises"][0]["answer"] = "TEACHER_ANSWER_SENTINEL"
        return src

    def test_short_pptx_builds_without_fixed_page_count_or_memory_gate(self):
        from pptx import Presentation
        story = self.write_json("story.json", {"meta": {"course": "Fixture", "mode": "B"}, "coverage": ["Matching"],
            "slides": [{"type": "cover", "title": "Matching evidence"},
                       {"type": "bullets", "title": "Matching checks evidence", "covers": ["Matching"],
                        "points": ["Matching compares declared input and output evidence.", "A matching result does not prove source facts."]},
                       {"type": "end", "title": "Inspect the source before using a claim"}]})
        target = self.stage / "deck.pptx"
        result = self.run_script("ai-course-slides", "build_deck.py", story, target, "--check", "--strict")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        deck = Presentation(target)
        self.assertEqual(len(deck.slides), 3)
        text = "\n".join(shape.text_frame.text for slide in deck.slides for shape in slide.shapes if shape.has_text_frame)
        self.assertIn("Matching checks evidence", text)
        self.assertEqual(deck.core_properties.author, "课程组")

    def test_handout_answer_separation_and_explicit_project_map(self):
        from docx import Document
        source = self.write_json("handout.json", self.handout_source())
        mapping = self.stage / "map.csv"
        mapping.write_text("kp_id,name\nU7-01,Project concept\n", encoding="utf-8")
        teacher, student = self.stage / "teacher.docx", self.stage / "student.docx"
        for target, flags in ((teacher, []), (student, ["--student"])):
            result = self.run_script("ai-course-handout", "build_handout.py", source, "-o", target,
                                     "--md", target.with_suffix(".md"), "--kp", mapping, "--check", "--strict", *flags)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("TEACHER_ANSWER_SENTINEL", "\n".join(p.text for p in Document(teacher).paragraphs))
        self.assertNotIn("TEACHER_ANSWER_SENTINEL", student.with_suffix(".md").read_text(encoding="utf-8"))
        with zipfile.ZipFile(student) as archive:
            self.assertNotIn(b"TEACHER_ANSWER_SENTINEL", b"\n".join(archive.read(n) for n in archive.namelist() if n.endswith('.xml')))
        self.assertEqual(Document(student).core_properties.author, "课程组")

    def test_handout_conversion_retains_columns_rows_cards_aliases_and_provenance(self):
        obj = json.loads((ADDONS / "ai-course-slides/assets/sample-storyboard.json").read_bytes())
        obj["meta"].update(unit="U7", audience="经管班", source="教学样本")
        key = obj["coverage"][0]
        obj["coverage"][0] = {"key": key, "alias": ["列一"]}
        obj["slides"][3].update(covers=["列一"], source="讲义第 1 节", kp_ids=["U7-01"])
        obj["slides"][4]["covers"] = [1]
        obj["slides"][5]["id"] = "Q1"
        obj["slides"].insert(-1, {"type": "bullets", "teacher_only": True, "points": ["INTERNAL_ONLY"]})
        out = self.stage / "outline.json"
        result = self.run_script("ai-course-handout", "from_slides.py", self.write_json("story.json", obj),
                                 "-o", out)
        self.assertEqual(result.returncode, 0, result.stderr)
        doc = json.loads(out.read_bytes())
        self.assertEqual(len(doc["sections"]), 3)
        self.assertTrue(all(s["_material"] for s in doc["sections"]))
        self.assertEqual((doc["meta"]["unit"], doc["meta"]["audience"]), ("U7", "经管班"))
        self.assertEqual(doc["_coverage_missing"], [])
        self.assertEqual(doc["meta"]["coverage_in_sections"], 4)
        first = doc["sections"][0]
        self.assertEqual(first["sources"], ["讲义第 1 节"])
        self.assertEqual(first["kp_ids"], ["U7-01"])
        self.assertEqual(first["exercises"][0]["id"], "Q1")
        self.assertEqual(first["_source_pages"][0]["page"], 4)
        self.assertEqual([c["term"] for c in first["concepts"]], [key])
        material = [m for sec in doc["sections"] for m in sec["_material"]]
        for slide in obj["slides"]:
            for col in ("left", "right"):
                if slide.get(col):
                    self.assertIn(slide[col]["head"], material)
                    self.assertTrue(set(slide[col]["items"]) <= set(material))
            for row in slide.get("table", {}).get("rows", []):
                self.assertIn("｜".join(row), material)
            for card in slide.get("cards", []):
                self.assertIn(card["text"], material)
            if slide.get("note"):
                self.assertNotIn(slide["note"], material)
        self.assertNotIn("INTERNAL_ONLY", json.dumps(doc))

    def test_missing_body_disclosed_and_multiple_sources_keep_original_pages(self):
        one = self.write_json("one.json", {"meta": {"unit": "U7"}, "coverage": ["未讲"],
            "slides": [{"type": "section", "title": "活动"}, {"type": "bullets", "covers": ["未讲"]}]})
        two = self.write_json("two.json", {"meta": {"unit": "U7"}, "coverage": [{"key": "已讲", "pages": [1]}],
            "slides": [{"type": "bullets", "title": "活动", "points": ["第二份课件中的材料"]}]})
        out = self.stage / "merged.json"
        result = self.run_script("ai-course-handout", "from_slides.py", one, two, "-o", out)
        self.assertEqual(result.returncode, 0, result.stderr)
        doc = json.loads(out.read_bytes())
        self.assertEqual(doc["_coverage_missing"], ["未讲"])
        self.assertEqual(doc["meta"]["coverage_in_sections"], 1)
        self.assertEqual(doc["meta"]["unit"], "U7")
        self.assertEqual([(p["document"], p["page"]) for p in doc["sections"][0]["_source_pages"]],
                         [("one", 2), ("two", 1)])
        self.assertTrue(any("未取得文字材料" in line for line in doc["_todo"]))

    def test_three_deck_editions_and_sanitized_custom_template(self):
        from pptx import Presentation
        obj = json.loads((ADDONS / "ai-course-slides/assets/sample-storyboard.json").read_bytes())
        for s in obj["slides"]:
            if "image" in s:
                s["image"] = str(ADDONS / "ai-course-slides" / s["image"])
        obj["slides"][5].update(note="NOTE-MARKER-123", answer="ANSWER-MARKER-456",
                                 hint="HINT-MARKER-123", classroom_hint="先独立作答",
                                 student_hint="完成练习单")
        obj["slides"].insert(-1, {"type": "bullets", "teacher_only": True,
                                  "title": "教师备课专用", "points": ["TEACHER-MARKER-789"]})
        src = self.write_json("input.json", obj)
        raw = src.read_bytes()
        teacher = self.stage / "teacher.pptx"
        classroom = self.stage / "classroom.pptx"
        student = self.stage / "student.pptx"
        for file, options, count in [(teacher, [], 16), (classroom, ["--classroom"], 17),
                                     (student, ["--student", "--template", teacher], 15)]:
            result = self.run_script("ai-course-slides", "build_deck.py", src, file, "--strict", *options)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(len(Presentation(file).slides), count)
            with zipfile.ZipFile(file) as archive:
                xml = b"\n".join(archive.read(n) for n in archive.namelist() if n.endswith(".xml"))
                if file == teacher:
                    self.assertIn(b"NOTE-MARKER-123", xml)
                    self.assertIn(b"TEACHER-MARKER-789", xml)
                    self.assertIn(b"ANSWER-MARKER-456", xml)
                elif file == classroom:
                    self.assertNotIn(b"ANSWER-MARKER-456", archive.read("ppt/slides/slide6.xml"))
                    self.assertNotIn(b"HINT-MARKER-123", xml)
                    self.assertIn("先独立作答".encode(), archive.read("ppt/slides/slide6.xml"))
                    self.assertIn(b"ANSWER-MARKER-456", archive.read("ppt/slides/slide7.xml"))
                    response = next(run for shape in Presentation(file).slides[6].shapes
                                    if shape.has_text_frame for para in shape.text_frame.paragraphs
                                    for run in para.runs if run.text == "ANSWER-MARKER-456")
                    self.assertGreaterEqual(response.font.size.pt, 20)
                    self.assertNotIn(b"TEACHER-MARKER-789", xml)
                else:
                    self.assertNotIn(b"MARKER-", xml)
                    self.assertIn("完成练习单".encode(), xml)
                    self.assertNotIn(b"notesSlides", xml)
                    self.assertFalse(any("notes" in n.lower() or "thumbnail" in n for n in archive.namelist()))
        self.assertEqual(src.read_bytes(), raw)
        prior = teacher.read_bytes()
        result = self.run_script("ai-course-slides", "build_deck.py", src, teacher, "--student")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(teacher.read_bytes(), prior)

    def test_student_deck_accepts_unanswered_recall_and_blocks_literal_solution_elsewhere(self):
        obj = {"meta": {}, "slides": [{"type": "cover", "title": "签到流程"},
            {"type": "recall", "title": "怎样向组织者核对入场方式？"},
            {"type": "end", "title": "课后思考"}]}
        target = self.stage / "draft.pptx"
        src = self.write_json("a.json", obj)
        teacher = self.run_script("ai-course-slides", "build_deck.py", src, target, "--strict")
        self.assertNotEqual(teacher.returncode, 0)
        self.assertFalse(target.exists())
        student = self.run_script("ai-course-slides", "build_deck.py", src, target, "--strict", "--student")
        self.assertEqual(student.returncode, 0, student.stdout + student.stderr)
        obj["slides"][1]["answer"] = "FORBIDDEN_ANSWER"
        obj["slides"][2]["subtitle"] = "结论 FORBIDDEN_ANSWER"
        bad = self.stage / "bad.pptx"
        result = self.run_script("ai-course-slides", "build_deck.py", self.write_json("b.json", obj),
                                 bad, "--student")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("FORBIDDEN_ANSWER", result.stdout + result.stderr)
        self.assertFalse(bad.exists())
        obj["slides"][1]["answer"] = "讲评内容需要分段说明。" * 50
        long_story = self.write_json("long.json", obj)
        blocked = self.run_script("ai-course-slides", "build_deck.py", long_story, bad, "--classroom")
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("讲评超出可读范围", blocked.stderr)
        self.assertFalse(bad.exists())

    def test_handout_student_sees_only_public_sources_and_preserves_prior_file(self):
        obj = self.handout_source()
        obj["sections"][0].update(sources=["PRIVATE_ORIGIN"], public_sources=["PUBLIC_ORIGIN"])
        obj["sections"][1]["teacher_only"] = True
        obj["sections"][1]["title"] = "PRIVATE_TEACHER_NOTES"
        obj["references"] = [{"where": "A", "from": "PRIVATE_DOCUMENT"}]
        src = self.write_json("handout.json", obj)
        student = self.stage / "print.docx"
        args = ("ai-course-handout", "build_handout.py", src, "-o", student, "--student", "--strict")
        run = self.run_script(*args)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        with zipfile.ZipFile(student) as archive:
            xml = archive.read("word/document.xml")
            self.assertIn(b"PUBLIC_ORIGIN", xml)
            self.assertNotIn(b"PRIVATE_", xml)
        student.write_bytes(b"Teacher edits")
        self.assertNotEqual(self.run_script(*args).returncode, 0)
        self.assertEqual(student.read_bytes(), b"Teacher edits")

    def test_worksheet_keeps_materials_and_ids_without_private_fields_in_student_copy(self):
        obj = json.loads((ADDONS / "ai-course-handout/assets/sample-worksheet.json").read_bytes())
        section = obj["sections"][0]
        section["sources"] = ["TEACHER-SOURCE-ONLY"]
        section["exercises"][0]["id"] = "Q4"
        section["exercises"][0]["answer"] = "SOLUTION-ONLY"
        section["exercises"].insert(1, {"teacher_only": True, "id": "T1", "q": "PRIVATE-PROMPT",
                                        "answer": "PRIVATE-TEACHER-ANSWER"})
        src = self.write_json("worksheet.json", obj)
        for student in (False, True):
            target = self.stage / ("student.docx" if student else "teacher.docx")
            md = target.with_suffix(".md")
            run = self.run_script("ai-course-handout", "build_handout.py", src, "-o", target, "--md", md,
                                  "--strict", *(["--student"] if student else []))
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            with zipfile.ZipFile(target) as archive:
                xml = b" ".join(archive.read(n) for n in archive.namelist() if n.endswith(".xml"))
            for content in (xml, md.read_bytes()):
                self.assertIn(("学生练习单" if student else "教师参考").encode(), content)
                self.assertIn(section["materials"][0].encode(), content)
                self.assertIn(b"Q4.", content)
                self.assertIn(b"2.", content)
                for phrase in (b"TEACHER-SOURCE-ONLY", b"PRIVATE-PROMPT", b"SOLUTION-ONLY"):
                    self.assertEqual(phrase in content, not student)
            if student:
                self.assertEqual(xml.count(b"_" * 82), 4)
                self.assertNotIn("教师参考".encode(), xml)
                standalone = self.stage / "standalone.md"
                check_md = self.run_script("ai-course-handout", "build_handout.py", src,
                                           "--md", standalone, "--strict", "--student")
                self.assertEqual(check_md.returncode, 0, check_md.stderr)
                self.assertEqual(md.read_bytes(), standalone.read_bytes())
        section["exercises"][2]["id"] = "Q4"
        bad = self.stage / "duplicate.docx"
        run = self.run_script("ai-course-handout", "build_handout.py", self.write_json("bad.json", obj), "-o", bad)
        self.assertNotEqual(run.returncode, 0)
        self.assertFalse(bad.exists())

    def test_worksheet_private_source_is_not_rendered_or_treated_as_public(self):
        obj = json.loads((ADDONS / "ai-course-handout/assets/sample-worksheet.json").read_bytes())
        section = obj["sections"][0]
        section["sources"] = ["teacher@example.invalid"]
        obj["sections"].append({"teacher_only": True, "title": "private draft"})
        path = self.stage / "public.md"
        ok = self.run_script("ai-course-handout", "build_handout.py", self.write_json("private.json", obj),
                             "--md", path, "--student", "--strict")
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
        self.assertNotIn("teacher@", path.read_text(encoding="utf-8"))
        self.assertNotIn("private draft", path.read_text(encoding="utf-8"))
        secret = "PRIVATE-SOLUTION-KEY"
        section["exercises"][0]["answer"] = secret
        section["task"] += secret
        bad = self.stage / "leak.docx"
        blocked = self.run_script("ai-course-handout", "build_handout.py", self.write_json("leak.json", obj),
                                  "-o", bad, "--md", bad.with_suffix(".md"), "--student")
        self.assertNotEqual(blocked.returncode, 0)
        self.assertNotIn(secret, blocked.stdout + blocked.stderr)
        self.assertFalse(bad.exists() or bad.with_suffix(".md").exists())

    def test_handout_no_map_does_not_silently_apply_unit_three(self):
        source = self.write_json("handout.json", self.handout_source())
        result = self.run_script("ai-course-handout", "build_handout.py", source, "-o", self.stage / "handout.docx", "--check", "--strict")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        badmap = self.stage / "map.csv"
        badmap.write_text("kp_id,name\nU8-01,Other concept\n", encoding="utf-8")
        target = self.stage / "bad.docx"
        result = self.run_script("ai-course-handout", "build_handout.py", source, "-o", target, "--kp", badmap, "--check", "--strict")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertFalse(target.exists())

    def test_visual_creates_real_png_and_editable_svg(self):
        from PIL import Image
        source = self.write_json("figure.json", {"figures": [{"id": "example_flow", "type": "flow", "title": "Evidence flow",
            "caption": "Teaching diagram, not measured data", "source": "Self-authored fixture",
            "elements": [{"label": "Input", "role": "main"}, {"label": "Check", "role": "compare"}]}]})
        result = self.run_script("ai-course-visual", "build_figures.py", source, "-o", self.stage / "figures", "--strict")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        with Image.open(self.stage / "figures/example_flow.png") as image:
            self.assertGreater(image.width, 1000)
            self.assertAlmostEqual(image.info.get("dpi", (0,))[0], 200, delta=1)
        tree = ET.parse(self.stage / "figures/example_flow.svg")
        texts = tree.findall('.//{http://www.w3.org/2000/svg}text')
        self.assertIn("Evidence flow", ["".join(node.itertext()) for node in texts])

    def test_visual_rejects_escaping_output_identifier(self):
        source = self.write_json("badfigure.json", {"figures": [{"id": "../escape", "type": "flow", "title": "Flow",
            "caption": "Teaching diagram", "source": "Self-authored", "elements": [{"label": "A"}, {"label": "B"}]}]})
        result = self.run_script("ai-course-visual", "build_figures.py", source, "-o", self.stage / "figures", "--strict")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertFalse((self.stage / "escape.png").exists())

    def test_library_node_mode_refuses_hidden_cli_without_writing_output(self):
        for script in ("fetch_textbook.py", "fetch_teacher_outline.py"):
            target = self.stage / (script + ".md")
            result = self.run_script("ai-course-slides", script, "--node", "fixture-node", "-o", target)
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            self.assertFalse(target.exists())

    def test_dependency_install_refuses_global_interpreter_before_pip(self):
        module = load_module("teaching_envcheck", ADDONS / "ai-course-slides/scripts/envcheck.py")
        with mock.patch.object(module.sys, "prefix", module.sys.base_prefix), mock.patch.object(module.subprocess, "run", side_effect=AssertionError("Must not call pip")):
            with self.assertRaises(SystemExit) as caught:
                module.main(["--install"])
        self.assertEqual(caught.exception.code, 2)

    def test_render_preserves_existing_images_without_opening_office(self):
        module = load_module("teaching_rendercheck", ADDONS / "ai-course-slides/scripts/render_check.py")
        output = self.stage / "render"
        output.mkdir()
        original = output / "teacher.png"
        original.write_bytes(b"existing teacher file")
        fake_client = types.ModuleType("win32com.client")
        fake_client.DispatchEx = mock.Mock(side_effect=AssertionError("Must not open Office"))
        fake = types.ModuleType("win32com")
        fake.client = fake_client
        with mock.patch.dict(sys.modules, {"win32com": fake, "win32com.client": fake_client}):
            with self.assertRaises(ValueError):
                module.export_png(self.stage / "unused.pptx", output)
        self.assertEqual(original.read_bytes(), b"existing teacher file")


if __name__ == "__main__":
    unittest.main()
