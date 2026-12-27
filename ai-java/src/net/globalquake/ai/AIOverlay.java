package net.globalquake.ai;

import java.awt.BasicStroke;
import java.awt.Color;
import java.awt.Font;
import java.awt.Graphics2D;
import java.awt.Rectangle;
import java.awt.RenderingHints;

/**
 * 地图右下角的 AI 状态条(精简 overlay),紧贴在地图时间文字上方。
 *
 * <p>由主窗口透明 glassPane 调用 {@link #render(Graphics2D, Rectangle)} 绘制,
 * 显示 AI 引擎状态、自检中位误差与融合权重。显示与否受 {@link AIManager#showOverlay()}
 * 控制。本类只做绘制,不修改任何主程序状态。</p>
 *
 * <p>定位依据:主程序在地图面板右下角绘制时间文字(24pt,右缘距面板右 6px,
 * 基线距面板底 9px,见反编译 net.globalquake.client.h.d.u),状态条右缘与时间文字
 * 右缘对齐、底边紧贴时间文字上方。</p>
 *
 * <p>视觉:深空蓝半透明底,左侧细发光边,双层环状态点,标题前缀 ◆,柔和青蓝/嫩绿配色,
 * 行间点状装饰,完全静态绘制(无 Timer 驱动,避免拖累 EDT)。</p>
 */
public final class AIOverlay {

    private static final Color BG = new Color(14, 22, 34, 178);
    private static final Color BORDER = new Color(110, 197, 230, 150);
    private static final Color BORDER_GLOW = new Color(110, 197, 230, 36);
    private static final Color TITLE = new Color(180, 220, 240);
    private static final Color TEXT = new Color(232, 238, 245);
    private static final Color DIM = new Color(170, 184, 200);
    private static final Color OK = new Color(110, 215, 145);
    private static final Color WARN = new Color(240, 195, 100);
    private static final Color ERR = new Color(240, 130, 130);
    private static final Font TITLE_FONT = new Font(Font.SANS_SERIF, Font.BOLD, 13);
    private static final Font BODY_FONT = new Font(Font.SANS_SERIF, Font.PLAIN, 12);

    private AIOverlay() {
    }

    /**
     * @param mapBounds 地图面板在绘制坐标系中的矩形;为 null 时回退到左上角旧位置
     */
    public static void render(Graphics2D g0, Rectangle mapBounds) {
        try {
            AIManager mgr = AIManager.get();
            if (!mgr.showOverlay()) {
                return;
            }

            Graphics2D g = (Graphics2D) g0.create();
            g.setRenderingHint(RenderingHints.KEY_ANTIALIASING, RenderingHints.VALUE_ANTIALIAS_ON);
            g.setRenderingHint(RenderingHints.KEY_TEXT_ANTIALIASING, RenderingHints.VALUE_TEXT_ANTIALIAS_ON);

            int w = 232;
            int h = 108;
            int x;
            int y;
            if (mapBounds != null && mapBounds.width > w + 24 && mapBounds.height > h + 60) {
                x = mapBounds.x + mapBounds.width - 6 - w;
                y = mapBounds.y + mapBounds.height - 37 - h;
            } else {
                x = 12;
                y = 80;
            }

            g.setColor(BORDER_GLOW);
            g.fillRoundRect(x - 2, y - 2, w + 4, h + 4, 16, 16);
            g.setColor(BG);
            g.fillRoundRect(x, y, w, h, 14, 14);
            g.setColor(BORDER);
            g.drawRoundRect(x, y, w, h, 14, 14);
            g.setStroke(new BasicStroke(1.6f));
            g.setColor(new Color(110, 197, 230, 200));
            g.drawLine(x + 1, y + 8, x + 1, y + h - 8);
            g.setStroke(new BasicStroke(1f));

            int tx = x + 14;
            int ty = y + 20;
            g.setFont(TITLE_FONT);
            g.setColor(TITLE);
            g.drawString("◆  AI 震中预测引擎 · 演示", tx, ty);

            AIManager.State state = mgr.state();
            Color dot;
            String stateText;
            if (state == AIManager.State.READY) {
                dot = OK;
                stateText = "引擎就绪 · 自检通过";
            } else if (state == AIManager.State.LOADING) {
                dot = WARN;
                stateText = "引擎加载中…";
            } else {
                dot = ERR;
                stateText = "引擎不可用";
            }
            drawDoubleRing(g, dot, tx + 3, ty + 12, 4, 7);
            g.setFont(BODY_FONT);
            g.setColor(TEXT);
            g.drawString(stateText, tx + 18, ty + 19);

            drawSep(g, tx, ty + 30, w - 28);

            SelfCheckResult sc = mgr.selfCheck();
            String line2;
            if (sc != null && sc.ok) {
                line2 = String.format("自检中位  %.1f km", sc.javaMedianKm);
            } else if (sc != null) {
                line2 = "自检偏差过大";
            } else {
                line2 = "正在自检…";
            }
            g.setColor(DIM);
            g.drawString(line2, tx, ty + 44);

            String line3 = String.format("融合权重  AI %d%% / 原算法 %d%%",
                    Math.round((float) (mgr.weightAi() * 100)),
                    Math.round((float) (mgr.weightAlgo() * 100)));
            g.setColor(DIM);
            g.drawString(line3, tx, ty + 62);

            // 演示态标注:避免误以为已接入实时台站数据/参与实际定位
            g.setFont(new Font(Font.SANS_SERIF, Font.PLAIN, 10));
            g.drawString("离线演示 · 未接入实时数据", tx, ty + 82);

            g.dispose();
        } catch (Throwable ignored) {
            // overlay 绘制任何异常都不得影响主地图
        }
    }

    private static void drawDoubleRing(Graphics2D g, Color c, int cx, int cy, int r, int rOuter) {
        g.setColor(new Color(c.getRed(), c.getGreen(), c.getBlue(), 90));
        g.fillOval(cx - rOuter, cy - rOuter, rOuter * 2, rOuter * 2);
        g.setColor(c);
        g.fillOval(cx - r, cy - r, r * 2, r * 2);
    }

    private static void drawSep(Graphics2D g, int x, int y, int w) {
        g.setColor(new Color(170, 195, 220, 80));
        int step = w / 5;
        for (int i = 1; i <= 4; i++) {
            int px = x + i * step;
            g.fillOval(px, y, 2, 2);
        }
    }
}
