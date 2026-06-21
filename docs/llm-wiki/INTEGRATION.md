# 接入 LLM Wiki（Integration）

把 knowledge-extractor 产出的规格接入你的 LLM Wiki 知识库。三层分工：

```
.py 测试 ──knowledge-extractor(确定性,0 LLM)──▶ spec.{md,json}
                                                  │ code 派生字段=事实
                                                  │ step.text=未验证
                                                  │ ⚠️ drift=存疑
                                                  ▼
                              丢进 LLM Wiki 的 raw/sources/
                                                  │
                                                  ▼
                          LLM Wiki ingest LLM（唯一 LLM 层）
                          按 schema.md 建业务概念 wiki、标矛盾
```

## 1. 生成规格

```bash
cd <knowledge-extractor 目录>
python -m knowledge_extractor.cli tests/ --out specs/
# → specs/<名>.spec.md  +  specs/<名>.spec.json
```

## 2. 配置 LLM Wiki 项目（一次性）

把本目录的两个文件复制到你的 **LLM Wiki 项目根目录**：

- `purpose.md` → `<wiki 项目>/purpose.md`
- `schema.md`  → `<wiki 项目>/schema.md`（或你环境里等价的 schema 文档，如 `CLAUDE.md` / `AGENTS.md`）

`schema.md` 是关键——它告诉 wiki 的 LLM：**代码派生字段是事实，`step.text` 是未验证线索，
drift 标记是存疑项**，并要求它做语义级核对、每个概念必须挂代码锚点。

## 3. 喂入规格

把生成的 `specs/*.spec.md`（和/或 `*.spec.json`）放进 LLM Wiki 项目的 `raw/sources/`，
然后触发重新索引。

### 方式 A：手动（最简单）
复制 `specs/*.spec.md` 到 `<wiki 项目>/raw/sources/`，在 LLM Wiki 应用里点"重新扫描/重新索引"。

### 方式 B：API（见 Part 3）
用 LLM Wiki 本地 API（`127.0.0.1:19828`）把规格写入并触发 rescan，可脚本化、可接 watch。

## 4. 维护

- 改了 `.py` 测试 → 重跑 extractor → 覆盖 `specs/` → 重新喂入 → LLM Wiki 增量更新
  （LLM Wiki 对源文件做内容哈希，没变的不会重 ingest）。
- 新的 drift / 待推导会随规格带入，wiki 的 LLM 按 schema 处理（标存疑 / 如实标注）。
