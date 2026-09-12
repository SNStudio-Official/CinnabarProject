#!/bin/bash

# 检查是否安装了 Java
if ! command -v java &> /dev/null; then
    echo "错误：您的系统未安装 Java。请安装 Java 17 或更高版本。"
    exit 1
fi

# 获取 Java 版本字符串
version_string=$(java -version 2>&1 | awk -F '"' '/version/ {print $2}')

# 提取主版本号
major_version=$(echo "$version_string" | awk -F. '{print $1}')

# 兼容旧版 Java 的 1.x 格式
if [[ "$major_version" == "1" ]]; then
    major_version=$(echo "$version_string" | awk -F. '{print $2}')
fi

# 检查 Java 版本是否低于 17
if (( major_version < 17 )); then
    echo "警告：需要 Java 17 或更高版本。当前您的版本为 $version_string。"
    exit 1
fi

# 启动(经 AI 增强入口:后台加载震中预测模型,主窗口出现后自动装配 AI 界面;
# 原始主类 net.globalquake.client.main.Main 由 AILauncher 包装启动,逻辑不变)
java -Xmx1G -cp ./bin/Cinnabar:./libs/* net.globalquake.ai.AILauncher