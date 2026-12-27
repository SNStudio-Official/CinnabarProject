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
- 权重与自检样本：Python 端写入 ai/model_weights/epicenter_model.json 与 ai/model_weights/selfcheck_samples.json，Java 端从 classpath 资源 bin/Cinnabar/ai/ 下同名文件读取；导出后需要把这两个文件复制到 bin/Cinnabar/ai/（两份内容应完全一致）。
- 训练数据：CENC 公开地震速报目录（data.earthquake.cn 的"最新地震"报表，共 16309 条全球 M3+ 事件，深度 ≤200km 的 15914 条），用真实震中/深度分布做标签、走时模型合成台站到时。爬虫脚本 ai/crawl_cenc.py 抓取目录到 ai/data/cenc_catalog.csv，训练命令 `python3 train.py --catalog data/cenc_catalog.csv`（不加 --catalog 则用原有合成数据）。
- 训练精度：验证集震中误差中位 18.1km（均值 26.7km，P90 53.0km），深度误差中位 11.5km。
- 精度自检：bin/Cinnabar/ai/selfcheck_samples.json（源文件 ai/model_weights/selfcheck_samples.json）含 1500 个独立样本及 Python 基准误差（震中中位约 50km）；Java 端启动时后台自检，与 Python 基准一致（偏差约 0.00km）。
- 启动入口：run.sh 改为启动 net.globalquake.ai.AILauncher，其后台加载 AI 并包装启动原始主类 net.globalquake.client.main.Main，原程序逻辑不变。
- AI 信息窗口：主窗口出现后按"启动时显示"开关自动弹出（位于主窗口右侧），展示模型结构、训练精度、Java 自检结果、震中/深度误差分布直方图、加权融合系数滑块与显示开关。
- 地图状态条：主窗口右下角、时间文字正上方的精简 overlay，显示引擎状态、自检中位误差与融合权重。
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
python3 train.py --catalog data/cenc_catalog.csv   # 训练并导出权重
python3 export_selfcheck.py                        # 导出 Java 自检样本
```

任何影响特征、归一化或权重的改动，都必须重新运行 export_selfcheck.py 并把两个 JSON
复制到 bin/Cinnabar/ai/，再用 Java 端自检核对偏差（历史基准偏差约 0.00km）。