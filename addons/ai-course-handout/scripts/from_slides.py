#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""课件故事板 -> 讲义源骨架（半成品，字段留空待补，不编内容）。

用法：
    python from_slides.py out/storyboard_单元3_C模式_改造后.json -o out/讲义源_单元3.json
    python from_slides.py 故事板.json -o 讲义源.json --md out/讲义骨架.md
    # 一讲配多份课件（单元 3 就是 03.pdf + 06/07/08 三份 pptx）：按文件顺序合并成一册
    python from_slides.py sb_03.json sb_06.json sb_07.json sb_08.json -o out/讲义源_单元3.json --textbook "《人工智能通识教程》"

只做三件事：按编号分节、把课件已有的话搬进来、把缺的字段列成 _todo。
不生成定义、不生成例子、不生成练习——这三样必须有人（或明确的生成步骤）来写，
脚本拼出来的句子看着像讲义，一查全是同义反复。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import deid  # noqa: E402  同目录脱敏模块

KICKER_RE = re.compile(r"^\s*(\d+(?:\.\d+)*)[\s、.．]*\s*(.*)$")


def _split_kicker(kicker: str) -> tuple[str, str]:
    m = KICKER_RE.match(kicker or "")
    if m:
        return m.group(1), m.group(2).strip()
    return "", (kicker or "").strip()


def _page_text(s: dict) -> list[str]:
    """提取正文，兼容旧版 points/rows。讲者备注与回问答案不进入素材。"""
    out: list[str] = []
    def add(value):
        if value is not None and str(value).strip():
            out.append(str(value).strip())

    for p in s.get("points") or s.get("items") or []:
        add(p)
    for key in ("left", "right"):
        col = s.get(key) or {}
        if isinstance(col, dict):
            add(col.get("head"))
            for item in col.get("items") or col.get("points") or []:
                add(item)
    table = s.get("table") or {}
    if table.get("header"):
        add("｜".join(map(str, table["header"])))
    for row in table.get("rows") or s.get("rows") or []:
        if isinstance(row, list):
            add("｜".join(str(c) for c in row))
    for card in s.get("cards") or []:
        add(card.get("text") if isinstance(card, dict) else card)
    for n in s.get("nodes") or []:
        if isinstance(n, dict) and n.get("label"):
            add(" · ".join(str(n[k]) for k in ("label", "sub") if n.get(k)))
    for field in ("text", "caption", "takeaway", "mnemonic"):
        add(s.get(field))
    return out


def _key(value) -> str:
    if isinstance(value, dict):
        value = value.get("key") or value.get("name") or value.get("k")
    return str(value).strip() if value is not None else ""


def _coverage(raw):
    """Keep original 1-based indexes. Never guess ambiguous aliases."""
    keys = [_key(item) for item in raw]
    if not all(keys):
        raise ValueError("coverage 中有缺少名称的知识点")
    aliases = {}
    for name, item in zip(keys, raw):
        names = (item.get("alias") or []) if isinstance(item, dict) else []
        for label in [name, *([names] if isinstance(names, str) else names)]:
            label = _key(label)
            if not label:
                continue
            if aliases.setdefault(label, name) != name:
                raise ValueError(f"多个知识点共用别名 {label}，请先明确对应关系")

    def resolve(value):
        word = _key(value)
        if word in aliases and not isinstance(value, int):
            return aliases[word]
        if word.isdecimal() and 1 <= int(word) <= len(keys):
            return keys[int(word) - 1]
        if isinstance(value, int):
            raise ValueError(f"covers 中的序号 {word} 超出知识点清单")
        return word
    return keys, resolve


def build(storyboard: dict) -> dict:
    meta_in = storyboard.get("meta") or {}
    memory = storyboard.get("memory") or {}
    slides = storyboard.get("slides") or []

    sections: list[dict] = []
    cur: dict | None = None
    keys, resolve = _coverage(storyboard.get("coverage") or [])
    pending = None
    needs = []
    covered = set()
    pinned = {}
    for item in storyboard.get("coverage") or []:
        if isinstance(item, dict):
            for number in item.get("pages") or item.get("pinned") or []:
                pinned.setdefault(number, []).append(_key(item))
    for page, s in enumerate(slides, 1):
        stype = s.get("type", "bullets")
        if (s.get("teacher_only") or s.get("hidden") or s.get("answer_only")
                or s.get("audience") == "teacher"):
            continue
        if stype in ("cover", "end"):
            continue
        if stype == "section":
            # 章节过渡页只提供分节信息，等实际教学内容出现时再创建一节。
            pending = (str(s.get("no") or "").strip(), str(s.get("title") or "").strip())
            continue
        if stype == "spine" and not s.get("covers") and page not in pinned:
            continue
        kicker = str(s.get("kicker", "")).strip()
        no, title = _split_kicker(kicker)
        if pending:
            no, title = pending[0] or no, pending[1] or title
        new_number = cur is not None and no and no != cur["no"]
        new_title = cur is not None and not cur["_section"] and not cur["no"] and kicker and kicker != cur["_kicker"]
        if cur is None or pending or (stype not in ("recall", "summary") and (new_number or new_title)):
            cur = {
                "_kicker": kicker,
                "_section": bool(pending),
                "no": no,
                "title": title or str(s.get("title", "")),
                "conclusion": "",
                "concepts": [],
                "examples": [],
                "pitfalls": [],
                "exercises": [],
                "sources": [],
                "_source_pages": [],
                "_material": [],
            }
            sections.append(cur)
        pending = None
        text = _page_text(s)
        cur["_source_pages"].append({"page": page, "type": stype, "title": s.get("title", "")})
        cur["_material"].extend(text)
        sources = s.get("sources") or []
        for source in [s.get("source"), *([sources] if isinstance(sources, str) else sources)]:
            if isinstance(source, str) and source and source not in cur["sources"]:
                cur["sources"].append(source)
        for kid in s.get("kp_ids") or []:
            if kid and kid not in cur.setdefault("kp_ids", []):
                cur["kp_ids"].append(kid)
        if not text and stype != "recall":
            needs.append(f"第 {page} 页（{stype}）未取得文字材料，请查看原页")
        if stype == "figure":
            needs.append(f"第 {page} 页需核对原图及图注")
        if s.get("takeaway") and not cur["conclusion"]:
            cur["conclusion"] = str(s["takeaway"])
        for raw in [*(s.get("covers") or []), *pinned.get(page, [])]:
            cov = resolve(raw)
            if text and cov:
                covered.add(cov)
            if cov and cov not in [c["term"] for c in cur["concepts"]]:
                cur["concepts"].append({"term": cov, "def": "", "not": "", "boundary": ""})
        if stype == "recall":
            cur["exercises"].append({
                "level": "复述",
                "q": str(s.get("title") or s.get("question") or ""),
                "answer": str(s.get("answer") or ""),
                **({"id": s["id"]} if s.get("id") else {}),
            })
            if not s.get("answer"):
                needs.append(f"第 {page} 页回问缺教师参考答案")

    # 全讲易错点按关键词落到节：命中 coverage 词最多的节优先
    rest = list(memory.get("pitfalls") or [])
    for sec in sections:
        terms = [c["term"] for c in sec["concepts"]]
        hit = []
        for pit in list(rest):
            if any(t and t[:4] in pit for t in terms):
                hit.append(pit)
                rest.remove(pit)
        sec["pitfalls"] = hit
    if rest:
        if sections:
            sections[-1]["pitfalls"].extend(rest)
        else:
            sections.append({"no": "", "title": "全讲易错点", "conclusion": "",
                             "concepts": [], "examples": [], "pitfalls": rest,
                             "exercises": [], "sources": [], "_source_pages": [], "_material": []})

    missing = [key for key in keys if key not in covered]
    needs.extend(f"知识点 {key} 缺少对应正文，请核对原课件" for key in missing)
    for sec in sections:
        sec.pop("_kicker", None)
        sec.pop("_section", None)
        if not sec["conclusion"]:
            needs.append(f"{sec['title']}：缺一句话结论")
        if any(not c["def"] for c in sec["concepts"]):
            needs.append(f"{sec['title']}：概念缺定义与「它不是什么」")
        if not sec["examples"]:
            needs.append(f"{sec['title']}：缺正例与反例")
        if len(sec["exercises"]) < 2:
            needs.append(f"{sec['title']}：练习不足 2 题")

    return {
        "meta": {
            "course": meta_in.get("course", ""),
            "chapter": meta_in.get("chapter", ""),
            "audience": meta_in.get("audience", ""),
            "unit": meta_in.get("unit", ""),
            "draft": True,
            "source": deid.scrub_text(str(meta_in.get("source") or "")),
            "coverage_count": len(keys),
            "coverage_in_sections": len(keys) - len(missing),
        },
        "memory": memory,
        "_todo": needs,
        "_coverage_missing": missing,
        "sections": sections,
        "references": [ref if isinstance(ref, dict) else {"where": "", "from": str(ref)}
                       for ref in storyboard.get("references") or []],
    }


def _merge_section(dst: dict, src: dict) -> None:
    """同名节合并：概念去重、其余拼接，结论取先有的那句。"""
    if not dst.get("conclusion") and src.get("conclusion"):
        dst["conclusion"] = src["conclusion"]
    have = {c["term"] for c in dst.get("concepts") or []}
    for c in src.get("concepts") or []:
        if c["term"] not in have:
            dst["concepts"].append(c)
            have.add(c["term"])
    for key in ("examples", "pitfalls", "exercises"):
        dst.setdefault(key, [])
        dst[key].extend(src.get(key) or [])
    dst.setdefault("sources", [])
    for s in src.get("sources") or []:
        if s not in dst["sources"]:
            dst["sources"].append(s)
    dst.setdefault("_material", [])
    dst["_material"].extend(src.get("_material") or [])
    dst.setdefault("_source_pages", []).extend(src.get("_source_pages") or [])
    for kid in src.get("kp_ids") or []:
        if kid not in dst.setdefault("kp_ids", []):
            dst["kp_ids"].append(kid)


def build_many(storyboards: list[dict], textbook: str = "", renumber: bool = True,
               labels: list[str] | None = None) -> dict:
    """多份故事板 -> 一册讲义源。单份时行为与 build() 完全一致。"""
    if len(storyboards) == 1:
        src = build(storyboards[0])
        if textbook:
            src["meta"]["textbook"] = textbook  # 书目署名不脱敏
        src["sections"] = [dict(s, sources=deid.scrub_sources(s.get("sources"))) for s in src["sections"]]
        return src

    sections: list[dict] = []
    todo: list[str] = []
    missing: list[str] = []
    references = []
    covered_count = 0
    previous_context = None
    for k, sb in enumerate(storyboards, 1):
        part = build(sb)
        context = tuple(part["meta"].get(f) for f in ("course", "unit", "audience"))
        covered_count += part["meta"]["coverage_in_sections"]
        for ref in part["references"]:
            if ref not in references:
                references.append(ref)
        # 先删姓名后缀再掩码：反过来会把 `-示例教师` 变成 `-***`，清洗不掉
        raw_tag = (labels[k - 1] if labels and k - 1 < len(labels) else "") \
            or str(part["meta"].get("source") or f"第{k}份课件")
        tag = deid.scrub_text(deid.clean_filename(raw_tag))
        for index, sec in enumerate(part["sections"]):
            sec = dict(sec)
            for entry in sec["_source_pages"]:
                entry["document"] = tag
            sec["sources"] = deid.scrub_sources(sec.get("sources") or [tag])
            if not sec["sources"]:
                sec["sources"] = [tag]
            if (index == 0 and sections and context == previous_context and sec["title"]
                    and sections[-1]["title"] == sec["title"]):
                _merge_section(sections[-1], sec)
            else:
                sections.append(sec)
        if part["sections"]:
            previous_context = context
        # 待补清单带上是哪份课件的问题，否则四份混在一起找不到源头
        todo.extend(f"［{tag}］{t}" for t in part.get("_todo") or [])
        missing.extend(part.get("_coverage_missing") or [])

    if renumber:
        for i, sec in enumerate(sections, 1):
            sec["no"] = str(i)

    shared = {}
    for field in ("course", "chapter", "audience", "unit"):
        values = [(sb.get("meta") or {}).get(field, "") for sb in storyboards]
        shared[field] = values[0] if all(v == values[0] for v in values) else ""
        if not shared[field] and any(values):
            todo.append(f"多份课件的 {field} 不一致，需核对后填写")
    src = {
        "meta": {
            **shared,
            "draft": True,
            "source": "；".join(deid.scrub_text(str(s.get("meta", {}).get("source", ""))) for s in storyboards),
            "textbook": textbook,  # 书目署名不脱敏
            "coverage_count": sum(len(s.get("coverage") or []) for s in storyboards),
            "coverage_in_sections": covered_count,
            "merged_files": len(storyboards),
        },
        "memory": storyboards[0].get("memory") or {},
        "_todo": todo,
        "_coverage_missing": missing,
        "sections": sections,
        "references": references,
    }
    return src



def to_md(src: dict) -> str:
    lines = [f"# {src['meta'].get('chapter', '')}（讲义骨架）", ""]
    if src.get("_todo"):
        lines.append("> 待补清单：")
        for t in src["_todo"]:
            lines.append(f"> - {t}")
        lines.append("")
    for sec in src["sections"]:
        lines.append(f"## {sec['no']} {sec['title']}".replace("  ", " "))
        lines.append("")
        lines.append(sec["conclusion"] or "_（待写：一句话结论）_")
        lines.append("")
        if sec["concepts"]:
            lines.append("概念：" + "、".join(c["term"] for c in sec["concepts"]))
            lines.append("")
        if sec.get("_material"):
            lines.append("课件原话（只能当素材，不能直接当讲义正文）：")
            for m in sec["_material"]:
                lines.append(f"- {m}")
            lines.append("")
        if sec["pitfalls"]:
            lines.append("易错：" + "；".join(sec["pitfalls"]))
            lines.append("")
        if sec["exercises"]:
            lines.append(f"回问 {len(sec['exercises'])} 题（来自 recall 页）")
            lines.append("")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="故事板 -> 讲义源骨架")
    ap.add_argument("storyboards", nargs="+", help="一份或多份故事板 json，按给出顺序合并")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--md")
    ap.add_argument("--textbook", default="", help="教材名与版本，写进 meta.textbook（如《人工智能通识教程》）")
    ap.add_argument("--keep-numbers", action="store_true",
                    help="多文件时保留各自原节号（默认按合并顺序重排为 1..N）")
    a = ap.parse_args(argv)

    paths = [Path(v).resolve() for v in (a.out, a.md) if v]
    if len(set(paths)) != len(paths) or any(p.exists() for p in paths):
        ap.error("输出文件已存在或重名，请使用新的任务目录或文件名")
    sbs = [json.loads(Path(p).read_text(encoding="utf-8")) for p in a.storyboards]
    labels = [re.sub(r"^(storyboard|故事板|课件)[_-]?", "", deid.clean_filename(Path(p).stem))
              for p in a.storyboards]
    try:
        src = build_many(sbs, textbook=a.textbook, renumber=not a.keep_numbers, labels=labels)
    except ValueError as exc:
        ap.error(str(exc))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(src, ensure_ascii=False, indent=2), encoding="utf-8")
    if a.md:
        Path(a.md).parent.mkdir(parents=True, exist_ok=True)
        Path(a.md).write_text(to_md(src), encoding="utf-8")
    n = len(a.storyboards)
    head = f"讲义源骨架: {a.out}（{n} 份合并，{len(src['sections'])} 节，待补 {len(src['_todo'])} 项）" \
        if n > 1 else f"讲义源骨架: {a.out}（{len(src['sections'])} 节，待补 {len(src['_todo'])} 项）"
    print(head)
    for t in src["_todo"]:
        print("  -", t)
    return 0


if __name__ == "__main__":
    sys.exit(main())
