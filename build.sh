#!/bin/bash
# 编译 Cinnabar 的 AI 增强层(ai-java)并输出到 bin/Cinnabar,覆盖 bin/Cinnabar/net/globalquake/ai/。
#
# 用法:
#   ./build.sh                # 编译到 bin/Cinnabar(默认,产物可直接被 run.sh 使用)
#   ./build.sh /tmp/ai-class  # 编译到指定目录(不覆盖仓库产物,便于校验)
#
# 说明:
#   - 类路径必须同时包含 bin/Cinnabar(原程序的 net.globalquake.client.main.Main 等类)
#     与 libs/*(gson 等依赖);只写 "libs/*" 会因找不到 Main 而编译失败;
#   - 产物 class 版本由本机 javac 决定,run.sh 会按 AILauncher.class 的实际主版本校验运行环境。

set -eu

cd "$(dirname "$0")"

out="${1:-bin/Cinnabar}"

if [ -n "${JAVA_HOME:-}" ] && [ -x "$JAVA_HOME/bin/javac" ]; then
    javac_bin="$JAVA_HOME/bin/javac"
elif command -v javac > /dev/null 2>&1; then
    javac_bin="javac"
else
    echo "错误：未找到 javac。请安装 JDK 17+，或设置 JAVA_HOME 后重试。" >&2
    exit 1
fi

mkdir -p "$out"
"$javac_bin" -encoding UTF-8 -cp "bin/Cinnabar:libs/*" -d "$out" ai-java/src/net/globalquake/ai/*.java

echo "已编译 AI 增强层 -> $out/net/globalquake/ai/"
target_class="$out/net/globalquake/ai/AILauncher.class"
if [ -f "$target_class" ]; then
    major=$(od -An -tu1 -j6 -N2 "$target_class" | awk '{print $1 * 256 + $2}')
    echo "AILauncher.class 主版本 = $major，运行需要 Java $((major - 44))+"
fi
