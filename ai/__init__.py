"""Cinnabar AI 模块:地震震中预测。

模块划分:
- config.py            全局配置(路径/超参/缩放)
- traveltime.py        P 波走时模型(合成训练数据的物理真值)
- generator.py         合成地震/台站/到时数据生成
- features.py          特征工程(固定长度输入/输出 + 归一化)
- model.py             纯 NumPy MLP + Adam
- train.py             训练入口
- export.py            权重导出为 Java 可读 JSON
- export_selfcheck.py  导出自检样本与 Python 基准误差(供 Java 启动时自检)
- export_golden.py     导出逐层金标准向量(供 Python↔Java 逐层比对)
- crawl_cenc.py        抓取 CENC 地震目录(提供真实震中/深度分布)
- build_icons.py       生成品牌图标(额外依赖 Pillow)

网络结构:36(12 个台站 × 3 特征) -> 96(ReLU) -> 96(ReLU) -> 3,共 13155 个参数。

导出产物写入 ai/model_weights/,Java 端从 classpath 资源 ai/*.json 读取,
因此导出后需要把文件复制到 bin/Cinnabar/ai/ 才会被客户端加载。
"""
