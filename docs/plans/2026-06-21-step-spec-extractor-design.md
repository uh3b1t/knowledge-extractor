# 测试 Step 规格补全器（Step Spec Extractor）— 设计文档

- **日期**: 2026-06-21
- **状态**: 已批准（brainstorming 阶段定稿），待转入实现规划
- **范围**: v1
- **样本文件**: `tests/test_cart_discount.py`

---

## 1. 背景与目标

业务知识编码在 `*.py` 测试代码中：

- 文件头 **module docstring** 通常已包含完整的「测试步骤 / 样本点 / 预期结果」三段。
- 但测试函数内每个 `pytest.step("步骤N: ...")` 的文本**往往只有步骤名**，缺失样本点与预期结果。
- **step 下面的代码段**（赋值、调用、`assert`）才是完整的「操作 + 观察」内容；样本数据与最终期望值实际来自 `@pytest.mark.parametrize`。

**目标**：通过 step 块内的测试代码，**补全**每个 step 的完整内容（步骤 + 样本点 + 预期结果），产出独立的结构化规格文件。后续（Phase 2）支持反向：给定不完整的 step，自动推理补全业务内容并生成代码。

## 2. 关键决策（brainstorming 已锁定）

| 决策点 | 结论 |
|---|---|
| 产物去向 | **生成独立规格文件**（json + md），**不改写 `.py` 源码** |
| 规格结构 | **按 step 组织**：每个 `pytest.step()` 是一个单元，含 操作/断言/样本点/预期 + 代码锚点 |
| 数值来源 | **静态 + AST 常量折叠**；**绝不执行代码**；折叠不出的中间值标 `待推导` |
| 实现路线 | **A + B 一起设计**：A（纯 AST 确定性骨架）为核心，B（LLM 业务语义渲染）为可选增强层 |

## 3. 架构与数据流

核心思想：**IR（中间表示 JSON）是唯一真相源**，两个渲染器都消费它。A *产生* IR；B *增强* IR。

```
tests/test_cart_discount.py
        │
        ▼  ① Parser  (Approach A — 纯 AST，确定性)
        解析: module docstring 三段 / @parametrize / 每个 pytest.step() 块
              及其内部代码(赋值、调用、assert) / 行号锚点
        常量折叠: 字面量与直接算术(50*5=250);函数调用结果 → "待推导"
        │
        ▼  ② IR (JSON) — 唯一真相源
        每个字段都是精确的代码级事实 + file:line 锚点
        │
        ├──▶ ③a MD renderer (确定性)  → spec.md   (商定的 per-step 形状)
        │
        └──▶ ③b NL renderer (Approach B, 可选)  → 给 IR 字段补 `nl` 业务语义
              · 输入 = IR 事实;约束 = 只能复述锚点里的标识符/数值,不得编造
              · 按 IR 内容 hash 缓存 → 只有变化的 step 重新生成,其余秒级复用
```

**三个保证：**
1. **确定性边界清晰**：Parser + MD renderer = 100% 可复现、零成本、可每次保存重跑。NL renderer 是唯一的非确定性部分，完全隔离且带缓存。
2. **锚定契约（Grounding contract）**：下游一切引用都指向 Parser 提取的真实 `file:line` + 标识符。B 中的 LLM 只做*改写*，不能发明 IR 中不存在的函数名或数值。
3. **Phase 2 免费就绪**：IR JSON *就是*反向目标——「给定 step IR → 生成代码」直接复用同一 schema。

## 4. IR Schema（以样本 step 1 为例）

每个测试文件一个 JSON 对象：

```jsonc
{
  "source": "tests/test_cart_discount.py",
  "module_docstring": {                 // 解析自文件头 docstring(三段)
    "测试步骤":  ["1. 准备购物车数据…", "2. 调用 calculate_total…", …],
    "样本点":    ["样本1: 订单 250 元 -> 满 200 减 30", …],
    "预期结果":  ["1. 总价计算准确…", "2. 满减规则仅当订单>=200 时生效", …]
  },
  "tests": [{
    "name": "test_discount",
    "class": "TestCartDiscount",
    "parametrize": {
      "params": ["items", "is_member", "expected"],
      "cases": [
        {"id":"满减生效",     "inputs":{"items":[{"price":50,"qty":5}],"is_member":false},
         "expected":220.0, "folded":{"item_subtotals":[250]}},
        {"id":"未达满减",     "inputs":{…}, "expected":150.0, "folded":{"item_subtotals":[150]}},
        {"id":"会员叠加折扣", "inputs":{…}, "expected":423.0, "folded":{"item_subtotals":[500]}}
      ]
    },
    "steps": [{
      "index": 1,
      "text": "步骤1: 计算购物车原始总价",          // 原 step 文本(可能残缺)
      "anchor": "tests/test_cart_discount.py:50",
      "operations": [
        {"code":"total = calculate_total(items)","call":"calculate_total",
         "assigns":"total","line":51}
      ],
      "asserts": [
        {"code":"assert total > 0","expr":"total > 0","line":52,
         "msg":"总价应大于 0, 实际: {total}"}
      ],
      "expected": {"expr":"total > 0",
                   "folded":["250>0 ✓","150>0 ✓","500>0 ✓"],
                   "unresolved":[]},
      "samples":  {"source":"parametrize","count":3},
      "nl": null                       // ← Approach B 在此填业务语义,否则保持 null
    }
    // … step2, step3 同构
    ]
  }]
}
```

**常量折叠的诚实范围**：
- ✅ 可折叠：parametrize **输入字面量**（`50*qty5 → 250`）、**`expected` 字面量本身**（`220.0`）。
- 🟡 `待推导`：**函数调用结果**（`total`、`final`）——折叠 `calculate_total`/`apply_discount` 需要过程间内联，v1 不做。保留符号化 assert 表达式；IR 展示折叠后的*输入*（250/150/500）与*最终期望*（220/150/423），中间值标 `待推导`。

## 5. 组件

| 文件 | 职责 | 确定性 |
|---|---|---|
| `ir_schema.py` | IR dataclasses + `to_json`/`from_json`（stdlib `dataclasses`，零依赖） | — |
| `step_parser.py` | **Approach A**：AST 遍历 → docstring 段、`@parametrize`、每个 `pytest.step()` 块及其内部 Assign/Call/Assert + 行号锚点 | 确定 |
| `fold.py` | 常量折叠：仅字面量 + 直接算术；不安全返回 `None` → 上游标 `待推导` | 确定 |
| `render_md.py` | IR → `spec.md`（商定的 per-step 形状） | 确定 |
| `render_nl.py` | **Approach B**（可选）：IR → LLM 业务语义，锚定 + hash 缓存；填充 IR 的 `nl` 字段 | 非确定，隔离 |
| `cli.py` | `python -m knowledge_extractor <path|dir> [--nl] [--out specs/]` | — |

## 6. 文件布局

```
knowledge-extractor/
├── llm-wiki.md                      (existing)
├── pyproject.toml                   (NEW: 可运行包; A 仅依赖 stdlib)
├── knowledge_extractor/             (NEW package)
│   ├── __init__.py
│   ├── ir_schema.py
│   ├── step_parser.py
│   ├── fold.py
│   ├── render_md.py
│   ├── render_nl.py
│   └── cli.py
├── tests/
│   └── test_cart_discount.py        (existing — 首个 dogfood 目标)
└── tests_extractor/                 (NEW)
    ├── fixtures/  (step-no-assert, assert-only, no-parametrize, …)
    ├── test_parser.py
    ├── test_fold.py
    └── test_render.py
```

**产物位置**：`specs/<source>.spec.json` + `specs/<source>.spec.md`（默认 `specs/`，`--out` 可覆盖），保持源码树干净。

## 7. 错误处理（不中断批处理，按文件/step 降级）

- 语法错误 / 无法解析 → 记录文件 + 行号，跳过，继续。
- 无 `pytest.step()` 块 → 仍输出 module docstring + parametrize，标 "无 step 块"。
- step body 为空 / 只有操作无断言（用户的典型场景）→ `operations`/`asserts` 按实际填充，缺失侧标注。
- 折叠不安全 → 该字段 → `待推导`。
- **NL renderer (B)**：*校验器* 检查 `nl` 中每个标识符/数值是否存在于 IR；LLM 幻觉或调用失败 → `nl: null`，回退到代码级字段。B 永不污染 A 的事实。

## 8. 测试策略（pytest，dogfood 自身样本）

- **Golden 快照**：解析 `test_cart_discount.py` → 断言 IR 匹配已提交的 JSON 快照。
- 单元测试：parametrize 提取、step 块解析、docstring 段切分、行号锚点。
- `fold.py` 单元测试：`50*5→250`、item subtotal 折叠、函数调用→`None`。
- 渲染测试：IR → 期望的 md 字符串。
- **B 锚定测试**：断言 `nl` 输出中每个 token 都存在于 IR（防幻觉守卫）。

## 9. 明确不做（v1 YAGNI）

- 不执行/trace 代码。
- 不做过程间折叠（函数结果 = `待推导`）。
- 暂不做 LLM Wiki 适配器（IR 已按可喂入的形状设计，留待将来）。
- NL renderer 可选——没有它工具依然完全可用。

## 10. Phase 2 连接（已预留，不在 v1 实现）

「给定不完整 step IR → 推理 + 生成代码」复用 `ir_schema` + `fold` + 将来的 `generate.py`。IR schema 是共享契约，因此先做 A+B 不会把 Phase 2 困住。
