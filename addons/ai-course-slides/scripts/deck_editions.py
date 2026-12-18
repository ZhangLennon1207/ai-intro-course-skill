"""Build classroom and student slides from a teacher storyboard, never a published deck."""
from __future__ import annotations

from copy import deepcopy
import re
from zipfile import ZipFile

from lxml import etree


def _skip(slide, edition):
    return (slide.get("hidden") or slide.get("teacher_only")
            or slide.get("audience") == "teacher"
            or (edition == "student" and slide.get("answer_only")))


def prepare(story, edition):
    """Keep page numbers in coverage pins aligned with the slides actually shown."""
    if edition not in ("teacher", "classroom", "student"):
        raise ValueError("未知课件用途")
    out = deepcopy(story)
    if edition == "teacher":
        return out
    pages = []
    numbers = {}
    for old, slide in enumerate(out["slides"], 1):
        if _skip(slide, edition):
            continue
        numbers[old] = len(pages) + 1
        if edition == "student":
            for key in ("answer", "note", "teacher_notes", "analysis", "rubric"):
                slide.pop(key, None)
            if slide.get("type") == "recall":
                # A teacher prompt may reveal the solution or refer to the next slide.
                slide["hint"] = slide.get("student_hint", "")
        elif slide.get("type") == "recall" and str(slide.get("answer") or "").strip():
            question = dict(slide)
            question.pop("answer")
            # The teacher's own hint may already name the solution.
            question["hint"] = slide.get("classroom_hint") or slide.get("student_hint") or ""
            pages.append(question)
            slide.pop("note", None)
            slide["hint"] = ""
            slide["kicker"] = "参考回答"
        pages.append(slide)
    if not pages:
        raise ValueError("该版本没有可保留的页面")
    out["slides"] = pages
    for item in out.get("coverage") or []:
        if isinstance(item, dict):
            for key in ("pages", "pinned"):
                if key in item:
                    item[key] = [numbers[n] for n in item[key] if n in numbers]
    return out


def clean_template(prs):
    """Remove optional template properties, previews and notes before saving a student copy."""
    package = prs.part.package
    for rid, rel in list(package._rels.items()):
        if rel.reltype.rsplit("/", 1)[-1] in {
            "thumbnail", "extended-properties", "custom-properties", "core-properties"
        }:
            package.drop_rel(rid)
    for rid, rel in list(prs.part.rels.items()):
        if rel.reltype.rsplit("/", 1)[-1] in {"notesMaster", "commentAuthors", "printerSettings"}:
            prs.part.drop_rel(rid)
    for node in list(prs.part._element):
        if etree.QName(node).localname in {"notesMasterIdLst", "custShowLst"}:
            prs.part._element.remove(node)


def _norm(value):
    return re.sub(r"\s+", "", str(value or ""))


def audit_student(path, source):
    """Reject private OOXML parts and identifiable text. Images still need visual review."""
    protected = set()
    for slide in source["slides"]:
        for key in ("answer", "note", "teacher_notes", "analysis", "rubric"):
            value = _norm(slide.get(key))
            if value:
                protected.add(value)
    with ZipFile(path) as deck:
        for name in deck.namelist():
            low = name.lower()
            if low.startswith(("ppt/notesslides/", "ppt/notesmasters/", "ppt/comments/",
                               "ppt/commentauthors", "ppt/embeddings/", "ppt/activex/",
                               "ppt/vbaproject", "ppt/authors", "customxml/", "docprops/custom",
                               "docprops/thumbnail", "ppt/tags/")):
                raise ValueError(f"学生版仍有批注、备注或附加内容 {name}，请换用干净模板")
            if not low.endswith((".xml", ".rels", ".svg")):
                continue
            xml = etree.fromstring(deck.read(name), parser=etree.XMLParser(resolve_entities=False, no_network=True))
            if low.startswith("ppt/slides/slide") and xml.get("show") in ("0", "false", "off"):
                raise ValueError(f"学生版含隐藏页 {name}")
            if any(node.get("TargetMode") == "External" for node in xml.iter()):
                raise ValueError(f"学生版有外部关联 {name}，请先核对模板")
            # Short multiple-choice answers like “A” are common in unrelated text.
            # Reject exact text runs, and longer literals split across multiple runs.
            parts = {_norm(t) for t in xml.itertext() if t.strip()}
            joined = _norm("".join(xml.itertext()))
            attributes = [_norm(value) for node in xml.iter() for value in node.attrib.values()]
            if protected & parts or any(len(p) >= 5 and (p in joined or any(p in a for a in attributes))
                                        for p in protected):
                raise ValueError(f"学生版 {name} 与教师答案或备注有重复文字，请检查正文、图注和母版")
