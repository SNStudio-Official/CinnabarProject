# Cinnabar v0.1 复验报告（patch 56dc4d1b）

> 本报告取代 [V01_ACCEPTANCE_REPORT.md](V01_ACCEPTANCE_REPORT.md) 的结论；上一版失败项已修复。

## 0. 结论

**代码 patch 验收通过**：`qa_v01_check` 17 项全过（上次 16 通过 / 1 失败），P2 维度校验已闭环，三条绕过路径均返回明确维度错误；A–D 全过。`qa_env_check`、`qa_ai_selfcheck`、`qa_log_scan` 与上次同结论；`qa_assets_check` 仍仅“部署副本不一致”失败，属本次明确排除的部署范围。

**但尚不能直接发布**：`bin/Cinnabar/ai/*.json` 仍是旧资产，仓库内 `.class` 未更新（本次只在临时克隆用 Java 22 重编译），GUI 与在线运行未实测。发布前动作见第 5 节。

## 1. 验收对象与 SHA256

| 项 | 值 |
| --- | --- |
| patch | `/home/trae/team-build/cinnabar-v0.1.patch` |
| **SHA256 实测** | `56dc4d1b8e214fbfb1c3df191d891b7ed5205b01d4e062beb05d41bc994c8067` |
| **与开发声明比对** | **一致** |
| 基线 commit | `361310e77a46b29eaa0baadcf250315ad402ede8`（main） |
| 干净克隆 | `/tmp/cinnabar-v01-accept2`（新建，非上次目录） |
| 应用 | `git apply --check` 退出 0 → `git apply` 成功，24 文件（20 改 + 4 新增），`git diff --check` 无问题 |
| 编译 | JDK 22.0.2，`javac -encoding UTF-8 -cp 'bin/Cinnabar:libs/*' -d bin/Cinnabar ai-java/src/net/globalquake/ai/*.java`，退出 0，`AILauncher.class` major 66 |
| 其它 | `py_compile ai/*.py`、`bash -n run.sh build.sh` 均通过；未覆盖工作区 `.class`，未部署资产 |

变更范围与开发描述一致：`SelfCheck.java` 新增样本/金标准的严格维度判断，`README.txt` 重写评估口径；其余为上一版已有内容。

## 2. 复验重点

### 2.1 P2 维度校验：三条绕过路径均被明确拒绝（PASS）

在同一编译产物上，用临时 classpath 资源分别构造异常样本/金标准，直接调用 `SelfCheck.run()`：

| 用例 | `ok` | 返回信息 | 判定 |
| --- | --- | --- | --- |
| 正常资源（对照组） | true | `逐样本 |Δout|max=5.04e-07…；逐层金标准 6 条通过(最大容差占用 0.14)` | 正常通过 |
| 样本缺 `x` | false | `样本 #0 特征维度不符: 期望 36, 实际 null` | 明确错误，非静默 |
| 样本 `x` 截断为 35 | false | `样本 #0 特征维度不符: 期望 36, 实际 35` | 明确错误，非静默 |
| 金标准 `x` 截断为 30 | false | `…；金标准向量 #0 特征维度不符: 期望 36, 实际 30` | 明确错误，非静默 |

代码位置（克隆内 `SelfCheck.java`）：样本 97–100 行、金标准 203–206 行，均先判 `xArr == null || xArr.size() != ai.inputDim` 再分配/填充。三种异常均不再出现补零、截断或 NPE 笼统失败。

### 2.2 A–D 专项（17 通过 / 0 失败 / 0 警告）

| 段落 | 结果 | 关键证据 |
| --- | --- | --- |
| A 评估口径 | 通过（4/4） | 真实目录 15,914 事件 → train 11,930 / val 1,591 / region 2,393；`split.strategy=event_holdout+region_holdout`；三档指标 median/mean/p90/p99/depth 完整且排序合理 |
| B schema/金标准/Java | 通过（8/8） | model=1、selfcheck=2、golden=1，模型指纹一致；1,500 条 `|Δout|max=5.04e-07`、`|Δerr|max=0.0002km`；6 条×4 层容差占用率 0.142；Java 实跑 n=1500、perSample=true、golden=6，Java/Python 中位均 48.94km |
| C UI 标注 | 通过（4/4） | 无硬编码精度数字；绑定 `architecture()/nParams/trainMedianKm/valMedianKm/javaMedianKm` 等；源码与重编译 class 均含“离线演示 · 未接入实时数据” |
| D run.sh | 通过（1/1） | 按 `AILauncher.class` major 推导最低 Java 22，兼容 `JAVA_HOME` 与版本后缀，`bash -n` 通过 |

### 2.3 其它脚本与上次对比

| 命令 | 本次 | 上次 | 差异 |
| --- | --- | --- | --- |
| `qa_env_check.py` | 20 通过 / 0 失败 / 2 警告 | 20/0/2 | 一致；警告仍是 `data/` 63 文件被跟踪、2 个 `.bak` 入库 |
| `qa_assets_check.py` | 17 通过 / 1 失败 / 1 警告 | 17/1/1 | 一致；唯一失败是 `bin/Cinnabar/ai` 未部署新资产（范围外），警告为 `version.properties` 占位符 |
| `qa_ai_selfcheck.py` | 6 通过 / 0 失败 | 6/0 | 一致；复算与基线偏差 0.000000km |
| `qa_log_scan.py` | 4 通过 / 0 失败 | 4/0 | 一致；仅离线网络异常，**日志仍来自基线仓库，非本次 patch 运行产生** |

### 2.4 README 新表述与实测数字（一致）

| README 声称 | 实测 | 判定 |
| --- | --- | --- |
| 目录 16,309 条、深度 ≤200km 15,914 条 | CSV 16,310 行含表头；`events_total=15914` | 一致 |
| 训练中位 17.6km / P90 51.1km | 17.5696 / 51.1196 | 一致 |
| 验证中位 17.9 / P90 53.4 / 深度 8.8km | 17.9202 / 53.3847 / 8.7536 | 一致 |
| 留出区域中位 17.9 / P90 52.9 / 深度 9.9km | 17.9441 / 52.9401 / 9.8912 | 一致 |
| 与旧 18.1km 仅差约 0.2km | 18.1 − 17.92 ≈ 0.18km | 一致 |
| 自检 48.9 / 87.6 / 223.7 / 476.5 / 81.9km | 48.9384 / 87.5759 / 223.7393 / 476.4778 / 81.9264 | 一致（四舍五入） |
| 跨分布以 48.9 为准、不可与 17.9 混用 | 与自检基线一致 | 一致 |
| 旧格式兼容、部署后切换三档指标 | 代码路径与部署说明相符（部署未执行） | 代码层面一致 |

口径重写比上一版准确：明确“事件级泄漏实际影响仅约 0.2km，真正问题是此前未评估未见事件”，不再把 18.1 全部归因于泄漏。

## 3. 观察项（非阻断）

1. **构建文档版本口径**：README“源码构建”与 `build.sh` 提示仍写“JDK 17+”，而当前发布产物与 `run.sh` 实际要求 Java 22；虽注释说明“产物 class 版本由本机 javac 决定”，仍易误解。建议统一为“建议 JDK 22+，低版本编译产物会降低运行门槛但不代表已验证”。
2. **既有仓库卫生**：`data/` 63 个运行期文件被跟踪、2 个 `.bak` 入库、`version.properties` 占位符，均非本次 patch 引入。
3. **日志证据局限**：`qa_log_scan` 通过只代表历史日志无新异常类别，不能替代本次启动冒烟。

## 4. 未验证 / 范围外

- **资产部署未执行**（按约束）：客户端仍加载旧 `bin/Cinnabar/ai`，旧样本走 schema 1 兼容路径，界面显示旧口径。
- **仓库 `.class` 未更新**：只在 `/tmp/cinnabar-v01-accept2` 重编译；补丁本身不含 class。
- **GUI 未实测**：无图形界面，演示态文案可见性、AI 窗口三档指标与直方图未肉眼确认。
- **在线运行未实测**：未连接 `server.globalquake.net`，实时预警/网络行为未验证。

## 5. 发布前还需做什么

1. **部署资产**：将 `ai/model_weights/{epicenter_model,selfcheck_samples,golden_vectors}.json` 复制到 `bin/Cinnabar/ai/`；复制后重跑 `qa_assets_check.py`，确认“部署副本一致性”转通过。
2. **Java 22 构建产物**：在发布机用 JDK 22 执行 `./build.sh`（或等价 javac），覆盖 `bin/Cinnabar/net/globalquake/ai/*.class`，再用 `qa_env_check.py` 确认 major 66 与 Java 门槛一致。
3. **GUI 手工项**：按 `SMOKE_CHECKLIST.md` 第 3/9 节确认主窗口、地图、菜单、AI 信息窗口三档指标/自检状态、两处“离线演示 · 未接入实时数据”、显示开关与持久化。
4. **在线启动与日志**：真实启动一次，确认日志无 `UnknownHostException` 之外的 ERROR/WARN，并跑 `qa_log_scan.py` 扫描新日志。
5. **回归记录**：保留本次 `qa_v01_check` 17/0 与三条维度探针输出作为发布基线。

## 6. 复现命令

```bash
# 1) 干净克隆 + SHA 校验 + 应用
git clone <repo> /tmp/cinnabar-v01-accept2
cd /tmp/cinnabar-v01-accept2 && git checkout 361310e77a46b29eaa0baadcf250315ad402ede8
sha256sum /home/trae/team-build/cinnabar-v0.1.patch   # 应为 56dc4d1b…
git apply --check /home/trae/team-build/cinnabar-v0.1.patch && git apply /home/trae/team-build/cinnabar-v0.1.patch

# 2) Java 22 重编译（仅克隆）
PATH=/tmp/jdk22/bin:$PATH javac -encoding UTF-8 -cp 'bin/Cinnabar:libs/*' \
  -d bin/Cinnabar ai-java/src/net/globalquake/ai/*.java

# 3) 全套检查
cd /workspace/CinnabarProject-0291owhe
PATH=/tmp/jdk22/bin:$PATH /tmp/qa-venv/bin/python tools/qa/qa_env_check.py --repo /tmp/cinnabar-v01-accept2
python3 tools/qa/qa_assets_check.py --repo /tmp/cinnabar-v01-accept2
/tmp/qa-venv/bin/python tools/qa/qa_ai_selfcheck.py --repo /tmp/cinnabar-v01-accept2 \
  --baseline ai/model_weights/selfcheck_samples.json --python /tmp/qa-venv/bin/python
PATH=/tmp/jdk22/bin:$PATH /tmp/qa-venv/bin/python tools/qa/qa_v01_check.py \
  --repo /tmp/cinnabar-v01-accept2 --python /tmp/qa-venv/bin/python
python3 tools/qa/qa_log_scan.py --repo /tmp/cinnabar-v01-accept2
```

维度探针：在 `-cp` 中加入临时资源目录 `ai/` 后运行 `DimensionProbe`，分别删除 `samples[0].x`、截断为 35、截断 `vectors[0].x` 为 30。

## 7. 证据

- [环境检查](computer:///workspace/CinnabarProject-0291owhe/tools/qa/v01-evidence-r2/env-check.txt)
- [资源检查](computer:///workspace/CinnabarProject-0291owhe/tools/qa/v01-evidence-r2/assets-check.txt)
- [AI 自检](computer:///workspace/CinnabarProject-0291owhe/tools/qa/v01-evidence-r2/ai-selfcheck.txt)
- [v0.1 专项](computer:///workspace/CinnabarProject-0291owhe/tools/qa/v01-evidence-r2/v01-check.txt)
- [日志扫描](computer:///workspace/CinnabarProject-0291owhe/tools/qa/v01-evidence-r2/log-scan.txt)
- [维度绕过探针](computer:///workspace/CinnabarProject-0291owhe/tools/qa/v01-evidence-r2/dimension-probe.txt)
