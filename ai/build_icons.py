"""为 Cinnabar 项目重新生成"Cinnabar"品牌图标(透明底)。

设计语言:
  - 透明背景(RGBA, alpha=0);
  - "Cinnabar" 拆为 "Cinna"(黑) + "bar"(朱砂红 #C8252B),两者字号相同;
  - 字体:Avenir Next Bold(几何感强、端庄中正、字形饱满)。

输出:
  - bin/Cinnabar/icon-512.png          512x512 PNG(透明)
  - bin/Cinnabar/logo/logo.png         598x598 PNG(透明)
  - bin/Cinnabar/logo/text-logo.png    1569x303 PNG(透明)
  - icon.ico                           多尺寸 ICO(16/32/48/64/128/256,透明)
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# 路径与配色
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parents[1]  # .../Cinnabar
LOGO_DIR = ROOT / "bin" / "Cinnabar" / "logo"
MAIN_ICON = ROOT / "bin" / "Cinnabar" / "icon-512.png"
ICO_FILE = ROOT / "icon.ico"

# "Cinna" 黑色,"bar" 朱砂红
INK_BLACK = (0, 0, 0, 255)
INK_RED = (200, 37, 43, 255)         # #C8252B 传统朱砂红

# 粗体:Avenir Next Bold(几何感、端庄、字形饱满)
BOLD_FONT = "/System/Library/Fonts/Avenir Next.ttc"
BOLD_INDEX = 0                       # Avenir Next Bold


def loadBold(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(BOLD_FONT, size=size, index=BOLD_INDEX)


def measureText(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont) -> tuple[int, int]:
    bbox = draw.textbbox((0, 0), text, font=font)
    return bbox[2] - bbox[0], bbox[3] - bbox[1]


# ---------------------------------------------------------------------------
# 在透明画布上绘制"Cinna | bar"组合(整体水平+垂直居中)
# ---------------------------------------------------------------------------
def drawCinnabar(draw: ImageDraw.ImageDraw, font: ImageFont.FreeTypeFont,
                 cx: int, cy: int) -> None:
    """把"Cinna"(黑) + "bar"(朱砂红)拼成完整 Cinnabar,中心对齐到 (cx, cy)。"""
    wLeft, hLeft = measureText(draw, "Cinna", font)
    wRight, hRight = measureText(draw, "bar", font)
    totalW = wLeft + wRight
    # 取两段 bbox 的总高度作为 y 偏移(以 l* 锚点底部对齐)
    totalH = max(hLeft, hRight)
    xLeft = cx - totalW // 2
    yBaseline = cy + totalH // 2
    draw.text((xLeft, yBaseline), "Cinna", font=font, fill=INK_BLACK, anchor="ls")
    draw.text((xLeft + wLeft, yBaseline), "bar", font=font, fill=INK_RED, anchor="ls")


# ---------------------------------------------------------------------------
# 1) 方形图标
# ---------------------------------------------------------------------------
def buildSquareIcon(size: int, out: Path, fontRatio: float = 0.20) -> None:
    """透明底方形图标:"Cinnabar"居中。"""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    fontSize = int(size * fontRatio)
    font = loadBold(fontSize)
    drawCinnabar(draw, font, cx=size // 2, cy=size // 2)

    img.save(out, format="PNG", optimize=True)
    print(f"已生成 {out}  ({size}x{size}, 透明)")


# ---------------------------------------------------------------------------
# 2) 横排长条 text-logo
# ---------------------------------------------------------------------------
def buildTextLogo(width: int, height: int, out: Path, fontRatio: float = 0.62) -> None:
    """透明底横排长条:"Cinnabar"居中。"""
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    fontSize = int(height * fontRatio)
    font = loadBold(fontSize)
    drawCinnabar(draw, font, cx=width // 2, cy=height // 2)

    img.save(out, format="PNG", optimize=True)
    print(f"已生成 {out}  ({width}x{height}, 透明)")


# ---------------------------------------------------------------------------
# 3) 多尺寸 icon.ico
# ---------------------------------------------------------------------------
def buildIco(src: Path, out: Path) -> None:
    base = Image.open(src).convert("RGBA")
    sizes = [(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    frames = [base.resize(s, Image.LANCZOS) for s in sizes]
    frames[0].save(out, format="ICO", sizes=sizes, append_images=frames[1:])
    print(f"已生成 {out}  (尺寸: {[s[0] for s in sizes]}, 透明)")


# ---------------------------------------------------------------------------
def main() -> None:
    LOGO_DIR.mkdir(parents=True, exist_ok=True)
    MAIN_ICON.parent.mkdir(parents=True, exist_ok=True)

    # 1) 512x512 主图标
    buildSquareIcon(512, MAIN_ICON)

    # 2) 方形 logo(同款正方形)
    buildSquareIcon(598, LOGO_DIR / "logo.png")

    # 3) 横排 text-logo
    buildTextLogo(1569, 303, LOGO_DIR / "text-logo.png")

    # 4) 多尺寸 .ico
    buildIco(MAIN_ICON, ICO_FILE)


if __name__ == "__main__":
    main()
