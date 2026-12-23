#!/usr/bin/env python3
"""Validate a quiz JSON, embed local images, and inject it into the v2 template.

The generated page is a self-contained static site. Question field aliases
(question/subject/chapter/options/...) and answer forms (letters, arrays,
accepted/must/any) are normalized in the browser bootstrap, so this builder
focuses on validation, image embedding, exam-time checks and JSON injection.
"""
from __future__ import annotations

import argparse
import base64
import json
import re
import sys
from datetime import datetime
from pathlib import Path

MIME = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".gif": "image/gif", ".webp": "image/webp", ".svg": "image/svg+xml",
}
CHOICE_KINDS = {"choice", "judge", "truefalse", "tf", "multi"}
FILL_KINDS = {"fill", "blank"}
ESSAY_KINDS = {"essay", "qa", "subjective", "shortanswer"}


def fail(msg: str) -> None:
    raise SystemExit(f"构建失败：{msg}")


def load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        fail(f"JSON 语法错误：{exc}")


def embed_image(value, base_dir: Path, errors: list[str], qid: str, field: str):
    if not value or not isinstance(value, str):
        return value
    if value.startswith(("data:", "http://", "https://", "//")):
        return value
    # 允许图片位于题库同级的 assets 目录；相对路径按 JSON 文件目录解析。
    p = (base_dir / value).resolve()
    if not p.exists():
        errors.append(f"{qid}.{field} 图片不存在：{value}")
        return value
    mime = MIME.get(p.suffix.lower(), "application/octet-stream")
    b64 = base64.b64encode(p.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def normalize_exam_at(value, sid: str):
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        fail(f"科目 {sid} 的 examAt 必须是字符串")
    text = value.strip().replace("Z", "+00:00")
    try:
        datetime.fromisoformat(text)
    except ValueError:
        fail(f"科目 {sid} 的 examAt 格式无效：{value}，应为 YYYY-MM-DDTHH:MM:SS")
    return value


def answer_letters(ans):
    """返回答案字母集合（仅用于越界校验）。"""
    if isinstance(ans, str):
        return [c for c in ans.strip().upper() if "A" <= c <= "Z"]
    if isinstance(ans, list):
        out = []
        for x in ans:
            if isinstance(x, str):
                out.extend(c for c in x.strip().upper() if "A" <= c <= "Z")
            elif isinstance(x, int):
                out.append(x)
        return out
    return [ans]


def validate_question(raw: dict, index: int, base_dir: Path, errors: list[str]):
    qid = str(raw.get("id") or raw.get("qid") or f"Q{index + 1:03d}")
    q = dict(raw)
    q["id"] = qid

    question = raw.get("question") if raw.get("question") is not None else raw.get("q")
    if question is None or not str(question).strip():
        errors.append(f"{qid} 缺少 question/q 题干")

    kind = str(raw.get("kind") or raw.get("type") or "choice").strip().lower()
    q["kind"] = kind

    # 图片内嵌（同时处理标准字段与引擎字段）。
    for field in ("image", "img"):
        if raw.get(field):
            q[field] = embed_image(raw[field], base_dir, errors, qid, field)
    for list_field, target in (("optionImages", "optImgs"), ("optImgs", "optImgs")):
        vals = raw.get(list_field)
        if isinstance(vals, list):
            q[target] = [embed_image(x, base_dir, errors, qid, f"{list_field}[{i}]")
                         for i, x in enumerate(vals)]

    options = raw.get("options") if raw.get("options") is not None else raw.get("opts")
    answer = raw.get("answer") if raw.get("answer") is not None else raw.get("ans")

    if kind in CHOICE_KINDS:
        if not isinstance(options, list) or len(options) < 2:
            errors.append(f"{qid} 选择题/判断题需要至少两个 options/opts")
        else:
            n = len(options)
            if kind == "multi":
                if answer is None:
                    errors.append(f"{qid} 多选题缺少 answer（应为下标数组，如 [0,2]）")
                else:
                    vals = answer if isinstance(answer, list) else [answer]
                    for v in vals:
                        if isinstance(v, str) and re.fullmatch(r"[A-Za-z]+", v.strip()):
                            idx = ord(v.strip().upper()[0]) - 65
                        elif isinstance(v, int):
                            idx = v
                        else:
                            idx = None
                        if idx is None or idx < 0 or idx >= n:
                            errors.append(f"{qid} 多选答案越界或无法识别：{v!r}")
            else:
                if answer is None:
                    errors.append(f"{qid} 选择题缺少 answer/ans")
                else:
                    if isinstance(answer, str) and re.fullmatch(r"[A-Za-z]+", answer.strip()):
                        idx = ord(answer.strip().upper()[0]) - 65
                    elif isinstance(answer, int):
                        idx = answer
                    else:
                        idx = None
                    if idx is None or idx < 0 or idx >= n:
                        errors.append(f"{qid} 选择题答案越界或无法识别：{answer!r}")

    elif kind in FILL_KINDS:
        has_answer = answer not in (None, "", [], {})
        has_keywords = any(raw.get(k) for k in ("accepted", "alts", "must", "any"))
        if not has_answer and not has_keywords:
            errors.append(f"{qid} 填空题缺少 answer（或 accepted/must/any 关键词）")

    elif kind in ESSAY_KINDS:
        # 大题允许参考答案为空：页面会显示“参考答案暂缺”，不判对错。
        q["kind"] = "essay"

    else:
        errors.append(f"{qid} 未知 kind：{kind}（支持 choice/multi/fill/essay）")

    return q


def build(data, json_path: Path):
    base_dir = json_path.parent
    errors: list[str] = []

    if isinstance(data, list):
        raw_questions, site, subjects = data, {}, {}
    elif isinstance(data, dict):
        raw_questions = data.get("questions") or data.get("items") or []
        site = data.get("site") or {}
        subjects = data.get("subjects") or {}
    else:
        fail("JSON 顶层必须是数组，或包含 questions 数组的对象")

    if not isinstance(raw_questions, list):
        fail("questions 必须是数组")

    questions, seen = [], set()
    for i, raw in enumerate(raw_questions):
        if not isinstance(raw, dict):
            fail(f"第 {i + 1} 题不是对象")
        q = validate_question(raw, i, base_dir, errors)
        if q["id"] in seen:
            errors.append(f"题目 ID 重复：{q['id']}")
        seen.add(q["id"])
        questions.append(q)

    normalized_subjects = {}
    for sid, meta in subjects.items():
        if not isinstance(meta, dict):
            errors.append(f"subjects.{sid} 必须是对象")
            continue
        chapters = meta.get("chapters") or []
        if not isinstance(chapters, list):
            errors.append(f"subjects.{sid}.chapters 必须是数组")
            chapters = []
        normalized_subjects[str(sid)] = {
            "name": str(meta.get("name") or sid),
            "chapters": [str(x) for x in chapters],
            "examAt": normalize_exam_at(meta.get("examAt"), str(sid)),
        }

    # 未显式给章节时，用题目中的章节自动补全。
    for q in questions:
        sid = str(q.get("sub") or q.get("subject") or "default")
        ch = str(q.get("ch") or q.get("chapter") or "综合")
        if sid not in normalized_subjects:
            normalized_subjects[sid] = {
                "name": sid, "chapters": [], "examAt": None,
            }
        if ch not in normalized_subjects[sid]["chapters"]:
            normalized_subjects[sid]["chapters"].append(ch)

    if errors:
        for e in errors:
            print("ERROR:", e, file=sys.stderr)
        fail(f"共 {len(errors)} 个校验错误")

    payload = {
        "site": {
            "title": str(site.get("title") or "刷题练习"),
            "subtitle": str(site.get("subtitle") or "选择 / 多选 / 填空 / 大题 · 章节筛选"),
            "logo": str(site.get("logo") or "题"),
            "symbols": site.get("symbols") or [
                ["Ω", "φ", "ω", "π", "μ", "ε", "Δ", "∠", "°", "√", "∮", "cos", "sin"],
                ["⁰", "¹", "²", "³", "⁴", "₀", "₁", "₂", "₃", "₄", "½"],
                ["/", "×", "·", "−", "+", "(", ")", "=", "⌫"],
            ],
        },
        "subjects": normalized_subjects,
        "questions": questions,
    }
    return payload


def inject(template: str, payload) -> str:
    marker = "/*__QUIZ_DATA__*/null"
    if marker not in template:
        fail("模板缺少注入标记 /*__QUIZ_DATA__*/null，请使用 2.0 模板")
    js = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return template.replace(marker, js, 1)


def main():
    parser = argparse.ArgumentParser(description="校验题库、内嵌图片并生成单文件刷题站。")
    parser.add_argument("questions", help="questions.json 路径")
    parser.add_argument("--template", required=True, help="assets/template/index.html 路径")
    parser.add_argument("--output", default="dist/index.html", help="输出 HTML 路径")
    args = parser.parse_args()

    json_path = Path(args.questions).expanduser().resolve()
    template_path = Path(args.template).expanduser().resolve()
    output_path = Path(args.output).expanduser().resolve()

    payload = build(load_json(json_path), json_path)
    html = inject(template_path.read_text(encoding="utf-8"), payload)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(html, encoding="utf-8", newline="\n")

    counts = {}
    for q in payload["questions"]:
        counts[q.get("kind", "choice")] = counts.get(q.get("kind", "choice"), 0) + 1
    print(f"构建成功：{output_path}")
    print(f"题目总数：{len(payload['questions'])}；分布：{counts}")
    print(f"科目：{', '.join(payload['subjects'].keys())}")


if __name__ == "__main__":
    main()
