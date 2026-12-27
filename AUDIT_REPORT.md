# Cinnabar 代码优化审计报告

审计对象：`CinnabarProject`（main 分支基线 `361310e`，审计在 `trae/agent-30ee0564e2c9156e` 上完成，未提交）
审计范围：`run.sh`、`ai/`（Python 训练链）、`ai-java/src/net/globalquake/ai/`（Java 推理与界面）、`README.txt`、`.gitignore`
边界：未改动 `bin/Cinnabar/net/globalquake` 下第三方二进制、`libs/*.jar`、`bin/Cinnabar` 数据资源、`ai/*.json` 权重（未重训、未手改权重）

---

## 一、结论摘要

- 确认并修复了 1 个**必然导致启动失败**的隐患：`run.sh` 只校验 Java >= 17，而 AI 入口 class 主版本为 66（Java 22）。用 Java 21 实测启动，报 `UnsupportedClassVersionError: class file version 66.0`。
- 确认并修复了 1 个**构建不可复现**的问题：团队沿用的 `javac -cp "libs/*"` 命令缺少 `bin/Cinnabar`，实测直接编译失败（`程序包 net.globalquake.client.main 不存在`）。
- 修复了 AI 推理层的**静默算错路径**（模型结构/输入维度无校验）与 **Swing 定时刷新泄漏**（窗口隐藏后仍每 800ms 刷新）。
- 文档/注释与依赖声明已与实际结构对齐（36-96-96-3、13155 参数、12 台站、导出产物路径、Pillow 依赖）。
- 跨语言一致性未受影响：改动前后 Java 自检中位误差偏差均为 **1.1×10⁻⁵ km**，Python 重跑导出的 1500 条样本与仓库内样本**逐条完全一致**。
- 未重新编译 `bin/Cinnabar` 下的 AI class（本机只有 JDK 21，覆盖会改变仓库二进制产物的 class 版本）。**Java 侧改动需在 Java 22 环境执行 `./build.sh` 后才进入运行产物。**

---

## 二、审计方法与可验证性

本机原无 Java/NumPy，为让结论可验证，审计过程中临时准备（均在 `/tmp`，不入库）：

| 组件 | 版本 | 用途 |
| --- | --- | --- |
| Temurin JDK | 21.0.13.1 | 编译 `ai-java` 到临时目录、运行 SelfCheck、GUI 定时器验证 |
| numpy | 2.5.3（临时 venv） | 重跑 `ai/export_selfcheck.py` |

可复现的核心命令：

```bash
# 编译到临时目录（JDK 17+ 均可，不覆盖仓库产物）
JAVA_HOME=/path/to/jdk ./build.sh /tmp/out_new

# 手工等价命令（注意必须带 bin/Cinnabar）
javac -encoding UTF-8 -cp "bin/Cinnabar:libs/*" -d /tmp/out_new ai-java/src/net/globalquake/ai/*.java
```

Java 侧自检不依赖主界面，可用 15 行临时类复现（本次验证用的方式）：

```java
public final class Harness {
    public static void main(String[] args) {
        net.globalquake.ai.SelfCheckResult r = net.globalquake.ai.SelfCheck.run();
        System.out.println(r.ok + " n=" + r.n + " javaMedian=" + r.javaMedianKm
                + " pyMedian=" + r.pyMedianKm + " delta=" + r.medianDeltaKm());
    }
}
// java -cp "/tmp/out_new:bin/Cinnabar:libs/*" Harness.java
```

---

## 三、改进项清单（按影响面与风险排序）

### 索引

| 编号 | 级别 | 主题 | 状态 |
| --- | --- | --- | --- |
| P0-1 | 必须修 | `run.sh` Java 版本下限与实际字节码不符，启动即崩 | 已修复 |
| P0-2 | 必须修 | 手工编译命令类路径缺失，构建不可复现 | 已修复 |
| P1-1 | 高 | 模型资产双份存放（`ai/model_weights` ↔ `bin/Cinnabar/ai`）无自动化，存在静默陈旧风险 | 已给出方案，未实施 |
| P1-2 | 高 | 自检只判中位误差（容差 3km），无法发现整体分辨率之外的错误 | 已给出方案，未实施 |
| P1-3 | 高 | `schema_version` 未被 Java 读取，权重格式升级无兼容性检查 | 已给出方案，未实施 |
| P1-4 | 高 | 模型结构/输入维度无校验，可能静默算错或数组越界 | 已修复 |
| P1-5 | 高 | AI 子系统全程无日志，异常被 `catch (Throwable ignored)` 吞掉 | 已给出方案，未实施 |
| P2-1 | 中 | AI 信息窗口隐藏后定时器不停，持续重建 HTML/重绘 | 已修复 |
| P2-2 | 中 | 融合权重滑块每次 change 都落盘写 `ai.properties` | 已给出方案，未实施 |
| P2-3 | 中 | `generator.generate_train_val` 忽略实例种子，可复现性名不副实 | 已定位，未修复（会改变训练数据） |
| P2-4 | 中 | 经纬度换算常数在 4 处硬编码，跨语言/跨模块漂移风险 | 已给出方案，未实施 |
| P2-5 | 中 | 汉化数据与反编译二进制强耦合，换数据即静默失效 | 已给出方案，未实施 |
| P2-6 | 中 | `data/` 运行期状态被版本库跟踪（63 个文件） | `.gitignore` 已补，未执行 untrack |
| P2-7 | 中 | 提交的 `.class` 与源码无版本绑定 | 已给出方案，未实施 |
| P3-1 | 低 | `config.TRAVEL_TABLE_NPY` 指向不存在的文件，`traveltime.py` 有无用导入 | 无用导入已清理 |
| P3-2 | 低 | `export.py` 的 `__main__` 只打印、不导出，与注释不符 | 已记录 |
| P3-3 | 低 | `crawl_cenc.py` 输出为相对路径、4 线程无限速/无断点续抓 | 已记录 |
| P3-4 | 低 | 地图面板按类名前缀 `net.globalquake.client.h.d.` 定位，换版本即失效 | 已记录 |
| P3-5 | 低 | 自检直方图固定 300/200km 上限，中位超限时不画参考线 | 已记录 |

---

### P0-1 `run.sh` 的 Java 版本下限错误（已修复）

- 问题：脚本仅拒绝 `< 17`，但 `ai-java` 产物是 class 主版本 66（Java 22）。Java 17/21 启动会在类加载阶段直接失败，用户只看到一段 JVM 原始报错。
- 证据：原 `run.sh:21-24`；`bin/Cinnabar/net/globalquake/ai/AILauncher.class` 第 7、8 字节 = `0, 66`；`bin/Cinnabar/net/globalquake/client/main/Main.class` = `0, 61`。
  实测（Java 21）：`java.lang.UnsupportedClassVersionError: net/globalquake/ai/AILauncher has been compiled by a more recent version of the Java Runtime (class file version 66.0), this version of the Java Runtime only recognizes class file versions up to 65.0`。
- 建议/已做：不硬编码 22，而是从 `AILauncher.class` 读出主版本并换算 `major - 44`，再与 `java -version` 的主版本比较（下限同时不低于 17）。版本不足时给出原因与修复建议（安装对应 JDK 或设置 `JAVA_HOME`）。同时修掉了旧脚本对 `22-ea`、`1.8.0_202` 这类版本串的脆弱解析。
- 风险：低。仅增加启动前校验；重新编译产物后阈值会自动跟随（例：JDK 21 编译出 65 → 要求 Java 21+）。

### P0-2 手工编译命令不可用（已修复）

- 问题：`javac -cp "libs/*" -d bin/Cinnabar ai-java/src/net/globalquake/ai/*.java` 会失败，因为 `AILauncher` 引用了原程序 `net.globalquake.client.main.Main`，而 `bin/Cinnabar` 不在类路径上。
- 证据：本次实测报 `错误: 程序包 net.globalquake.client.main 不存在`（`AILauncher.java:63`）。加上 `bin/Cinnabar` 后编译通过。
- 建议/已做：新增 `build.sh`（封装正确类路径、`JAVA_HOME` 优先、支持输出目录参数、打印产物 class 主版本与所需 Java），并在 `README.txt` 写明正确命令与"为什么必须带 `bin/Cinnabar`"。
- 风险：低。默认输出仍是 `bin/Cinnabar`，行为与原约定一致；`./build.sh /tmp/out` 便于只校验不覆盖。

### P1-1 模型资产双份存放，无部署机制

- 问题：`ai/export.py:75` 写到 `config.MODEL_JSON`（`ai/model_weights/epicenter_model.json`），`ai/export_selfcheck.py:95` 写 `ai/model_weights/selfcheck_samples.json`；而 Java 端从 classpath 读 `ai/epicenter_model.json` 与 `ai/selfcheck_samples.json`（`EpicenterAI.java:24`、`SelfCheck.java:19`），即实际读取 `bin/Cinnabar/ai/`。中间靠人工复制。
- 证据：本次核对两份文件 md5 完全一致（`d5a03bed…`、`eec40e80…`），但这只是"当前恰好一致"；一旦只重跑导出而忘记复制，客户端会继续用旧权重，且自检"通过"，属于最难排查的静默错误。
- 建议：给 `export.py`/`export_selfcheck.py` 增加 `--deploy`（或新增 `publish.py`），复制到 `bin/Cinnabar/ai/` 并打印两侧 md5；Java 端启动时把加载到的 `trained_at`/`n_params` 写日志，便于现场核对。
- 风险：中。自动写入运行资源目录需要严格的路径校验，否则可能写错位置；建议先做"校验 + 提示"，再做自动复制。

### P1-2 自检判定粒度过粗

- 问题：`SelfCheck.java:88` 仅以 `|Java 中位 - Python 中位| <= 3km` 判定通过，`mean`/`p90`/`depth` 只用于展示。权重维度正确但数值被替换（或反归一化符号错误被中位数掩盖）时可能漏检。
- 证据：`SelfCheck.java:87-91`；`ai/export_selfcheck.py` 已导出 1500 条 `x/ref/eq`，但未导出"每样本 Python 输出"。
- 建议：在样本 JSON 中增加 Python 端 `out`（每样本 3 维输出，保留 6 位），Java 端逐样本比对 `max|Δ| < 1e-3`；再保留中位/P90 的汇总对比。这样可把"推理一致"从统计等价升级为逐点等价。
- 风险：中。需要重导样本（属 AI 链路），会增加 JSON 体积（约 +60KB）；Java 端需兼容旧样本（缺 `out` 时退化为现有逻辑）。

### P1-3 `schema_version` 未被读取

- 问题：JSON 里有 `schema_version: 1`，Java 端构造时完全未读（`EpicenterAI.java:61-83`）。将来输出维度从 3 扩到 5（见创新候选）时，旧客户端会读到新权重并按 3 维解释，得到错误结果而不报错。
- 建议：加载时读取并校验 `schema_version == 1`，不等则明确失败并提示升级客户端；同时在 `SelfCheck` 中一并校验样本与模型版本匹配。
- 风险：低。纯新增校验，当前 JSON 满足。

### P1-4 推理层缺少结构校验（已修复）

- 问题：`forward` 以 `w.length` 为循环上界，输入向量比模型短 → `ArrayIndexOutOfBoundsException`（现场只会看到"AI 引擎不可用"）；比模型长 → 多余特征被静默忽略；JSON 里 `input_dim`/`hidden_sizes`/`output_dim` 与实际权重不符时完全无人检查。此外局部变量 `outDim` 遮蔽了同名字段，易误读。
- 证据：原 `EpicenterAI.java:158-188`。
- 已做：构造时校验层数、每层 `[in][out]` 与 `biases`、每行长度、末层输出维度；`forward` 前置校验输入长度；局部变量改名 `outLen`。
- 验证：正常模型 `ready=true`、自检数值不变；把 `input_dim` 改成 24 的副本 → `ready=false`，错误信息 `模型第 0 层维度不一致: 期望 24x96, 实际 36x96`；`forward(new double[3])` → `特征维度不符: 期望 36, 实际 3`。
- 风险：低。仅对非法输入改变行为（由越界/静默改为明确异常）。

### P1-5 AI 子系统无日志

- 问题：`AILauncher.java:55/74/110/224/234`、`AIManager.java:76-78`、`AIOverlay.java:123` 全部 `catch (Throwable ignored)`；加载失败、装配失败、绘制异常只留在内存或彻底消失。用户反馈"没有 AI 窗口"时无法定位。
- 建议：`libs/` 已自带 `tinylog-api/impl 2.7.0`，AI 层直接用它写 `data/logs/gq-info/`（与原程序日志同目录），至少记录：模型加载成功/失败（含异常栈）、自检结果与耗时、UI 装配是否成功、反射/前缀查找是否命中。保持"失败不影响主程序"的语义不变。
- 风险：低。仅新增日志；注意不要在主程序尚未初始化日志配置时产生副作用。

### P2-1 AI 信息窗口隐藏后仍定时刷新（已修复）

- 问题：窗口是 `HIDE_ON_CLOSE`，关闭只触发 `setVisible(false)`，不会触发 `windowClosed`，所以 `timer` 永不停；即使窗口不可见也每 800ms 重建 4 个 HTML 标签并重绘两个直方图。
- 证据：原 `AIInfoWindow.java:73`（`new Timer(800, …)`）、`:81-92`（只在 `windowOpened/windowClosed` 启停）。
- 已做：改用 `ComponentAdapter` 的 `componentShown/componentHidden`；显示时先 `refresh()` 再启动，隐藏时停止；构造时不再无条件启动。
- 验证：真实 X 显示下实测 `after ctor running=false → show true → hide false → show true`。
- 风险：低。仅在窗口可见时刷新；隐藏期间的状态变化会在下次显示时立即刷新。

### P2-2 滑块拖动触发高频落盘

- 问题：`AIInfoWindow.java:258-262` 每个 `ChangeEvent` 都 `mgr.setWeightAi`，后者在 `AIManager.java:111-115` 立即 `saveProps()`（`FileOutputStream` + 写盘），拖动一次可产生上百次小写入，且发生在 EDT。
- 建议：仅在 `!weightSlider.getValueIsAdjusting()`（或 `getValueIsAdjusting()` 结束时）持久化；拖动过程只更新内存值与标签。更彻底的做法是在 `AIManager` 内部做 300ms 去抖。
- 风险：低。注意别让状态条在拖动过程中停止联动（内存值仍要实时更新，只是延迟写盘）。

### P2-3 `generate_train_val` 忽略实例种子

- 问题：`generator.py:102-106` 内部重新 `DataGenerator(DATA_SEED)` / `DATA_SEED+1`，不看 `self.rng`；`DataGenerator(1234).generate_train_val()` 得到的仍是 `DATA_SEED` 的数据。`RealCatalogGenerator` 同理（`generator.py:176-179`）。
- 未修复原因：修好会改变训练/验证集内容，必须重训并重跑自检才能交付，超出"低风险小步"范围。
- 建议：改为基于 `self.rng` 派生（或显式接受种子参数），并在 `results/training_summary.json` 中记录实际种子，配合 P1-1 的部署校验。

### P2-4 经纬度换算常数四处硬编码

- 问题：`features.py:27-28`、`generator.py:35-36`、`export.py:63-64`（写成 JSON 的 `scales`）、`config.py:35`（只有 `KM_PER_DEG_LAT`）各自维护 110.574 / 111.320。任何一处单独改动都会让 Python 特征与 Java 反归一化不一致，而自检**不会**报错（自检样本的 `x` 是预先算好的）。
- 建议：在 `config.py` 收敛为 `KM_PER_DEG_LAT/LON` 单点定义，其余模块只读；`export.py` 从 config 写入 `scales`。属于 AI 链路改动，必须重跑 `export_selfcheck` 并核对偏差后才能合入。
- 风险：中（改动面在特征链路上，虽然当前数值相同）。

### P2-5 汉化数据与反编译二进制强耦合

- 问题：客户端按列索引/字段名解析数据。`README.txt:49-51` 记录过两次真实故障：`cities/geonames_cities.csv` 表头汉化后列名不匹配、`faults/*.geojson` 的 `slip_type` 中文键不匹配；当前 `polygons/countries*.json` 的国名仍为英文，也是同一约束下的妥协。
- 建议：新增启动期"数据契约自检"（读 CSV 表头/列数、抽样 10 条 geojson 的枚举值、统计空值率），失败时写入日志并给出可读警告，而不是等到 `catch(Throwable)` 静默；同时保留一份原始英文数据副本与"汉化映射表"文档，换数据后可机械回滚。
- 风险：低（只读校验）。

### P2-6 `data/` 被版本库跟踪

- 问题：`git ls-files data` 共 63 个文件，含 `data/logs/gq-info|gq-errors/*.log`、`data/ai.properties`、`data/client.properties`、`data/alerts.properties`、`data/.eula_accepted`、`data/sounds/*`（与 `bin/Cinnabar/sounds` 重复的运行期副本）。这些是运行期状态，按团队约定不应入库。
- 已做：`.gitignore` 增加 `data/` 并注明"已跟踪文件需 `git rm -r --cached data` 才生效"（本次未执行 untrack，避免在未提交的工作区里制造删除记录）。
- 建议：由维护者在一次专门提交里 `git rm -r --cached data`，确保 `bin/Cinnabar/sounds` 才是声音资源的唯一来源。

### P2-7 `.class` 产物与源码无版本绑定

- 问题：`bin/Cinnabar/net/globalquake/ai/*.class` 是提交进库的构建产物（当前全部 major 66），但没有任何信息记录它们由哪个 JDK、哪版源码编译而来。本次修改了 Java 源码，二进制仍是旧的。
- 建议：`build.sh` 额外生成 `bin/Cinnabar/net/globalquake/ai/BUILD_INFO`（javac 版本、时间、源码 git 短哈希），启动自检时显示/记录；长期可考虑发布流程中"源码 → 产物"一次成型。
- 风险：低。

### P3 级（记录，不实施）

- **P3-1** `config.py:17` 的 `TRAVEL_TABLE_NPY` 指向 `travel_table_cache.npy`，仓库里实际是 `travel_table_cache.npy.npz`，且 `traveltime.py` 已改为解析公式、不再使用缓存表 → 属于历史遗留。本次仅删除 `traveltime.py:22` 的无用导入（`TRAVEL_TABLE_NPY`），未删除 `.npz` 资产（不确定是否仍需保留）。
- **P3-2** `export.py:79-87` 的 `__main__` 注释写"重新导出"，实际只打印模型名；直接 `python3 export.py` 不会产出文件，易误解。
- **P3-3** `crawl_cenc.py:24` 输出路径 `data/cenc_catalog.csv` 是相对路径（必须在 `ai/` 下运行）；`ThreadPoolExecutor(max_workers=4)` 并发抓取无全局限速、无断点续抓，输出行序不确定；失败重试与非 200 处理缺失（`urlopen` 异常会重试 4 次，尚可）。
- **P3-4** `AILauncher.java:143` 用 `startsWith("net.globalquake.client.h.d.")` 定位地图面板，并依赖"面积最大、宽>400 高>300"的启发式；换上游版本时不会报错，只会把状态条画到左上角回退位置。
- **P3-5** `SelfCheck.histogram` 固定 300km/200km 上限，超限样本进末桶；`AIInfoWindow` 的"中位参考线"仅在中位 < 上限时绘制，极端模型下会静默缺失。

---

## 四、本次已实施修复

| 文件 | 改动摘要 |
| --- | --- |
| `run.sh` | 版本下限改为从 `AILauncher.class` 主版本推导（当前 66 → Java 22）且不低于 17；新增 `JAVA_HOME` 优先、`22-ea`/`1.8.0_202` 稳健解析、缺失入口类的明确提示；启动前 `cd` 到脚本目录，支持任意工作目录调用；错误信息说明 `UnsupportedClassVersionError` 成因 |
| `build.sh`（新增） | 封装正确类路径 `bin/Cinnabar:libs/*`；支持 `./build.sh [输出目录]`；`JAVA_HOME` 优先；打印产物 class 主版本与所需 Java |
| `ai-java/.../EpicenterAI.java` | 加载期校验层数/每层维度/权重行长度/末层输出维度；`forward` 前置校验输入长度；局部变量 `outDim` → `outLen` |
| `ai-java/.../AIInfoWindow.java` | 定时器改由 `componentShown/componentHidden` 启停；隐藏后不再刷新，显示时立即刷新 |
| `ai/__init__.py` | 模块清单与代码对齐（删除不存在的 `evaluate.py`/`inference.py`，补 `export_selfcheck.py`/`crawl_cenc.py`/`build_icons.py`），补充网络结构与产物路径说明 |
| `ai/model.py` | 文档结构 24→64→64 改为 36→96→96→3，并注明由 `config.HIDDEN_SIZES`/`MAX_STATIONS` 决定 |
| `ai/export.py` | 文档示例数值与实际一致（36/[96,96]/13155/12 台站/`km_per_deg_lon`），说明产物路径与"需复制到 `bin/Cinnabar/ai/`" |
| `ai/export_selfcheck.py` | 删除重复且未使用的 `from model import MLP as _MLP`；补充产物路径与部署说明 |
| `ai/traveltime.py` | 删除未使用的 `TRAVEL_TABLE_NPY` 导入 |
| `ai/requirements.txt` | 补 `Pillow>=10.0`（`build_icons.py` 依赖）并加注释区分必需/可选 |
| `README.txt` | 明确 Java 22+ 与 `JAVA_HOME` 用法；修正权重/自检 JSON 的真实路径与复制要求；新增"源码构建（开发者）"章节（`build.sh`、等价 javac、Python 导出命令、一致性红线） |
| `.gitignore` | 增加 `data/`，并注明已跟踪文件需 `git rm -r --cached data` |

---

## 五、验证记录

| 验证项 | 方法 | 结果 |
| --- | --- | --- |
| Java 编译 | `JAVA_HOME=/tmp/jdk ./build.sh /tmp/out_new`（JDK 21.0.13.1） | 通过，无错误/警告；产物主版本 65，脚本提示"需要 Java 21+" |
| 编译命令缺陷（P0-2） | `javac -cp "libs/*"` 原命令 | 失败：`程序包 net.globalquake.client.main 不存在`；补 `bin/Cinnabar` 后通过 |
| 版本校验故障（P0-1） | 用 Java 21 直接启动 `net.globalquake.ai.AILauncher` | `UnsupportedClassVersionError … class file version 66.0 … up to 65.0`（问题复现） |
| `run.sh` 分支 | 伪造 `java` 桩 + 真实 JDK | Java 17 / 1.8.0_202 → 明确拒绝并给出原因；22 / 22-ea → 正常发起启动命令；`JAVA_HOME` 优先于 PATH；无 Java、缺入口类 → 各自给出可操作提示 |
| 自检数值（改前基线） | `SelfCheck.run()`，JDK 21 | `ok=true`，n=1500，76ms，Java 中位 49.83104571659386 / Python 49.83103462177803，Δ=1.11×10⁻⁵ km |
| 自检数值（改后） | 同上，用 `/tmp/out_new` | `ok=true`，n=1500，78ms，数值与改前**逐位相同**，Δ=1.11×10⁻⁵ km |
| 结构校验分支 | 副本 JSON 将 `input_dim` 改为 24 | `ready=false`，`模型第 0 层维度不一致: 期望 24x96, 实际 36x96` |
| 输入维度校验 | `forward(new double[3])` | `IllegalArgumentException: 特征维度不符: 期望 36, 实际 3` |
| 窗口定时器 | X 显示下实例化 `AIInfoWindow`，读取 `timer.isRunning()` | 构造后 false → 显示 true → 隐藏 false → 再显示 true |
| Python 语法 | `python3 -m py_compile ai/*.py` | 通过 |
| Python 导出一致性 | 在 `ai/` 副本中重跑 `export_selfcheck.py`（numpy 2.5.3） | 1500 条样本、`scales` 与仓库内 `bin/Cinnabar/ai/selfcheck_samples.json` **逐条完全一致**；`python_baseline.median` 49.831060 vs 49.831035（差 2.5×10⁻⁵ km，来自 numpy 版本的百分位实现差异） |
| 特征/参数量冒烟 | 生成 2 条样本、构建特征、MLP 前向 | 特征 `(36,)`、输出 `(1,3)`、参数量 13155 |

未触碰：`bin/**`、`libs/**`、`ai/model_weights/*.json`、`bin/Cinnabar/ai/*.json`（本次未重训、未覆盖）。

---

## 六、未验证项与残余风险

1. **未用 Java 22 跑起完整客户端**：本机只能临时安装 JDK 21，且运行主程序需连接官方后端（`server.globalquake.net:38000`）。因此 `AILauncher` 的 `waitForMainWindow`、glassPane 替换、"选项"菜单注入、状态条定位等**只在代码层面审查**，未做端到端验证（`AIInfoWindow` 与自检已单独在 X 显示下验证）。
2. **`bin/Cinnabar` 下的 AI class 未重新编译**：仓库仍发布旧字节码（major 66）。Java 侧的两处修复（P1-4、P2-1）要生效，必须在 Java 22 环境执行 `./build.sh`；若用 JDK 21 编译，产物会变成 major 65，`run.sh` 会把要求自动调成 Java 21+（这是脚本的自适应行为，不是缺陷）。
3. **未执行完整训练**（15 万样本 × 40 轮）：仅验证了导出/自检链路，未验证训练收敛与指标。
4. **未在 macOS/Windows 验证**：`run.sh` 仅覆盖 Linux/macOS；`od`、`awk` 属 POSIX 工具，macOS 自带可用，但未实测。
5. **`data/` 仍被跟踪**：`.gitignore` 只是声明，需维护者执行 `git rm -r --cached data` 后才会真正停止跟踪（本次未做，避免在工作区制造未提交的删除）。
6. P1-1/P1-2/P1-3/P1-5 等仅给出方案，未实施；实施时需遵守"影响特征/权重必须重跑 `export_selfcheck` 并核对偏差"的红线。

---

## 七、创新候选（中长期，本次不实施）

1. **让融合权重变成真融合**（价值最高）
   现状 `weight_ai` 只是展示项（`README.txt` 已说明客户端拿不到台站到时）。若能从客户端反射到当前事件的 `Station`/`Arrival`（原程序内部必然有台站与到时对象），即可在本地用同一套特征跑 AI，再与服务器解算结果按误差模型加权。
   前置：确认反编译类中到时数据是否在客户端保留、字段名是否稳定；反射定位需降级保护。价值：把"展示型 AI"变成"参与决策的 AI"，也是产品差异化点。

2. **不确定性输出（NLL + 置信椭圆）**
   输出从 3 维扩到 5 维（`ex, ey, log σx, log σy, depth`），用高斯负对数似然训练；UI 画 50%/90% 误差椭圆。对预警场景，"误差范围"比点估计更有用。
   前置：重训、重导、重跑自检；`schema_version` 升 2 并让 Java 端按版本分支（正好落地 P1-3）。风险：中，需双端同步与旧权重兼容策略。

3. **一致性门禁脚本 / CI**
   一条命令完成：`export` → 复制到 `bin/Cinnabar/ai` → 临时目录 `javac` → 跑 `SelfCheck` → 逐样本与 Python 输出比对（对应 P1-2）→ 不一致即失败。当前零测试，这是性价比最高的质量基建；所需材料（`export_selfcheck.py`、`SelfCheck`）已具备，主要成本是 Java 22 + numpy 的执行环境。

4. **权重格式瘦身与加载优化**
   286KB JSON 经 Gson 解析成 `double[][][]`，既慢又占内存。可改为 `float32` 二进制权重 + 小体积 JSON 元信息（或用 `FloatBuffer` 直接读），Java 端前向用 `float` 数组。价值：缩短启动、降低常驻；前置：双端格式同步与向后兼容读取，属中等风险重构。

5. **事件级"AI 预测卡"+ 离线校准可视化**
   对每个新事件在地图上叠加 AI 预测震中、误差椭圆、与服务器定位的位移矢量；同时用 CENC 目录做离线批量回放，输出可靠性图（预测误差 vs 实际误差）与分震级/分区域误差表。价值：让 AI 效果可被肉眼与数据双重验证，也为第 2 项提供校准依据；前置：覆盖层绘制钩子 + 离线评估脚本（可先用现有 1500 条自检样本起步）。
