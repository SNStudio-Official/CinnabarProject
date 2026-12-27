# Cinnabar 发布前冒烟测试清单

> 适用：Cinnabar（GlobalQuake 汉化 + AI 震中预测增强）每次版本交付前的回归。
> 配套脚本位于 `tools/qa/`，只依赖标准库（AI 自检额外需要 `numpy`），不引入测试框架、不改动业务代码。

| 项目 | 内容 |
| --- | --- |
| 版本 / 提交 |  |
| 测试人 / 日期 |  |
| 测试环境（OS / Java / Python） |  |
| 结论（通过 / 有条件通过 / 不通过） |  |

标记：`✅ 通过`　`❌ 失败`　`⚠️ 警告（需人工确认）`　`⏭️ 未验证（环境受限）`　`— 不适用`

---

## 0. 工具与退出码

| 脚本 | 用途 | 命令 | 退出码 |
| --- | --- | --- | --- |
| `qa_env_check.py` | Java/Python/numpy、关键资产、jar、编译产物、data 可写性 | `python3 tools/qa/qa_env_check.py` | 0 通过 / 1 失败 |
| `qa_assets_check.py` | CSV 表头、GeoJSON、字体内部名、走时表、AI JSON 一致性 | `python3 tools/qa/qa_assets_check.py` | 0 通过 / 1 失败 |
| `qa_ai_selfcheck.py` | 复算 `ai/export_selfcheck.py` 并与仓库基准比对 | `python3 tools/qa/qa_ai_selfcheck.py` | 0 通过 / 1 失败 / 2 缺依赖未实测 |
| `qa_v01_check.py` | v0.1 专项：事件级切分、指标格式、schema/金标准、UI 标注、run.sh 门槛（动态探针需 numpy） | `python3 tools/qa/qa_v01_check.py` | 0 通过 / 1 失败 |
| `qa_log_scan.py` | 扫描 `data/logs` 最新日志，区分离线网络异常与真实异常 | `python3 tools/qa/qa_log_scan.py` | 0 通过 / 1 可疑 / 2 无日志 |

建议顺序：`qa_env_check` → `qa_assets_check` → `qa_ai_selfcheck` → `qa_v01_check` → 启动程序 → 手工界面项 → `qa_log_scan`。
所有命令均在**仓库根目录**执行。`qa_*` 脚本支持 `--repo <路径>` 指向其他检出目录。
若使用虚拟环境提供 numpy，请用同一个解释器运行环境检查与 AI 自检（例如 `/path/to/.venv/bin/python tools/qa/qa_env_check.py`），否则环境检查会按系统 Python 报告 numpy 缺失。

---

## 1. 前置检查（每次发布）

| # | 检查项 | 执行方式 | 判定标准 | 结果 |
| --- | --- | --- | --- | --- |
| 1.1 | 工作区干净、处于正常分支 | `git status`、`git symbolic-ref -q HEAD` | 无未提交改动；不处于 detached HEAD |  |
| 1.2 | AI 权重来源合规 | 确认权重由 `ai/export.py` 生成 | 未手工编辑 `ai/*.json`、`bin/Cinnabar/ai/*.json` |  |
| 1.3 | 训练产物与部署副本一致 | `qa_assets_check.py`（“部署副本一致性”） | 两处 JSON 的 SHA256 相同 |  |
| 1.4 | 运行期状态未入库 | `git ls-files data \| wc -l` | 结果为 0（当前仓库为 63，见附录 A） |  |
| 1.5 | 无备份文件入库 | `git ls-files '*.bak'` | 无输出（当前有 2 个，见附录 A） |  |

---

## 2. 环境与启动前（自动）

| # | 检查项 | 执行方式 | 判定标准 | 结果 |
| --- | --- | --- | --- | --- |
| 2.1 | Java 运行时版本 | `qa_env_check.py` | ≥ **22**（由 `AILauncher.class` major 66 推算；17–21 会在启动时抛 `UnsupportedClassVersionError`） |  |
| 2.2 | javac（仅重编译时需要） | `qa_env_check.py` | 若存在则 ≥22；只运行不重编译时缺 javac 仅警告 |  |
| 2.3 | Python 版本 | `qa_env_check.py` | ≥3.9 |  |
| 2.4 | numpy 可用 | `qa_env_check.py` | ≥1.24；缺失只影响 AI 训练/自检，不影响已打包客户端启动 |  |
| 2.5 | 关键数据资产齐全 | `qa_env_check.py` | polygons / polygons_converted / cities / faults / fonts / sounds / travel_table / ai / logo 全部齐全且非空壳 |  |
| 2.6 | 依赖 jar 完整 | `qa_env_check.py` | `libs/*.jar` 均为可读 zip，关键依赖 gson/opencsv/commons-math3/geojson-jackson/jackson-databind/tinylog 存在 |  |
| 2.7 | AI 编译产物完整 | `qa_env_check.py` | 7 个 `.java` 均有 `.class`，class major 统一为 66 |  |
| 2.8 | 启动入口正确 | `qa_env_check.py` | `run.sh` 通过 `net.globalquake.ai.AILauncher` 启动，且有 `+x` |  |
| 2.9 | `data/` 可写 | `qa_env_check.py` | 可在 `data/` 创建临时文件 |  |
| 2.10 | `run.sh` 版本门槛隐患 | `qa_env_check.py`（警告） | 记录警告；仅有 Java 17–21 的机器不可发布（见附录 A-1） |  |

---

## 3. 启动冒烟（手工，GUI）

在仓库根目录执行 `./run.sh`。**每项均需实际操作并观察，不以“进程没报错”代替。**

| # | 检查项 | 执行方式 | 判定标准 | 结果 |
| --- | --- | --- | --- | --- |
| 3.1 | 启动到主窗口 | `./run.sh`，计时 | 30 秒内出现主窗口，标题含 “Cinnabar” |  |
| 3.2 | 启动无类/依赖错误 | 观察终端输出 + `data/logs/gq-errors/latest.log` | 无 `UnsupportedClassVersionError`、`NoClassDefFoundError`、`ClassNotFoundException` |  |
| 3.3 | 地图渲染 | 观察主界面地图 | 世界地图、国界、海岸线正常；无空白/花屏 |  |
| 3.4 | 图层开关 | 依次开关城市、断层、板块等图层 | 每次切换后地图正确刷新，无异常堆栈 |  |
| 3.5 | 菜单完整 | 逐个打开“文件/视图/选项/帮助”等菜单 | 菜单可展开；各项为简体中文，无乱码、无英文残留（品牌名除外） |  |
| 3.6 | 中文字体 | 观察菜单、对话框、城市名 | 中文正常显示，**无方块/缺字**；粗体标题正常 |  |
| 3.7 | AI 菜单装配 | 打开“选项”菜单 | 存在 “AI 震中预测窗口”“地图 AI 状态条” 两个勾选项（AILauncher 装配成功） |  |
| 3.8 | AI 信息窗口 | 默认启动自动弹出；或从“选项”勾选打开 | 窗口标题 “Cinnabar AI — 震中预测引擎”；显示网络结构 36→96→96→3、参数量 13,155 |  |
| 3.9 | AI 引擎状态 | 看 AI 信息窗口状态区 | 显示“AI 引擎就绪”，非“加载中/不可用” |  |
| 3.10 | AI 自检（Java 端） | AI 信息窗口“Java 端自检验证”区 | 状态“通过 ✓”；样本 1,500；Java 实测中位与 Python 基准偏差 ≤3km（历史约 0.0km） |  |
| 3.11 | AI 状态条 | 看地图角落 | 显示 AI 状态与自检中位误差；开关可隐藏/显示 |  |
| 3.12 | 设置持久化 | 修改 AI 窗口/状态条开关与融合权重，重启 | 设置被记住（`data/ai.properties`），重启后状态一致 |  |
| 3.13 | 声音与预警对话框 | 触发测试预警/提示音（若版本提供入口） | 声音可播放；对话框中文正常；无异常堆栈 |  |
| 3.14 | 正常退出 | 关闭主窗口 | 进程退出，无残留窗口；日志无新增异常 |  |

> 离线说明：沙箱/内网环境连不上 `server.globalquake.net` 属预期，日志出现 `UnknownHostException` / `SocketTimeoutException` / `EOFException` 不算失败；但界面必须仍可用（地图、菜单、AI 窗口正常）。

---

## 4. 资源与汉化回归（自动 + 抽查）

| # | 检查项 | 执行方式 | 判定标准 | 结果 |
| --- | --- | --- | --- | --- |
| 4.1 | CSV 表头与解析列名匹配 | `qa_assets_check.py` | `geonames_cities.csv` 含 `名称/人口/坐标`，分隔符 `;`；`country-capital...csv` 为预期 6 列 |  |
| 4.2 | 城市数据值合法 | `qa_assets_check.py` | 147,043 行全部列数一致；人口为整数；坐标为合法 `纬度, 经度` |  |
| 4.3 | 汉化覆盖率 | `qa_assets_check.py` | `国家（中文）` 中文覆盖 ≥95%（当前 100%）；首都表国家/首都中文覆盖 100% |  |
| 4.4 | GeoJSON 可解析 | `qa_assets_check.py` | polygons（3）、polygons_converted（6）、faults（1）均为合法 FeatureCollection，几何完整，抽样坐标合法 |  |
| 4.5 | 字体内部家族名 | `qa_assets_check.py` | 内部 name 表家族为 `Noto Sans CJK SC`，字重 Regular/Bold；cmap 含 `中/震/级` 字形 |  |
| 4.6 | 走时表可加载 | `qa_assets_check.py` + 启动日志 | `travel_table.dat` 为 Java 序列化 `TauPTravelTable`（ak135）；日志出现 `Loaded travel time table velocity model: 'ak135'` |  |
| 4.7 | AI 模型结构 | `qa_assets_check.py` | 36→96→96→3，权重/偏置形状正确，13,155 参数，无 NaN/Inf |  |
| 4.8 | 缩放参数两端一致 | `qa_assets_check.py` | 模型/样本 scales 与 `ai/config.py`、`ai/features.py` 完全一致（250/60/250/700/12/110.574/111.32） |  |
| 4.9 | 城市搜索 | 界面搜索框输入中文城市名（如“北京”）和英文名 | 均能返回合理结果，崩溃为失败 |  |
| 4.10 | 国家/首都名称显示 | 地图或信息面板查看 | 显示中文国家名、首都名，无乱码 |  |

---

## 5. AI 自检（自动）

| # | 检查项 | 执行方式 | 判定标准 | 结果 |
| --- | --- | --- | --- | --- |
| 5.1 | 样本集结构 | `qa_ai_selfcheck.py`（无需 numpy） | `selfcheck_samples.json` 为 1,500 条、x 维度 36、seed=20260833、基准指标完整 |  |
| 5.2 | Python 复算与基线一致 | `qa_ai_selfcheck.py`（需 numpy） | 五项基准偏差 ≤0.5km（本次实测最大 0.000025km） |  |
| 5.3 | 复算不改仓库资产 | 同上 | 脚本在临时目录运行，`git status` 不出现 `ai/*.json` 改动 |  |
| 5.4 | Java 端推理一致 | 见 3.10（GUI 内 Java 自检） | 偏差 ≤3km，状态“通过 ✓” |  |
| 5.5 | 权重/样本部署一致 | `qa_assets_check.py` | `bin/Cinnabar/ai` 与 `ai/model_weights` SHA256 相同 |  |
| 5.6 | 训练参数变更后的同步 | 若本版改过 `ai/config.py` 或特征工程 | 必须重新 `python3 ai/export.py` + `export_selfcheck.py`；4.8/5.2 均通过 |  |

缺 numpy 时的降级方式（脚本会打印同样内容）：

```bash
python3 -m pip install -r ai/requirements.txt
# 若系统 Python 受 PEP 668 管理：
python3 -m venv .venv && .venv/bin/pip install -r ai/requirements.txt
.venv/bin/python tools/qa/qa_ai_selfcheck.py
# 或指定已有环境：
python3 tools/qa/qa_ai_selfcheck.py --python /path/to/venv/bin/python
```

---

## 6. 日志检查（自动）

| # | 检查项 | 执行方式 | 判定标准 | 结果 |
| --- | --- | --- | --- | --- |
| 6.1 | 日志可读 | `qa_log_scan.py` | 找到 `data/logs/*/latest.log`（或无 latest 时最新非空日志） |  |
| 6.2 | 允许的离线异常 | `qa_log_scan.py` | 仅 `UnknownHostException`（官方域名）/`SocketTimeoutException`/`ConnectException`/`NoRouteToHostException`/服务器连接 `EOFException` |  |
| 6.3 | 无高危异常 | `qa_log_scan.py` | 无 `UnsupportedClassVersionError`、`NoClassDefFoundError`、`ClassNotFoundException`、`FontFormatException`、`FileNotFoundException`、`ExceptionInInitializerError`、`OutOfMemoryError`、“AI 引擎不可用” |  |
| 6.4 | 无其它 ERROR/WARN | `qa_log_scan.py` | 除允许项外无 ERROR/WARN/Exception；有则按样例定位 |  |
| 6.5 | 历史日志抽查（可选） | `qa_log_scan.py --all` | 只用于发现重复问题；历史日志异常不直接判本版失败 |  |

---

## 7. 打包与入库（发布前）

| # | 检查项 | 执行方式 | 判定标准 | 结果 |
| --- | --- | --- | --- | --- |
| 7.1 | 发布包可独立启动 | 解压发布包后执行 `./run.sh` | 与仓库内启动结果一致（Java 22+） |  |
| 7.2 | 资产全部入包 | 对照 `qa_env_check.py` 资产清单 | 无缺失；大小与仓库一致 |  |
| 7.3 | jar 无缺失/损坏 | `qa_env_check.py` | 16 个 jar 均可读 |  |
| 7.4 | `data/` 不随包分发运行期状态 | 检查发布包 | 不含日志、`ai.properties`、EULA 状态等本机数据 |  |
| 7.5 | 版本号来源确认 | 查看 `bin/Cinnabar/version.properties` 与界面“关于” | 占位符已替换或界面版本号来自其它来源（见附录 A-4） |  |
| 7.6 | 校验和 | `sha256sum` 发布包 | 记录并随发布单归档 |  |

---

## 8. 缺陷记录模板

| 字段 | 内容 |
| --- | --- |
| 缺陷 ID | CIN-QA-YYYYMMDD-NN |
| 严重级别 | P0 无法启动 / P1 主功能不可用 / P2 局部功能异常 / P3 文案与体验 |
| 标题 |  |
| 环境 | OS / Java / Python / 提交号 |
| 复现步骤 | 1. … 2. … 3. … |
| 期望结果 |  |
| 实际结果 |  |
| 日志证据 | `data/logs/...` 文件:行号 + 关键行 |
| 影响范围 |  |
| 建议修复 |  |
| 状态 | 新建 / 已修待复测 / 关闭 |

---

## 9. v0.1 专项验收（评估口径 / 一致性硬化 / UI 标注）

> 命令：`python3 tools/qa/qa_v01_check.py`（细节与 patch 应用流程见 [V01_ACCEPTANCE.md](V01_ACCEPTANCE.md)）。
> 设计前提：事件级切分、逐样本金标准、UI 演示态标注是**新增交付物**，缺失即判失败，不以“旧版本来就这样”放行。

| # | 检查项 | 判定标准 | 结果 |
| --- | --- | --- | --- |
| 9.1 | 事件级切分（代码静态） | `ai/*.py` 出现事件标识/按事件切分逻辑；仅缺关键字记警告，由 9.2/9.3 佐证 |  |
| 9.2 | 事件级切分（动态探针） | 小样本生成后 train/val 事件 ID 集合无交集；无法暴露事件 ID 记警告并人工核对 |  |
| 9.3 | 事件级指标信息 | `ai/results/*.json` 含事件级字段（如 `split_unit=event`、`n_train_events`/`n_val_events`） |  |
| 9.4 | 指标格式 | train/val 块含 `median_km/mean_km/p90_km`，数值且 median≤p90 |  |
| 9.5 | schema_version | 模型、自检样本、金标准三者版本一致 |  |
| 9.6 | 金标准逐样本 | 独立 golden 文件或 selfcheck 样本内 `out/expected/y`；逐样本最大归一化偏差 ≤1e-5 |  |
| 9.7 | selfcheck 聚合复算 | 纯 Python 逐样本前向，五项指标与仓库基线偏差 ≤0.5km |  |
| 9.8 | Java schema/维度校验（静态） | 源码读取 schema_version；校验 x 维度与首层权重维度；无 `k < x.length && k < xArr.size()` 静默截断 |  |
| 9.9 | Java 自检实跑 | Java 22+ 环境自动编译 harness 运行 `SelfCheck.run()`；`ok=true` 且 Java/Python 中位偏差 ≤3km；无 Java 记未验证 |  |
| 9.10 | UI 精度数字 | AI 界面字面量中无 `xx.x km` 或历史基准数字（18.1/49.83 等） |  |
| 9.11 | UI 动态绑定 | 界面引用 architecture()/nParams/trainMedianKm/javaMedianKm/sc.* 等模型/自检字段 |  |
| 9.12 | UI 结构/参数/样本数 | 写死的 36-96-96-3、13 155、1 500 记为警告，建议改为动态 |  |
| 9.13 | 演示态标注（源码） | AI 界面存在同时含“演示”与“未接入/非实时/模拟”的可见文案 |  |
| 9.14 | 演示态标注（编译产物） | AI 界面 class 已包含该文案（防止源码改了未重编译） |  |
| 9.15 | run.sh 门槛 | 已校验 Java 22+（或按 class 版本动态判断），不再放行 17–21 |  |

**v0.1 完整验收命令序列（仓库根目录）：**

```bash
# 0) 前置：干净克隆 + 已应用 patch（见 V01_ACCEPTANCE.md）
git status --short && git rev-parse HEAD

# 1) 若 patch 改了 ai-java 源码，先重编译（必须 Java 22+）
javac -cp 'bin/Cinnabar:libs/*' -d bin/Cinnabar ai-java/src/net/globalquake/ai/*.java

# 2) 自动检查
python3 tools/qa/qa_env_check.py
python3 tools/qa/qa_assets_check.py
python3 tools/qa/qa_ai_selfcheck.py --baseline ai/model_weights/selfcheck_samples.json --python .venv/bin/python
python3 tools/qa/qa_v01_check.py --python .venv/bin/python      # 无 numpy 用 python3；无 Java 加 --skip-compiled --no-java
python3 tools/qa/qa_log_scan.py

# 3) GUI 手工项（启动、地图、菜单、AI 窗口、演示态文案）见第 3 节
./run.sh
```

---

## 附录 A：本次核查发现的已知问题（交开发/仓库管理员）

| # | 问题 | 证据 | 级别 | 建议 |
| --- | --- | --- | --- | --- |
| A-1 | `run.sh` 只校验 Java ≥17，但 AI 类为 class major 66（需 Java 22+） | `run.sh:21`；`AILauncher.class` major 66；`qa_env_check.py` 警告 | P1 | 阈值改为 22，或读取 `AILauncher.class` 主版本号动态校验 |
| A-2 | 运行期目录 `data/` 被 Git 跟踪（63 个文件，含日志/设置/EULA 状态） | `git ls-files data` | P2 | `git rm -r --cached data` 并在 `.gitignore` 增加 `data/`（需仓库管理员执行） |
| A-3 | 备份文件入库：`faults/*.geojson.bak`（10.6MB）、`net/.../a.class.bak` | `git ls-files '*.bak'` | P3 | 确认无用后移除，减小仓库体积 |
| A-4 | `version.properties` 仍为 Maven 占位符 `@project.version@` | `bin/Cinnabar/version.properties`；未发现 class 引用 | P3 | 发布前确认界面版本号来源；若读取该文件需替换占位符 |
| A-5 | 自检样本有 13 条经度略超 180°（合成数据未回卷） | `selfcheck_samples.json` 样本 #297 等 | P3（观察） | 不影响误差指标与推理；如需严格地理坐标可在生成器中回卷 |
| A-6 | README 称 geonames“约 29 万处”，实测 147,043 行 | `qa_assets_check.py` 行数 | P3（文档） | 统一文档口径（可能为“行数×2 列”的表述） |

## 附录 B：本次交付的验证状态

**已实际执行并通过：**

- `qa_assets_check.py`：18 项通过、1 项警告（`version.properties` 占位符），覆盖 CSV 147,043 行、10 个 GeoJSON、2 个字体、走时表、AI 模型/样本、部署副本一致性。
- `qa_ai_selfcheck.py`：在临时虚拟环境（numpy 2.5.3）中真实运行 `export_selfcheck.py`，复算 1,500 条样本与仓库基线最大偏差 **0.000025km**；临时目录运行，未改动仓库资产。
- `qa_log_scan.py`：扫描当前 `gq-info/latest.log` + `gq-errors/latest.log` 共 413 行，仅离线网络异常（域名解析 163、超时 102、服务器断开 4），无其它异常。
- `qa_v01_check.py`：当前基线按设计判 **6 项失败**（事件级指标信息、金标准逐样本、Java schema、Java 维度、演示态源码、run.sh 门槛）；在最小模拟 patch 树上验证 15 项通过（含事件重叠探针、golden 逐样本 50 条、class 新鲜度、演示态文案、Java 22 门槛），并把重叠事件/缺金标准等缺陷正确判失败。
- 负向验证：伪造 Java 17/22 版本（17 正确判失败、22 通过）；篡改 CSV 表头、字体期望家族名、模型 `hidden_sizes`、损坏 GeoJSON、植入 `UnsupportedClassVersionError` 日志、收紧 AI 容差，均能被脚本判失败。

**未实测（环境受限，需在目标机补测）：**

- GUI 启动冒烟（3.1–3.14）：本沙箱无图形界面，未运行 `./run.sh`。
- Java 端自检（3.10）：本沙箱无 Java 运行时，未执行 `SelfCheck`；`qa_v01_check.py` 的 Java harness（9.9）同样未实测。
- 在线网络行为（服务器连接成功后的数据流、预警）：沙箱离线。
- `run.sh` 实际启动链路：仅静态检查，未执行。

> 结论口径：自动脚本通过 ≠ 发布通过；第 3 节手工项必须在有 Java 22+ 与图形环境的机器上全部执行后，才能判定可发布。
