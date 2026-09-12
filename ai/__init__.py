"""Cinnabar AI 模块:地震震中预测。

模块划分:
- config.py      全局配置(路径/超参/缩放)
- traveltime.py  P 波走时模型(合成训练数据的物理真值)
- generator.py   合成地震/台站/到时数据生成
- features.py    特征工程(固定长度输入/输出 + 归一化)
- model.py       纯 NumPy MLP + Adam
- train.py       训练入口
- evaluate.py    评估脚本
- export.py      权重导出为 Java 可读 JSON
- inference.py   Python 端推理(与 Java 推理对齐)
"""
