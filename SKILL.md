---
name: quiz-site-generator
description: 将 Word、PDF、图片或结构化题库转换成可离线打开、可部署到 GitHub Pages 的移动端刷题网站。适用于选择题、填空题、判断题、章节筛选、考试截止自动下线、错题本、收藏、解析、题图和符号按钮；当用户要求把复习资料、试卷、题库、题目文档做成刷题网页、答题网站、GitHub Pages 或给其他 AI 部署时使用。
---

# 刷题网站生成

目标产物是一个自包含的 `index.html`：题库、题图和样式尽量内嵌，双击即可打开，也可直接推送到 GitHub Pages。不要把题库做成需要后端、数据库或构建工具的重型项目，除非用户明确要求。

## 工作流

1. **确认输入与范围**
   - 读取用户提供的 DOCX、PDF、图片、TXT、JSON 或已有网站。
   - 确认科目名称、章节、考试时间、题目类型、是否需要解析、是否区分原题/模拟题。
   - 考试时间未提供时保留“未安排”，不要猜测具体日期。

2. **提取原始材料**
   - DOCX/PDF 先运行：
     `python scripts/extract_sources.py <文件或目录> --out extracted`
   - 脚本会导出文本、表格、内嵌图片；PDF 还会按页渲染 PNG，便于核对公式、题图和答案位置。
   - 图片题必须逐题核对：题干、选项、答案、配图是否对应。无法确认时在最终说明中标注，不要伪造答案。

3. **生成题库 JSON**
   - 按 `references/question-schema.md` 编写 `questions.json`。
   - 每题必须有稳定 `id`、`subject`、`chapter`、`kind`、`question` 和答案字段。
   - 本地图片可写相对路径，构建时自动转 data URI；也可以直接写 data URI。
   - 填空题支持标准答案、等价答案、关键词要求；不要把复杂公式强行压成纯文本，必要时保留 HTML/Unicode。

4. **校验并构建**
   - 运行：
     `python scripts/build_site.py questions.json --template assets/template/index.html --output dist/index.html`
   - 构建器会检查 ID 重复、答案越界、图片缺失、字段类型和考试时间格式。
   - 若报错，先修 JSON，不要直接改压缩后的网页脚本。

5. **本地验证**
   - 用浏览器或静态服务器打开 `dist/index.html`，检查：
     科目/章节筛选、顺序与随机、确认后判分、上一题/下一题、填空符号、错题本、收藏、考试截止下线、移动端宽度和图片显示。
   - 至少用一道选择题和一道填空题走完整流程。

6. **交付与部署**
   - 交付 `dist/index.html`；若用户要 GitHub Pages，初始化 Git、提交并推送，然后开启 Pages。
   - 仓库根目录可直接放 `index.html`；若使用 `docs/`，把构建产物放到 `docs/index.html`。
   - 部署后给出线上 URL，并说明考试时间、题库数量、未确认项和重新构建命令。

## 关键规则

- 题目与答案必须分开维护：源文档可以有答案区，但网站只在用户确认作答后显示反馈。
- 解析为空时不要显示“解析：无”；只有 `analysis` 有实际内容时才渲染。
- 考试截止后，该科目题目应从可练列表和题库中隐藏；截止时间使用本地时区 `YYYY-MM-DDTHH:MM:SS`。
- 题图必须完整、清晰且与题号对应；裁剪图时保留必要坐标、标注和选项，不要把相邻题文字带入。
- 网站默认无外部依赖。不要引用 CDN、外部字体或远程图片，除非用户明确接受联网依赖。
- 不自动删除用户原始文件；提取目录、构建目录和源文件分开。

## 参考文件

- 题库字段、填空判分和示例：`references/question-schema.md`
- 从 Word/PDF 到 JSON 的核对方法：`references/source-to-json.md`
- 通用网页模板：`assets/template/index.html`
- 示例题库：`examples/questions.example.json`
