# Cinnabar v0.1 验收说明（评估口径 / 一致性 / UI 标注）

> 配套脚本：`tools/qa/qa_v01_check.py`；总清单：`SMOKE_CHECKLIST.md` 第 9 节。
> 原则：**先定义契约，再收 patch**。缺失新增交付物即失败，不以“旧版本来就这样”放行。

## 1. 验收范围

| 主题 | 必须交付 | 自动判定 |
| --- | --- | --- |
| 评估口径 | 事件级切分（代码 + 生成器可暴露事件 ID）；训练摘要含事件级字段与规范指标块 | A 段 |
| 跨语言一致性 | 模型/样本/金标准 `schema_version` 一致；逐样本金标准；Java 校验 schema 与维度；无静默截断 | B 段 |
| UI 精度 | AI 界面无硬编码精度字面量，绑定模型/自检字段；结构/参数/样本数硬编码仅告警 | C 段 |
| 演示态 | AI 界面有“演示态/未接入实时数据”可见文案，且**编译后的 class 已包含** | C 段 |
| 启动脚本 | `run.sh` 校验 Java 22+（或按 class 版本动态判断） | D 段 |

当前基线（未打 patch）实测：v0.1 专项 **6 项失败**——事件级指标信息、金标准逐样本、Java schema、Java 维度、演示态源码、run.sh 门槛；事件级静态关键字与动态探针为警告，另有 UI 结构数字警告。打 patch 并重编译后应为 **0 失败**（结构数字警告可接受，记入遗留）。

## 2. 拿到 patch 后：干净克隆 → 应用 → 检查

### 2.1 建干净克隆并锁定基线

```bash
git clone <仓库地址> /tmp/cinnabar-v01
cd /tmp/cinnabar-v01
git fetch --all
git checkout <开发给出的基线 commit>
git status --short                 # 必须为空
git rev-parse HEAD                 # 记录，写进验收单
sha256sum /path/to/v0.1.patch      # 记录 patch 指纹
```

不要在当前工作区直接打 patch；验收必须在与开发基线一致的干净克隆上做。

### 2.2 试应用与正式应用

单文件 diff：

```bash
git apply --check --verbose /path/to/v0.1.patch   # 只检查，不改文件
git apply /path/to/v0.1.patch
```

patch 系列（`git format-patch` 产物）：

```bash
git am --3way /path/to/0001-*.patch /path/to/0002-*.patch
```

冲突处理：`git apply --abort` 或 `git am --abort` 回退，记录冲突文件与上下文，退回开发重出 patch；**验收阶段不手工合并业务代码**。

### 2.3 应用后先核对改动面

```bash
git status --short
git diff --stat HEAD
git diff --check HEAD          # 空白/冲突标记
git diff HEAD -- data bin/Cinnabar | head -50
```

- patch 不应改 `bin/Cinnabar/net/globalquake`（除 `ai/` 编译产物）、`libs/*.jar`、生成资产的内容。
- 若 patch 改了 `ai-java/src/**`：必须重新编译，否则运行的是旧 class（见 2.4）。
- 若 patch 改了 `ai/config.py`、特征或模型：必须带**重新导出**的 `ai/model_weights/*.json` 与 `bin/Cinnabar/ai/*.json`；`qa_assets_check.py` 会校验两处哈希与 scales 一致。

### 2.4 重编译 AI 类（Java 22+）

```bash
java -version        # 必须 >=22
javac -version       # 必须 >=22
javac -cp 'libs/*' -d bin/Cinnabar ai-java/src/net/globalquake/ai/*.java
```

验证：`qa_env_check.py` 显示 7 个源文件均有 class、class major 66；`qa_v01_check.py` 的“编译产物包含 schema 校验”“演示态标注（编译产物）”通过。

### 2.5 跑完整验收序列

```bash
python3 tools/qa/qa_env_check.py
python3 tools/qa/qa_assets_check.py
python3 tools/qa/qa_ai_selfcheck.py --python .venv/bin/python
python3 tools/qa/qa_v01_check.py --python .venv/bin/python
python3 tools/qa/qa_log_scan.py
./run.sh        # GUI 手工项见 SMOKE_CHECKLIST 第 3 节
```

退码约定：`qa_v01_check.py` 0=无失败、1=有失败；`qa_ai_selfcheck.py` 2=缺 numpy 未实测；`qa_log_scan.py` 2=无日志。**自动通过不等于可发布**，GUI 与在线项仍需人工。

## 3. v0.1 检查契约（脚本认这些形式）

### 3.1 事件级切分

- 代码：`ai/*.py` 出现 `event_id` / `event_key` / `split_by_event` / `事件级` / `GroupShuffleSplit` 等。
- 动态探针：临时复制 `ai/`，把 `N_TRAIN/N_VAL` 等调小后调用 `generate_train_val()`；若样本或事件对象能暴露事件 ID，则要求 train/val 的事件集合**无交集**；不暴露则记警告，需人工核对。
- 训练摘要：`ai/results/*.json` 需含事件级证据，如：

```json
{"split_unit": "event", "n_train_events": 120000, "n_val_events": 20000,
 "metrics": {"train": {"median_km": 0, "mean_km": 0, "p90_km": 0, "median_depth_km": 0},
             "val":   {"median_km": 0, "mean_km": 0, "p90_km": 0, "median_depth_km": 0}}}
```

也接受 `n_train_events`/`n_val_events`、`split_by: "event"`、`event_level: true` 等命名；指标块必须 median≤p90 且数值有限。

### 3.2 schema_version 与金标准

- `bin/Cinnabar/ai/epicenter_model.json`、`bin/Cinnabar/ai/selfcheck_samples.json` 及金标准文件的 `schema_version` 必须一致。
- 金标准逐样本，接受任一：
  1. 独立文件 `ai/golden_vectors.json`（或 `*golden*.json`），`samples[].x` + `out/expected/y`（3 维归一化输出）；
  2. 同一文件 `samples[].x` + `lat/lon/depth`（解码后坐标）；
  3. 同一文件 `samples[].x` + `err_km`；
  4. 在 `selfcheck_samples.json` 每条样本内加 `out/expected/y`。
- 判定：逐样本最大归一化偏差 ≤1e-5（或位置/误差偏差 ≤0.05km）。
- 无逐样本期望值 → **失败**；只有聚合基准 → 额外做纯 Python 1500 条前向复算，五项指标偏差 ≤0.5km。

### 3.3 Java 校验与实跑

- 源码：读取并校验 `schema_version`；`x.length`/`xArr.size()` 与 `inputDim` 显式比较；首层权重维度与 `inputDim` 比较；不得保留 `k < x.length && k < xArr.size()` 静默截断。
- 编译产物：`EpicenterAI.class` 必须包含 `schema_version` 常量，否则判定“源码改了没重编译”。
- 实跑（有 Java 22 时自动）：临时编译 harness 调 `SelfCheck.run()`，要求 `ok=true` 且 Java/Python 中位偏差 ≤3km。要求 `SelfCheck.run()` 与 `SelfCheckResult` 公共字段保持现状；若签名变更需同步验收 harness。

### 3.4 UI 与 run.sh

- 失败项：AI 界面字符串中出现 `xx.x km` 或历史基准数字（18.1/26.65/17.86/49.83/88.04/225.10/79.11/51.8/20.4）。
- 警告项：写死 `36-96-96-3`、`13 155`、`1 500`（建议改用 `architecture()`、`nParams`、`sc.n`）。
- 演示态：`AIInfoWindow/AIOverlay/AILauncher` 源码需同时含“演示”与“未接入/非实时/模拟”；对应 `.class` 也必须含该 UTF-8 文案。
- `run.sh`：`major_version < 22`、`JAVA_MIN=22` 或按 class 版本动态判断均通过；仍是 `< 17` 判失败。

## 4. 结果归档与回滚

归档：基线 commit、patch SHA256、`git diff --stat`、四条自动命令输出、`qa_v01_check` 汇总、`javac` 与 `class major`、GUI 截图/日志片段。

回滚：`git reset --hard <基线 commit>`，或直接删除 `/tmp/cinnabar-v01`；当前工作区不受影响。

## 5. 环境降级

| 缺失 | 影响 | 处理 |
| --- | --- | --- |
| 无 Java | 9.9 未验证；class 新鲜度检查仍可做 | 标“未实测”，交 Java 22 机器补测；不得放行发布 |
| 无 numpy | 事件动态探针、`qa_ai_selfcheck` 跳过；纯 Python 金标准/聚合仍执行 | 用 `--python .venv/bin/python` 或记录未验证 |
| 无 GUI | 启动、菜单、演示态“可见性”无法自动确认 | 全部标未实测；源码/class 文案通过不等于肉眼可见 |
| 无网络 | 日志网络异常属允许项 | 不断言在线功能通过 |

## 6. 常见失败处置

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| 事件动态探针“未暴露事件标识” | 生成器未提供 event_id | 要求开发补事件 ID 或说明切分依据；不得只凭静态放行 |
| 无逐样本期望值 | 未生成金标准 | 按 3.2 生成 `golden_vectors.json` |
| class 不含 schema/演示态文案 | 源码改了未重编译 | 重跑 2.4 的 javac |
| `qa_assets_check` 副本哈希不一致 | 只改了一处 JSON | 重新导出并同步 `ai/model_weights` 与 `bin/Cinnabar/ai` |
| `run.sh` 仍判 17 | patch 未含修复 | 退回 P1，不进入发布 |
