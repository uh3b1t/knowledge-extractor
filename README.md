# Knowledge Extractor

把 `pytest.step()` 测试代码自动转成结构化的「测试步骤 / 样本点 / 预期结果」规格。

静态解析（AST），**不执行你的代码**；从每个 step 块下方的操作与断言里补全 step 内容，产出 `spec.json`（结构化 IR）和 `spec.md`（人读规格）。

## 它解决什么问题

业务测试里，`pytest.step("步骤1: ...")` 的文字往往**只有步骤名**，缺样本点和预期结果；但 step 下面的代码（赋值、调用、`assert`）和 `@parametrize` 才是完整的「操作 + 观察」。本工具读这些代码，把每个 step 补全成完整的 步骤 + 样本点 + 预期结果。

## 安装

需要 **Python ≥ 3.10**（代码用了 `X | Y` 类型语法）。工具本身只用标准库，**无第三方依赖**。

```bash
cd knowledge-extractor

# 方式 A：不安装，直接跑
python -m knowledge_extractor.cli --help

# 方式 B：装成命令
pip install -e .
knowledge-extractor --help
```

## 快速开始

```bash
# 单个文件 → 生成 specs/<名>.spec.{json,md}
python -m knowledge_extractor.cli tests/test_cart_discount.py --out specs/

# 整个目录（自动找所有 test_*.py）
python -m knowledge_extractor.cli tests/ --out specs/
```

**参数：**
- `path` — 测试文件或目录
- `--out DIR` — 输出目录（默认 `specs/`）
- `--nl` — 启用 Approach B（LLM 业务语义，见下；目前需自接 LLM，否则为空操作）

## 输出长什么样

以 `tests/test_cart_discount.py` 为例，`spec.md` 节选：

````markdown
## 测试: test_discount （TestCartDiscount）
- 参数: items, is_member, expected
- 样本: 3 组 — 期望值 [220.0, 150.0, 423.0]

### [步骤1] 计算购物车原始总价
`tests/test_cart_discount.py:50`
- 操作: `total = calculate_total(items)` （调用 `calculate_total`，赋值给 `total`）
- 断言: `total > 0` — 总价应大于 0, 实际: {total}
  - 满减生效: 待推导（依赖 total）
  - 未达满减: 待推导（依赖 total）
  - 会员叠加折扣: 待推导（依赖 total）
````

`spec.json` 是同一份内容的结构化 IR（每个 step 带 `file:line` 锚点、operations、asserts、per_case 折叠结果）。

## 「待推导」是什么意思

工具用**静态常量折叠**求值断言，但**绝不执行代码**。所以：

- ✅ 能求值：字面量、直接算术、parametrize 参数、`expected` 字面量
- 🟡 待推导：**函数调用的结果**（如 `total = calculate_total(...)`）——不运行就不知道值

因此 `total`、`final` 这类来自函数调用的变量会标 `待推导`；而 `expected`（parametrize 字面量 220.0）会解析出来。这是有意为之的安全边界，不是 bug。

## 已知限制（都安全降级为 待推导）

- `AugAssign`（`x += 5`）、元组解包（`a, b = ...`）不折叠
- `set` 字面量不折叠
- 嵌套 `with` / 非 step 的顶层语句不处理

## Approach B：接 LLM 生成业务语义（可选）

`render_nl.py` 能给每个 step 生成一句中文业务概括，带**锚定校验**（LLM 只能复述 IR 里已有的标识符，编造的会被拒绝）和 hash 缓存。但 CLI 的 `--nl` 默认是**空操作**——需要你传入真实的 LLM：

```python
from pathlib import Path
from knowledge_extractor.step_parser import parse_file
from knowledge_extractor.render_nl import enrich

ir = parse_file("tests/test_cart_discount.py")

def my_llm(prompt: str) -> str:
    # 调你的 OpenAI / Anthropic / 本地模型
    return client.chat(prompt)

enrich(ir, out=Path("specs"), stem="test_cart_discount", llm=my_llm)
```

`enrich` 会把通过校验的概括写进 step 的 `nl` 字段，并缓存到 `specs/<stem>.nl.cache.json`（内容没变就复用，只有变化的 step 重新查询）。

## 跑测试

测试需要 pytest（工具本身不需要）：

```bash
pip install pytest
python -m pytest tests_extractor/        # 28 个测试
```

> 本机默认 `python` 若是 3.14 且没装 pytest，可用 `py -3.12 -m pytest`（3.12 已带 pytest）。

## 项目结构

```
knowledge_extractor/   工具源码（fold / ir_schema / step_parser / render_md / render_nl / cli）
tests/                 业务样本（test_cart_discount.py）
tests_extractor/       工具测试 + fixtures
docs/plans/            设计文档 + 实现计划
specs/                 生成产物（已 gitignore，不入库）
```

设计与实现细节见 [docs/plans/](docs/plans/)：
- [设计文档](docs/plans/2026-06-21-step-spec-extractor-design.md) — 架构、IR、决策、范围
- [实现计划](docs/plans/2026-06-21-step-spec-extractor.md) — 11 个 TDD 任务 + 完整代码

## 路线图

- **Phase 2**：给定不完整 step → 推理补全业务内容 → 生成代码（IR 已为此预留）
- **LLM Wiki 适配器**：把 IR 喂进 LLM Wiki 知识库
- 更多折叠支持（AugAssign / 元组解包 / set）
