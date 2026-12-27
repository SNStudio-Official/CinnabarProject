# 简介

欢迎使用 Cinnabar —— 一款全球实时地震监测工具！

本程序致力于让地震科学数据更容易被每个人获取。
所有复杂的计算和算法都在我们的服务器端完成，
这不仅节省了您设备的计算资源，也确保了您接收到的数据准确、最新且质量最高。

## 运行 Cinnabar

### Linux / macOS 用户

请使用压缩包中附带的 run.sh 脚本启动。
该脚本会：
- 读取 AI 入口类 bin/Cinnabar/net/globalquake/ai/AILauncher.class 的字节码版本，推算出所需的最低 Java 版本（当前产物为 Java 22），并在版本不足时给出明确提示；
- 若需要安装其他 Java 版本才能正常运行，会给出提示；
- 启动 Cinnabar。

注意：本汉化版的 AI 引擎以 Java 22 字节码编译（原程序部分为 Java 17 字节码），
因此实际需要 **Java 22 或更高版本**；仅安装 Java 17 会在启动时抛出 UnsupportedClassVersionError。
若系统默认 java 不是所需版本，可设置 JAVA_HOME 指向正确的 JDK/JRE 后运行 run.sh。

### Windows 用户

如果您使用 Windows，直接运行下载的标准安装程序即可。
安装向导会引导您完成安装，并为您配置好全部必需依赖。

注意：无需单独安装 Java，安装程序已内置所需的 Java 运行时。

## 变更日志

参见 CHANGELOG.txt

## 关于本汉化版本

- 已删除原始的版权/许可文件（LICENSES/、ATTRIBUTION.txt、EULA.*、THIRD-PARTY.txt 等）。
- 已将用户可见的品牌文字 "GlobalQuake" 替换为 "Cinnabar"，界面文案已汉化为简体中文。
- 项目图标设计:
  - icon.ico / bin/Cinnabar/icon-512.png 使用 3D 监测地球艺术截图(`打包/3D地图-仿新闻联播艺术截图.png` 最右裁为正方形)替代,展现"全球监测"的视觉冲击。
  - bin/Cinnabar/logo/logo.png 直接使用 icon-512.png 原图(两张完全一致)。
  - bin/Cinnabar/logo/text-logo.png 重做为"Cinnabar"标识:透明底,"Cinna" 黑色 + "bar" 朱砂红 #C8252B,字体 Avenir Next Bold(粗实端庄)。生成脚本 ai/build_icons.py。
- 程序内部包路径（net.globalquake.*）与网络地址保持不变，以确保程序正常运行。
- 中文字体：已将内置字体替换为思源黑体（Noto Sans CJK SC）的 Regular 与 Bold 两个字重，以支持中文界面正常显示与粗体效果（原 DejaVu 字体不含中文字符）。
- 地名数据：已将首都城市数据（country-capital CSV）中的国家名、首都名、首都类型及表头完整汉化为简体中文；geonames 城市数据的表头已统一为中文学段，其国家名列与标签列（约 29 万处）也已批量汉化为中文（程序按列索引解析并跳过表头，故不影响功能）。
- 注：地图边界（polygons/countries*.json）的国名标签仍为英文，因程序通过 name 字段定位边界且数据体量庞大，未做改写。

## 启动修复（汉化版数据不匹配）

- 修复一：cities/geonames_cities.csv 表头与汉化代码列名不匹配（Name/Coordinates/Population 已改为 名称/坐标/人口），修复后城市数据正常加载，主窗口不再因初始化异常而无法显示。
- 修复二：faults/gem_active_faults_harmonized.geojson 中 slip_type 英文值与汉化映射表不匹配（Reverse 等已改为 逆断层 等中文键），修复后断层数据正常识别。
- 诊断补丁：bin/Cinnabar/net/globalquake/client/h/c/a.class 的启动加载线程 catch 类型由 Exception 改为 Throwable（常量池等长替换），使初始化错误不再被静默吞掉，便于排错；原文件备份为 a.class.bak。

## AI 震中预测引擎（新增）

- 模型：Python 训练的 MLP 前馈网络（36-96-96-3，13155 参数，ReLU），输入为 12 个台站的东向/北向偏移与相对到时差（归一化），输出震中东向偏移、北向偏移与深度；权重由 ai/export.py 导出，Java 端（net.globalquake.ai.EpicenterAI）实现一致推理。
- 权重与自检样本：Python 端写入 ai/model_weights/{epicenter_model,selfcheck_samples,golden_vectors}.json，Java 端从 classpath 资源 bin/Cinnabar/ai/ 下同名文件读取；导出后需要把这三个文件复制到 bin/Cinnabar/ai/。
- 训练数据：CENC 公开地震速报目录（data.earthquake.cn 的"最新地震"报表，共 16309 条全球 M3+ 事件，深度 ≤200km 的 15914 条），用真实震中/深度分布做标签、走时模型合成台站到时。爬虫脚本 ai/crawl_cenc.py 抓取目录到 ai/data/cenc_catalog.csv，训练命令 `python3 train.py --catalog data/cenc_catalog.csv`（不加 --catalog 则用原有合成数据）。
- 评估口径（v0.1 修正）：训练/验证改为按事件与区域留出（同一事件不会同时出现在训练与验证集），输出三档指标：
  - 训练集（同分布，事件可重复，仅作拟合参考）：震中中位 17.6km，P90 51.1km；
  - 验证集（留出事件，同分布、事件互斥）：中位 17.9km，P90 53.4km，深度中位 8.8km；
  - 留出区域（跨区域分布，留出 10/33 个地理分块）：中位 17.9km，P90 52.9km，深度中位 9.9km。
  与修正前的 18.1km 相比仅差约 0.2km：事件级泄漏的实际影响很小，真正的问题是此前从未评估"未见事件"上的表现；
  修正后同分布泛化数字为 17.9km。输入只用台站相对位置与到时差（平移不变），故区域留出与事件留出接近，
  跨分布口径以自检合成分布的 48.9km 为准。
- 跨分布参考：ai/model_weights/selfcheck_samples.json 为独立合成分布（1500 条，未参与训练），震中中位 48.9km、均值 87.6km、
  P90 223.7km、P99 476.5km，深度中位 81.9km（修正前同类数字 49.8km）。该分布深度按 0-200km 均匀采样、明显比真实目录（多为浅源）更难，
  因此 48.9km 与 17.9km 属不同口径，不可混用或对外承诺。
- 一致性硬化：模型 JSON 带 schema_version（Java 端加载时校验，不匹配即失败）；自检逐样本比较 Java 与 Python 的归一化输出偏差
  |Δout|max（阈值 1e-5）与震中误差偏差 |Δerr|max（阈值 0.002km），并用 golden_vectors.json 的 6 条固定向量逐层比对
  （rtol 1e-5、atol 1e-6，报告"容差占用率"）；样本与金标准文件携带模型指纹（trained_at/n_params/input_dim）与缩放系数，
  与当前模型不符会直接报错，避免"权重换了、样本没换"的静默不一致。
- 精度自检：Java 端启动时后台运行，结果写入 AI 信息窗口与地图状态条（逐样本最大偏差、分位数、逐层金标准）。
- 启动入口：run.sh 改为启动 net.globalquake.ai.AILauncher，其后台加载 AI 并包装启动原始主类 net.globalquake.client.main.Main，原程序逻辑不变。
- AI 信息窗口：主窗口出现后按"启动时显示"开关自动弹出（位于主窗口右侧），展示模型结构、三档评估指标、Java 自检结果、震中/深度误差分布直方图、加权融合系数滑块与显示开关；结构与参数量等数字全部读自模型元信息，不硬编码。
- 地图状态条：主窗口右下角、时间文字正上方的精简 overlay，显示引擎状态、自检中位误差与融合权重。
- 演示状态说明：当前 AI 仅用于离线展示与自检，未接入实时台站到时、不参与实际定位；信息窗口标题/页脚与地图状态条均标注"离线演示 · 未接入实时数据"。
- 显示开关：三处联动——"选项"菜单中的"AI 震中预测窗口 / 地图 AI 状态条"勾选项、AI 信息窗口内的复选框，均持久化到 data/ai.properties（weight_ai / show_window_at_startup / show_overlay）。
- 关于加权融合：震中定位在服务器端完成，客户端无法取得台站到时，故融合系数当前为展示与服务器端融合预留参数。
- 源码位于 ai-java/src/net/globalquake/ai/，编译产物位于 bin/Cinnabar/net/globalquake/ai/。

## 源码构建（开发者）

本仓库没有 Maven/Gradle，Java 侧为手工编译，脚本 ./build.sh 已封装：

```bash
./build.sh                # 编译 ai-java 到 bin/Cinnabar（需要 JDK 17+）
./build.sh /tmp/ai-class  # 编译到临时目录，不覆盖仓库产物（用于校验）
```

等价的手工命令（注意类路径必须包含 bin/Cinnabar，否则找不到原程序主类）：

```bash
javac -encoding UTF-8 -cp "bin/Cinnabar:libs/*" -d bin/Cinnabar ai-java/src/net/globalquake/ai/*.java
```

Python 侧在 ai/ 目录下执行，依赖见 ai/requirements.txt（numpy 必需，Pillow 仅 build_icons.py 需要）：

```bash
python3 train.py --catalog data/cenc_catalog.csv   # 训练并导出权重(含三档指标)
python3 export_selfcheck.py                        # 导出 Java 自检样本(逐样本基准)
python3 export_golden.py                           # 导出逐层金标准向量
```

任何影响特征、归一化或权重的改动，都必须依次重跑上面三步，并把
epicenter_model.json / selfcheck_samples.json / golden_vectors.json 三个文件复制到 bin/Cinnabar/ai/；
Java 端自检会逐样本比对 |Δout|max 与 |Δerr|max，并逐层比对金标准（容差占用率 <= 1 才算通过）。

部署说明：仓库内 bin/Cinnabar/ai/ 目前仍是修正前的生成资产（schema 1 样本、无金标准文件），
因此默认运行走"旧格式兼容"路径，信息窗口会标注旧口径；把上面三个 JSON 复制到 bin/Cinnabar/ai/ 后，
界面自动切换为三档指标与逐样本/逐层自检。复制属于部署动作，权重本身仍只由 export*.py 生成。