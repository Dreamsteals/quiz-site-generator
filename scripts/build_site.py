#!/usr/bin/env python3
"""Validate quiz JSON, embed local images, and inject data into the HTML template."""
from __future__ import annotations

import argparse
import base64
import json
import re
import sys
from datetime import datetime
from pathlib import Path

MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
}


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


def normalize_question(raw: dict, index: int, base_dir: Path, errors: list[str], warnings: list[str]):
    if not isinstance(raw, dict):
        fail(f"第 {index + 1} 题不是对象")
    qid = str(raw.get("id") or f"Q{index + 1:03d}")
    q = {
        "id": qid,
        "sub": str(raw.get("subject") or raw.get("sub") or "default"),
        "ch": str(raw.get("chapter") or raw.get("ch") or "综合"),
        "kind": str(raw.get("kind") or "choice").lower(),
        "q": str(raw.get("question") or raw.get("q") or ""),
        "img": embed_image(raw.get("image") or raw.get("img"), base_dir, errors, qid, "image"),
        "analysis": str(raw.get("analysis") or raw.get("ana") or "").strip(),
        "knowledge": str(raw.get("knowledge") or raw.get("kp") or "").strip(),
        "tip": str(raw.get("tip") or "").strip(),
        "mock": bool(raw.get("mock", False)),
        "source": str(raw.get("source") or raw.get("src") or "").strip(),
    }
    if not q["q"]:
        errors.append(f"{qid} 缺少 question")

    kind = q["kind"]
    if kind in ("judge", "truefalse", "tf"):
        q["kind"] = "choice"
        q["options"] = raw.get("options") or ["正确", "错误"]
        ans = raw.get("answer", raw.get("ans"))
        if isinstance(ans, bool):
            q["ans"] = 0 if ans else 1
        elif isinstance(ans, str) and ans.strip() in ("正确", "对", "true", "T", "A", "0"):
            q["ans"] = 0
        else:
            q["ans"] = 1
    elif kind == "choice":
        options = raw.get("options") or raw.get("opts")
        if not isinstance(options, list) or len(options) < 2:
            errors.append(f"{qid} 选择题需要至少两个 options")
            options = options or []
        q["options"] = [str(x) for x in options]
        ans = raw.get("answer", raw.get("ans"))
        if isinstance(ans, str) and re.fullmatch(r"[A-Za-z]", ans.strip()):
            ans = ord(ans.strip().upper()) - ord("A")
        if not isinstance(ans, int) or ans < 0 or ans >= len(q["options"]):
            errors.append(f"{qid} 选择题 answer 越界或缺失：{ans!r}")
            ans = 0
        q["ans"] = ans
        opt_imgs = raw.get("optionImages") or raw.get("optImgs")
        if opt_imgs:
            if not isinstance(opt_imgs, list) or len(opt_imgs) != len(q["options"]):
                errors.append(f"{qid} optionImages 数量与 options 不一致")
            else:
                q["optionImages"] = [
                    embed_image(x, base_dir, errors, qid, f"optionImages[{i}]")
                    for i, x in enumerate(opt_imgs)
                ]
    elif kind == "fill":
        q["kind"] = "fill"
        answer = raw.get("answer", raw.get("ans"))
        accepted: list[str] = []
        must: list[str] = []
        any_words: list[str] = []
        if isinstance(answer, dict):
            accepted = answer.get("accepted") or answer.get("alts") or []
            must = answer.get("must") or []
            any_words = answer.get("any") or []
        elif isinstance(answer, list):
            accepted = answer
        elif answer is not None:
            accepted = [answer]
        else:
            # 兼容旧结构：opts 是答案数组，ans 是下标。
            opts = raw.get("options") or raw.get("opts") or []
            ans = raw.get("ans")
            if isinstance(ans, int) and 0 <= ans < len(opts):
                accepted = [opts[ans]]
            elif opts:
                accepted = opts
        accepted = [str(x) for x in accepted if str(x).strip()]
        must = [str(x) for x in must if str(x).strip()]
        any_words = [str(x) for x in any_words if str(x).strip()]
        if not accepted and not must and not any_words:
            errors.append(f"{qid} 填空题缺少 answer")
        q["accepted"] = accepted
        if must:
            q["must"] = must
        if any_words:
            q["any"] = any_words
        # 兼容旧模板字段。
        q["options"] = accepted or [""]
        q["ans"] = 0
    else:
        errors.append(f"{qid} 未知 kind：{kind}")

    if raw.get("difficulty"):
        q["difficulty"] = str(raw["difficulty"])
    return q


def build(data, json_path: Path):
    base_dir = json_path.parent
    errors: list[str] = []
    warnings: list[str] = []

    if isinstance(data, list):
        raw_questions = data
        site = {}
        subjects = {}
    elif isinstance(data, dict):
        raw_questions = data.get("questions") or data.get("items") or []
        site = data.get("site") or {}
        subjects = data.get("subjects") or {}
    else:
        fail("JSON 顶层必须是数组或包含 questions 的对象")

    if not isinstance(raw_questions, list):
        fail("questions 必须是数组")

    questions = []
    seen = set()
    for i, raw in enumerate(raw_questions):
        q = normalize_question(raw, i, base_dir, errors, warnings)
        if q["id"] in seen:
            errors.append(f"题目 ID 重复：{q['id']}")
        seen.add(q["id"])
        questions.append(q)

    # 科目元数据补全。
    normalized_subjects = {}
    for sid, meta in subjects.items():
        if not isinstance(meta, dict):
            errors.append(f"subjects.{sid} 必须是对象")
            continue
        chapters = meta.get("chapters") or []
        if not isinstance(chapters, list):
            errors.append(f"subjects.{sid}.chapters 必须是数组")
            chapters = []
        normalized_subjects[sid] = {
            "name": str(meta.get("name") or sid),
            "chapters": [str(x) for x in chapters],
            "examAt": normalize_exam_at(meta.get("examAt"), sid),
        }

    for q in questions:
        sid = q["sub"]
        if sid not in normalized_subjects:
            normalized_subjects[sid] = {
                "name": sid,
                "chapters": sorted({x["ch"] for x in questions if x["sub"] == sid}),
                "examAt": None,
            }
        else:
            chapters = normalized_subjects[sid]["chapters"]
            if q["ch"] not in chapters:
                chapters.append(q["ch"])

    if errors:
        for e in errors:
            print("ERROR:", e, file=sys.stderr)
        fail(f"共 {len(errors)} 个校验错误")

    payload = {
        "site": {
            "title": str(site.get("title") or "刷题练习"),
            "subtitle": str(site.get("subtitle") or "选择 / 填空 / 章节筛选"),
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
    return payload, warnings


def inject(template: str, payload) -> str:
    marker = "/*__QUIZ_DATA__*/"
    if marker not in template:
        fail("模板缺少注入标记 /*__QUIZ_DATA__*/")
    js = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return template.replace(marker, "window.QUIZ_DATA = " + js + ";")


def main():
    parser = argparse.ArgumentParser(description="Validate quiz JSON and build a self-contained site.")
    parser.add_argument("questions", help="questions.json 路径")
    parser.add_argument("--template", required=True, help="HTML 模板路径")
    parser.add_argument("--output", default="dist/index.html", help="输出 HTML 路径")
    args = parser.parse_args()

    json_path = Path(args.questions).expanduser().resolve()
    template_path = Path(args.template).expanduser().resolve()
    output_path = Path(args.output).expanduser().resolve()

    data = load_json(json_path)
    payload, warnings = build(data, json_path)
    template = template_path.read_text(encoding="utf-8")
    html = inject(template, payload)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(html, encoding="utf-8")

    counts = {}
    for q in payload["questions"]:
        counts[q["kind"]] = counts.get(q["kind"], 0) + 1
    print(f"构建成功：{output_path}")
    print(f"题目总数：{len(payload['questions'])}；分布：{counts}")
    print(f"科目：{', '.join(payload['subjects'].keys())}")
    for w in warnings:
        print("WARNING:", w)


if __name__ == "__main__":
    main()
