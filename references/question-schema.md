# 题库 JSON Schema

题库文件可以是一个对象，也可以是题目数组。推荐对象格式：

```json
{
  "site": {
    "title": "期末刷题",
    "subtitle": "选择题 / 填空题 / 章节筛选",
    "logo": "题",
    "symbols": [["Ω", "φ", "π"], ["²", "₀", "½"], ["/", "×", "="]]
  },
  "subjects": {
    "electric": {
      "name": "电工电子",
      "chapters": ["直流电路", "暂态电路", "正弦交流"],
      "examAt": "2026-12-15T23:59:59"
    }
  },
  "questions": []
}
```

如果直接传数组，构建器会把 `subject` 字段作为科目键，并自动生成章节列表；没有 `examAt` 的科目不会自动下线。

## 题目字段

| 字段 | 必填 | 说明 |
|---|---:|---|
| `id` | 是 | 全局唯一稳定 ID，例如 `DL-C01`、`PH-F02`。 |
| `subject` | 是 | 科目键，对应 `subjects` 的键；也可直接写科目名。 |
| `chapter` | 是 | 章节名；没有章节时写 `"综合"`。 |
| `kind` | 是 | `choice`、`fill` 或 `judge`。判断题可按选择题处理，选项为“正确/错误”。 |
| `question` | 是 | 题干 HTML。可使用 `<b>`、`<br>`、`<img>`、Unicode 上下标。 |
| `options` | 选择题必填 | 选项数组，例如 `["A选项", "B选项"]`。 |
| `answer` | 选择题必填 | 正确选项下标，从 `0` 开始；也可写 `"A"`、`"B"`。 |
| `answer` | 填空题必填 | 标准答案字符串、字符串数组，或 `{ "accepted": [...], "must": [...], "any": [...] }`。 |
| `image` | 否 | 题干图路径、data URI 或 URL。本地相对路径会在构建时内嵌。 |
| `optionImages` | 否 | 与 `options` 等长的图片数组，用于选项本身是图。 |
| `analysis` | 否 | 解析。空字符串或省略时不显示“解析：无”。 |
| `knowledge` | 否 | 考点。 |
| `tip` | 否 | 速解或易错提示。 |
| `mock` | 否 | `true` 时显示“模拟题”，否则显示“原题”。 |
| `source` | 否 | 来源说明，例如页码、题号、照片文件名。 |
| `difficulty` | 否 | `easy`、`medium`、`hard`，仅用于展示或筛选。 |

## 填空题判分

简单答案：

```json
{
  "id": "PH-F01",
  "kind": "fill",
  "question": "真空中点电荷的电场强度大小为 E = ____。",
  "answer": "kq/r²"
}
```

多个等价写法：

```json
"answer": ["kq/r²", "q/(4πε₀r²)", "q/(4π ε0 r^2)"]
```

关键词或组合要求：

```json
"answer": {
  "accepted": ["洛伦兹力"],
  "any": ["洛伦兹", "磁场力"],
  "must": ["力"]
}
```

判分前会忽略大小写、空格、全角/半角差异、常见括号、乘除符号和上下标差异。`must` 要求所有关键词都出现，`any` 只要出现一个即可。

## 考试时间

`examAt` 必须是本地时间字符串：

```json
"examAt": "2027-01-05T23:59:59"
```

到达时间后，该科目会从首页、科目切换和题库队列中隐藏。考试时间未确认时不要填写猜测日期；可省略 `examAt`。

## 最小选择题示例

```json
{
  "id": "DEMO-C01",
  "subject": "demo",
  "chapter": "第一章",
  "kind": "choice",
  "question": "下列哪个是电流的单位？",
  "options": ["伏特", "安培", "欧姆", "瓦特"],
  "answer": 1,
  "analysis": "电流的单位是安培，符号 A。",
  "knowledge": "电路基本物理量"
}
```

## 最小填空题示例

```json
{
  "id": "DEMO-F01",
  "subject": "demo",
  "chapter": "第一章",
  "kind": "fill",
  "question": "欧姆定律的表达式为 U = ____。",
  "answer": ["IR", "I*R", "I R"],
  "analysis": "U=IR。"
}
```
