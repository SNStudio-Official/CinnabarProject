#!/bin/bash
# Cinnabar 启动脚本(Linux / macOS)
#
# 版本要求:
#   - 原程序 bin/Cinnabar/net/globalquake 为 Java 17 字节码(class 主版本 61);
#   - AI 入口 net.globalquake.ai.AILauncher 由 ai-java 编译,class 主版本更高;
#   - 因此最低 Java 版本以 AILauncher.class 的实际主版本为准(当前 66 = Java 22),
#     版本不足会在启动瞬间抛 UnsupportedClassVersionError。

set -u

# 切换到脚本所在目录,保证 ./bin/Cinnabar 与 ./libs 相对路径有效(可在任意目录调用)
cd "$(dirname "$0")" || exit 1

AI_CLASS="bin/Cinnabar/net/globalquake/ai/AILauncher.class"
if [ ! -f "$AI_CLASS" ]; then
    echo "错误：找不到 AI 入口 $AI_CLASS。"
    echo "      请先运行 ./build.sh 编译 AI 层（需要 JDK 17+），或确认安装目录完整。"
    exit 1
fi

# class 文件第 7、8 字节为大版本号:major = Java 版本 + 44(自 Java 1.2 起)
class_major=$(od -An -tu1 -j6 -N2 "$AI_CLASS" 2>/dev/null | awk '{print $1 * 256 + $2}')
if [ -z "${class_major:-}" ] || ! [ "$class_major" -ge 45 ] 2>/dev/null; then
    echo "错误：无法读取 $AI_CLASS 的 class 版本，文件可能已损坏。"
    exit 1
fi

min_java=$((class_major - 44))
# 原程序本身仍需 Java 17
if [ "$min_java" -lt 17 ]; then
    min_java=17
fi

# 选择 java 命令:优先 $JAVA_HOME
if [ -n "${JAVA_HOME:-}" ] && [ -x "$JAVA_HOME/bin/java" ]; then
    java_bin="$JAVA_HOME/bin/java"
elif command -v java > /dev/null 2>&1; then
    java_bin="java"
else
    echo "错误：您的系统未安装 Java。Cinnabar 需要 Java ${min_java} 或更高版本。"
    echo "      请安装 Java ${min_java}+，或设置 JAVA_HOME 指向已安装的 Java 目录后重试。"
    exit 1
fi

# 获取 Java 版本字符串
version_string=$("$java_bin" -version 2>&1 | awk -F '"' '/version/ {print $2; exit}')
if [ -z "$version_string" ]; then
    echo "错误：无法识别 Java 版本（$java_bin -version 无输出）。"
    exit 1
fi

# 提取主版本号,兼容 1.x 旧格式与 "22-ea"、"+36" 等后缀
case "$version_string" in
    1.*) major_version=$(echo "$version_string" | cut -d. -f2) ;;
    *)   major_version=$(echo "$version_string" | cut -d. -f1) ;;
esac
major_version=${major_version%%[!0-9]*}
if [ -z "$major_version" ]; then
    echo "错误：无法解析 Java 版本号：$version_string"
    exit 1
fi

if [ "$major_version" -lt "$min_java" ]; then
    echo "错误：当前 Java 版本为 $version_string（$java_bin），Cinnabar 需要 Java ${min_java} 或更高版本。"
    echo "      原因：AI 入口 net.globalquake.ai.AILauncher 的 class 主版本为 $class_major（对应 Java ${min_java}），"
    echo "            低版本 JVM 会抛出 UnsupportedClassVersionError 而无法启动。"
    echo "      请安装 Java ${min_java}+，或设置 JAVA_HOME 指向正确版本后重试。"
    exit 1
fi

# 启动(经 AI 增强入口:后台加载震中预测模型,主窗口出现后自动装配 AI 界面;
# 原始主类 net.globalquake.client.main.Main 由 AILauncher 包装启动,逻辑不变)
exec "$java_bin" -Xmx1G -cp "./bin/Cinnabar:./libs/*" net.globalquake.ai.AILauncher
