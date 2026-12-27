> **已被 [V01_ACCEPTANCE_REPORT_R2.md](V01_ACCEPTANCE_REPORT_R2.md) 取代**：本报告针对旧 patch `c74e959a…`，P2 已在 `56dc4d1b…` 修复并复验通过；保留本文件作为问题记录。

# Cinnabar v0.1 独立验收报告

## 0. 结论

**不通过（1 个 P2 阻断项）**：A 评估口径、B 的 schema/逐样本/逐层/Java 实跑、C UI、D run.sh 均通过；但 **B 的 Java 维度校验仍有缺口**：`SelfCheck` 对样本/金标准的 `x` 数组仍静默截断或补零，未显式校验长度。需修复后复测。

另有两类“未验证/范围外”：

- **部署资产未执行**（按任务约束）：`bin/Cinnabar/ai/*.json` 仍是旧版，客户端当前会加载旧模型/旧样本；本次用 `ai/model_weights` + 临时 classpath 资源验证代码，不代表已部署。
- **GUI 未实测**：无图形界面，UI 只验证源码与编译产物中的文案/动态绑定，未肉眼确认布局与可见性。

## 1. 验收对象与环境

| 项 | 值 |
| --- | --- |
| 工作区 | `/workspace/CinnabarProject-0291owhe`（未改业务代码） |
| 干净克隆 | `/tmp/cinnabar-v01-accept` |
| 基线 commit | `361310e77a46b29eaa0baadcf250315ad402ede8`（main，Initial commit） |
| patch | `/home/trae/team-build/cinnabar-v0.1.patch`（24 文件） |
| patch SHA256 | `c74e959a500a5cfdfc68cf621122c7738c0e8145f7c5f9d0a4dc67f8bb434f78` |
| JDK | Temurin **22.0.2**，下载到 `/tmp/jdk22`（未安装/未使用非 22 JDK 覆盖 class） |
| Python / numpy | 3.13.5 / 2.5.3（`/tmp/qa-venv`） |
| 编译 | `javac -cp 'bin/Cinnabar:libs/*' -d bin/Cinnabar ai-java/src/net/globalquake/ai/*.java`，退出码 0，产物 major 66 |

应用过程：`git apply --check` 退出 0 → `git apply` 成功（20 改 + 4 新增）→ `git diff --check` 无空白/冲突 → `python3 -m py_compile ai/*.py` 通过 → `bash -n run.sh build.sh` 通过。

> 工具修正：验收中发现旧文档/脚本里的 `javac -cp 'libs/*'` 缺少 `bin/Cinnabar`，会报“程序包 net.globalquake.client.main 不存在”；已把 [V01_ACCEPTANCE.md](V01_ACCEPTANCE.md)、[SMOKE_CHECKLIST.md](SMOKE_CHECKLIST.md) 与脚本提示改为 `-cp 'bin/Cinnabar:libs/*'`。这是 QA 工具缺陷，非 patch 缺陷。

## 2. 逐项结果

### A. 评估口径（通过）

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 事件级切分代码 | 通过 | `ai/generator.py:split_catalog`、`ai/train.py:89` 事件级切分 |
| 事件级动态探针 | 通过 | 真实目录 15,914 事件 → train 11,930 / val 1,591 / region 2,393；记录级分区完整，三类集合无记录丢失/重复 |
| 事件级指标信息 | 通过 | `ai/results/training_summary.json`：`split.strategy=event_holdout+region_holdout`、`events_train/val/val_region` |
| 指标格式 | 通过 | `train/val/val_regions` 均含 median/mean/p90/p99/depth，排序合理 |

指标读数：train 中位 17.57km / val 17.92km / val_regions 17.94km；P90 51.1/53.4/52.9km；深度中位 8.6/8.8/9.9km。

> 说明：目录中有 50 组重复经纬度（不同事件同坐标），探针按“记录级多重集分区”判定，不视为事件泄漏。

### B. schema_version、金标准与 Java 一致性（1 项失败）

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| schema_version 与模型绑定 | 通过 | model=1、selfcheck=2、golden=1（独立协议）；`trained_at/n_params/input_dim/hidden_sizes` 与模型一致 |
| 逐样本金标准 | 通过 | 1,500 条：`|Δout|max=5.04e-07`（限 1e-5）、`|Δerr|max=0.0002km`（限 0.002km） |
| 逐层金标准 | 通过 | 6 条向量 × 4 层，最大容差占用率 **0.142**（≤1） |
| 聚合复算 | 通过 | 1,500 条，最大偏差 0.0001km（容差 0.5km） |
| Java schema_version（静态） | 通过 | `EpicenterAI.SCHEMA_VERSION=1`，加载时校验并抛异常 |
| **Java 维度校验（静态）** | **失败** | 见 2.1 |
| 编译产物含 schema | 通过 | 重编译后 `EpicenterAI.class` 含 `schema_version` |
| Java 自检实跑 | 通过 | n=1500，perSample=true，`|Δout|max=5.04e-07`，`|Δerr|max=0.0002km`，golden=6、占用率 0.142，Java/Python 中位均 48.94km |

> Java 自检使用临时 classpath 资源目录（`ai/model_weights` 的模型/样本/金标准），未复制到 `bin/Cinnabar/ai`。

#### 2.1 阻断项：SelfCheck 维度校验仍为静默截断/补零（P2）

位置：

- 自检样本：克隆内 `ai-java/src/net/globalquake/ai/SelfCheck.java:95-98`
- 金标准向量：克隆内 `ai-java/src/net/globalquake/ai/SelfCheck.java:196-199`

```java
JsonArray xArr = s.getAsJsonArray("x");
double[] x = new double[ai.inputDim];
for (int k = 0; k < x.length && k < xArr.size(); k++) {
    x[k] = xArr.get(k).getAsDouble();
}
```

问题：`EpicenterAI.forwardLayers` 虽校验 `x.length != inputDim`，但 SelfCheck 先按 `inputDim` 新建数组，JSON 中 `x` 少值被补 0、多值被截断，永远不会触发 forward 的校验；也未处理 `xArr == null`。

影响：
- 样本 `x` 多于 36：多余值被忽略，若前 36 维正确，可能“通过”格式错误的文件；
- 样本 `x` 少于 36：补零后通常误差变大，只得到 `ok=false` 的误差信息，而不是明确的维度错误；
- 金标准 `x` 同理，属于 v0.1 “维度校验修复”未闭环。

建议修复（开发侧）：在分配数组前判断样本/向量索引与长度，例如
`if (xArr == null || xArr.size() != ai.inputDim) return SelfCheckResult.failed("自检样本 #i x 维度 ...");`，金标准返回 `Golden.failed("金标准第 i 条 x 维度 ...")`。修复后重跑 `qa_v01_check.py` 与 Java 自检。

### C. UI 精度数字与演示态（通过）

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 硬编码精度数字 | 通过 | AI 界面字面量无 `xx.x km`、无 18.1/49.83 等历史基准数字 |
| 动态数据绑定 | 通过 | 引用 `architecture()`、`nParams`、`trainMedianKm`、`valMedianKm`、`javaMedianKm`、`pyMedianKm`、`sc.n/sc.ok`、`trainedAt` |
| 演示态（源码） | 通过 | `AIInfoWindow.java:381` 页脚“离线演示 · 未接入实时数据”；`AIOverlay.java:124` 地图状态条同文案 |
| 演示态（编译产物） | 通过 | 重编译后 AI 界面 class 含“演示/未接入”UTF-8 常量 |

结构/参数/样本数已改为动态（`architecture()` / `nParams` / `sc.n`），未再发现写死 36-96-96-3、13 155、1 500。

### D. run.sh（通过）

- 按 `AILauncher.class` 第 7–8 字节计算 class major，推导 `min_java = major - 44`，并兼容 `JAVA_HOME`、`1.x` 与 `22-ea` 后缀；`bash -n` 通过。
- 当前 class major 66 → 最低 Java 22，不再放行 17–21。

### 其它自动检查

| 命令 | 结果 | 说明 |
| --- | --- | --- |
| `qa_env_check.py` | 通过 20 / 失败 0 / 警告 2 | 有 JDK22+numpy 时全通过；警告为 `data/` 被跟踪（63 文件）、2 个 `.bak` 入库（均为既有问题） |
| `qa_assets_check.py` | 通过 17 / 失败 1 / 警告 1 | 唯一失败为“AI 部署副本一致性”：`ai/model_weights` 新、`bin/Cinnabar/ai` 旧。**属任务明确排除的部署范围**，不判 patch 失败；警告为 `version.properties` 占位符 |
| `qa_ai_selfcheck.py --baseline ai/model_weights/selfcheck_samples.json` | 通过 6 / 失败 0 | 复算中位 48.938420km、均值 87.575908km、P90 223.739288km、深度中位 81.926386km，与基线偏差 0.000000km |
| `qa_log_scan.py` | 通过 4 / 失败 0 | 仅离线网络异常（域名解析 163、超时 102、服务器断开 4）；**日志来自基线仓库，不是本次 patch 运行产生**，不能作为启动通过证据 |

## 3. 观察项（非阻断，建议确认）

1. **口径叙事**：README 称旧 val 18.1km 因事件泄漏“偏乐观”，但修正后事件级 val 为 17.92km，仅低 0.2km；新数据不足以支撑“18.1 主要来自泄漏”的强表述。真正跨分布退化仍体现在合成自检 48.94km。建议改口径为“事件级切分后同分布 val≈17.9km，与旧 18.1km 接近；跨分布以 48.9km 为准”，避免对外误读。
2. `val_regions` 17.94km 与 val 几乎相同；README 已解释输入平移不变，建议在 UI/文档继续强调它不等于真实跨区域泛化。
3. `data/` 63 个运行期文件仍被 Git 跟踪、2 个 `.bak` 入库、`version.properties` 仍为 `@project.version@`（均为既有问题，建议后续版本清理）。
4. 部署：patch 未包含 `bin/Cinnabar/ai/*.json` 与重编译后的 `.class`。发布前必须按范围外流程部署资产并用 Java 22 重编译/打包，否则客户端仍加载旧模型、Java 端仍跑旧逻辑。

## 4. 复现命令

```bash
# 基线克隆与 patch
git clone <repo> /tmp/cinnabar-v01-accept
cd /tmp/cinnabar-v01-accept && git checkout 361310e77a46b29eaa0baadcf250315ad402ede8
git apply --check /home/trae/team-build/cinnabar-v0.1.patch
git apply /home/trae/team-build/cinnabar-v0.1.patch

# Java 22 重编译（仅 clone；不覆盖工作区 .class）
PATH=/tmp/jdk22/bin:$PATH javac -cp 'bin/Cinnabar:libs/*' -d bin/Cinnabar \
  ai-java/src/net/globalquake/ai/*.java

# 验收
cd /workspace/CinnabarProject-0291owhe
PATH=/tmp/jdk22/bin:$PATH /tmp/qa-venv/bin/python tools/qa/qa_env_check.py --repo /tmp/cinnabar-v01-accept
python3 tools/qa/qa_assets_check.py --repo /tmp/cinnabar-v01-accept
/tmp/qa-venv/bin/python tools/qa/qa_ai_selfcheck.py --repo /tmp/cinnabar-v01-accept \
  --baseline ai/model_weights/selfcheck_samples.json --python /tmp/qa-venv/bin/python
PATH=/tmp/jdk22/bin:$PATH /tmp/qa-venv/bin/python tools/qa/qa_v01_check.py \
  --repo /tmp/cinnabar-v01-accept --python /tmp/qa-venv/bin/python
python3 tools/qa/qa_log_scan.py --repo /tmp/cinnabar-v01-accept
```

证据日志：[env](computer:///workspace/CinnabarProject-0291owhe/tools/qa/v01-evidence/env-check.txt)、[assets](computer:///workspace/CinnabarProject-0291owhe/tools/qa/v01-evidence/assets-check.txt)、[AI](computer:///workspace/CinnabarProject-0291owhe/tools/qa/v01-evidence/ai-selfcheck.txt)、[v0.1](computer:///workspace/CinnabarProject-0291owhe/tools/qa/v01-evidence/v01-check.txt)、[logs](computer:///workspace/CinnabarProject-0291owhe/tools/qa/v01-evidence/log-scan.txt)。

## 5. 放行建议

- **修复 2.1 的 SelfCheck 维度校验**（P2）→ 重新出 patch/补丁 → 在干净克隆重跑本报告第 4 节命令，`qa_v01_check` 应为 0 失败。
- 修复后按范围外流程**部署 `ai/model_weights` 到 `bin/Cinnabar/ai`** 并用 Java 22 重编译 AI 类，再执行 GUI 冒烟（演示态文案可见、AI 窗口指标与自检状态）与一次真实启动日志扫描，才能判定可发布。
