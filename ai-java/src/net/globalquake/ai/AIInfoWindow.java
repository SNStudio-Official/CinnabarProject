package net.globalquake.ai;

import javax.swing.BorderFactory;
import javax.swing.Box;
import javax.swing.BoxLayout;
import javax.swing.JCheckBox;
import javax.swing.JFrame;
import javax.swing.JLabel;
import javax.swing.JPanel;
import javax.swing.JSlider;
import javax.swing.SwingConstants;
import javax.swing.Timer;
import javax.swing.border.EmptyBorder;
import javax.swing.border.TitledBorder;
import java.awt.BasicStroke;
import java.awt.BorderLayout;
import java.awt.Color;
import java.awt.Component;
import java.awt.Dimension;
import java.awt.Font;
import java.awt.FontMetrics;
import java.awt.Graphics;
import java.awt.Graphics2D;
import java.awt.GridLayout;
import java.awt.RenderingHints;
import java.awt.event.ComponentAdapter;
import java.awt.event.ComponentEvent;

/**
 * AI 模型信息窗口（独立 JFrame）。
 *
 * <p>展示震中预测 MLP 的网络结构、参数量、特征维度、训练/验证精度、Java 端自检结果
 * （与 Python 基准对比）、融合权重，并提供显示开关。窗口内容随 {@link AIManager}
 * 状态自动刷新。</p>
 *
 * <p>视觉风格：深空蓝面板，柔和青蓝／嫩绿／暖黄／粉红点缀，左侧细发光线，双层环徽章，
 * 简洁直方图加实测中位参考线，底部细线分隔的页脚。完全静态绘制，无定时器驱动的动画。</p>
 */
public final class AIInfoWindow extends JFrame {

    // 柔和配色（深空蓝主调，冷暖协调）
    private static final Color BG = new Color(20, 28, 40);
    private static final Color PANEL = new Color(28, 38, 54);
    private static final Color PANEL_EDGE = new Color(60, 80, 108);
    private static final Color FG = new Color(232, 238, 245);
    private static final Color DIM = new Color(170, 184, 200);
    private static final Color ACCENT = new Color(110, 197, 230);
    private static final Color OK = new Color(110, 215, 145);
    private static final Color WARN = new Color(240, 195, 100);
    private static final Color ERR = new Color(240, 130, 130);
    private static final Color GLOW = new Color(110, 197, 230, 28);

    // HTML 颜色字面量（避免在字符串里反复 new Color）
    private static final String C_ACCENT = "#6ec5e6";
    private static final String C_OK = "#6ed78a";
    private static final String C_WARN = "#f0c364";
    private static final String C_ERR = "#f08282";
    private static final String C_FG = "#e8eef5";
    private static final String C_DIM = "#aab8ca";
    private static final String C_SOFT = "#c8d0dc";

    private final JLabel stateText = new JLabel(" ");
    private final JLabel modelInfo = new JLabel("<html></html>");
    private final JLabel trainInfo = new JLabel("<html></html>");
    private final JLabel selfCheckInfo = new JLabel("<html></html>");
    private final JLabel footer = new JLabel(" ", SwingConstants.CENTER);
    private TitledBorder histBorder;
    private final JSlider weightSlider = new JSlider(0, 100, 50);
    private final JLabel weightLabel = new JLabel(" ");
    private final JCheckBox chkWindow = new JCheckBox("启动时显示本窗口");
    private final JCheckBox chkOverlay = new JCheckBox("在地图角落显示 AI 状态条");
    private final BadgePanel stateBadge = new BadgePanel();
    private final HistogramPanel histEpicenter = new HistogramPanel("震中误差分布", 300.0, ACCENT);
    private final HistogramPanel histDepth = new HistogramPanel("深度误差分布", 200.0, OK);
    private final Timer timer = new Timer(800, e -> refresh());

    public AIInfoWindow() {
        super("Cinnabar AI — 震中预测引擎（离线演示）");
        setDefaultCloseOperation(JFrame.HIDE_ON_CLOSE);
        buildUi();
        wireEvents();
        refresh();
        addComponentListener(new ComponentAdapter() {
            @Override
            public void componentShown(ComponentEvent e) {
                refresh();      // 显示瞬间先刷新一次,之后由定时器跟进
                timer.start();
            }

            @Override
            public void componentHidden(ComponentEvent e) {
                // HIDE_ON_CLOSE 只隐藏不销毁窗口,必须在此停止定时器;
                // 否则窗口隐藏后仍每 800ms 重建 HTML 文本并重绘直方图
                timer.stop();
            }
        });
    }

    private void buildUi() {
        JPanel root = new JPanel(new BorderLayout());
        root.setBackground(BG);
        root.setBorder(new EmptyBorder(12, 14, 8, 14));

        // ---- 顶部状态条 ----
        JPanel top = new JPanel(new BorderLayout(10, 0));
        top.setOpaque(false);
        stateBadge.setPreferredSize(new Dimension(38, 38));
        stateText.setForeground(FG);
        stateText.setFont(new Font(Font.SANS_SERIF, Font.BOLD, 14));
        top.add(stateBadge, BorderLayout.WEST);
        top.add(stateText, BorderLayout.CENTER);
        root.add(top, BorderLayout.NORTH);

        // ---- 中部信息 ----
        JPanel center = new JPanel();
        center.setOpaque(false);
        center.setLayout(new BoxLayout(center, BoxLayout.Y_AXIS));
        center.setBorder(new EmptyBorder(10, 0, 0, 0));

        center.add(section("◆ 模型结构", modelInfo));
        center.add(Box.createVerticalStrut(8));
        center.add(section("◆ 训练精度（Python）", trainInfo));
        center.add(Box.createVerticalStrut(8));
        center.add(section("◆ Java 端自检验证", selfCheckInfo));
        center.add(Box.createVerticalStrut(8));
        center.add(buildHistogramSection());
        center.add(Box.createVerticalStrut(8));
        center.add(buildFusionPanel());
        center.add(Box.createVerticalStrut(8));
        center.add(buildOptionsPanel());

        root.add(center, BorderLayout.CENTER);

        // ---- 底部页脚(内容由 refresh 按模型元信息生成,不硬编码结构/参数量) ----
        footer.setForeground(DIM);
        footer.setFont(new Font(Font.SANS_SERIF, Font.PLAIN, 10));
        footer.setBorder(new EmptyBorder(8, 0, 0, 0));
        footer.setAlignmentX(Component.CENTER_ALIGNMENT);
        JPanel footerPanel = new JPanel(new BorderLayout());
        footerPanel.setOpaque(false);
        footerPanel.setBorder(new EmptyBorder(2, 0, 0, 0));
        // 顶部细分隔线
        footerPanel.add(new JLabel() {
            @Override
            protected void paintComponent(Graphics g) {
                super.paintComponent(g);
                g.setColor(new Color(110, 197, 230, 60));
                g.drawLine(0, 0, getWidth(), 0);
            }
        }, BorderLayout.NORTH);
        footerPanel.add(footer, BorderLayout.CENTER);
        root.add(footerPanel, BorderLayout.SOUTH);

        setContentPane(root);
        setSize(500, 820);
        setMinimumSize(new Dimension(440, 680));
        setLocationByPlatform(true);
    }

    private JPanel section(String title, JLabel content) {
        JPanel p = new JPanel(new BorderLayout());
        p.setBackground(PANEL);
        p.setBorder(BorderFactory.createCompoundBorder(
                new EmptyBorder(2, 2, 2, 2),
                new TitledBorder(BorderFactory.createLineBorder(PANEL_EDGE),
                        title, TitledBorder.LEFT, TitledBorder.TOP,
                        new Font(Font.SANS_SERIF, Font.BOLD, 12), ACCENT)));
        content.setForeground(FG);
        content.setFont(new Font(Font.SANS_SERIF, Font.PLAIN, 12));
        content.setBorder(new EmptyBorder(6, 10, 8, 10));
        content.setAlignmentX(Component.LEFT_ALIGNMENT);
        p.add(content, BorderLayout.CENTER);
        p.setAlignmentX(Component.LEFT_ALIGNMENT);
        return p;
    }

    private JPanel buildHistogramSection() {
        JPanel p = new JPanel(new GridLayout(1, 2, 6, 0));
        p.setBackground(PANEL);
        histBorder = new TitledBorder(BorderFactory.createLineBorder(PANEL_EDGE),
                "◆ 自检误差分布", TitledBorder.LEFT, TitledBorder.TOP,
                new Font(Font.SANS_SERIF, Font.BOLD, 12), ACCENT);
        p.setBorder(BorderFactory.createCompoundBorder(new EmptyBorder(2, 2, 2, 2), histBorder));
        histEpicenter.setBackground(PANEL);
        histDepth.setBackground(PANEL);
        p.add(histEpicenter);
        p.add(histDepth);
        p.setAlignmentX(Component.LEFT_ALIGNMENT);
        return p;
    }

    private JPanel buildFusionPanel() {
        JPanel p = new JPanel(new BorderLayout(6, 4));
        p.setBackground(PANEL);
        p.setBorder(BorderFactory.createCompoundBorder(
                new EmptyBorder(2, 2, 2, 2),
                new TitledBorder(BorderFactory.createLineBorder(PANEL_EDGE),
                        "◆ 加权融合系数", TitledBorder.LEFT, TitledBorder.TOP,
                        new Font(Font.SANS_SERIF, Font.BOLD, 12), ACCENT)));
        weightLabel.setForeground(FG);
        weightLabel.setFont(new Font(Font.SANS_SERIF, Font.PLAIN, 12));
        weightLabel.setBorder(new EmptyBorder(4, 10, 0, 10));
        weightSlider.setBackground(PANEL);
        weightSlider.setForeground(FG);
        weightSlider.setMajorTickSpacing(25);
        weightSlider.setPaintTicks(true);
        JPanel sliderWrap = new JPanel(new BorderLayout());
        sliderWrap.setOpaque(false);
        sliderWrap.setBorder(new EmptyBorder(0, 10, 8, 10));
        sliderWrap.add(weightSlider, BorderLayout.CENTER);
        p.add(weightLabel, BorderLayout.NORTH);
        p.add(sliderWrap, BorderLayout.CENTER);
        p.setAlignmentX(Component.LEFT_ALIGNMENT);
        return p;
    }

    private JPanel buildOptionsPanel() {
        JPanel p = new JPanel();
        p.setBackground(PANEL);
        p.setLayout(new BoxLayout(p, BoxLayout.Y_AXIS));
        p.setBorder(BorderFactory.createCompoundBorder(
                new EmptyBorder(2, 2, 2, 2),
                new TitledBorder(BorderFactory.createLineBorder(PANEL_EDGE),
                        "◆ 显示选项", TitledBorder.LEFT, TitledBorder.TOP,
                        new Font(Font.SANS_SERIF, Font.BOLD, 12), ACCENT)));
        styleCheck(chkWindow);
        styleCheck(chkOverlay);
        JPanel w1 = new JPanel(new BorderLayout());
        w1.setOpaque(false);
        w1.setBorder(new EmptyBorder(6, 10, 0, 10));
        w1.add(chkWindow, BorderLayout.WEST);
        JPanel w2 = new JPanel(new BorderLayout());
        w2.setOpaque(false);
        w2.setBorder(new EmptyBorder(0, 10, 8, 10));
        w2.add(chkOverlay, BorderLayout.WEST);
        p.add(w1);
        p.add(w2);
        p.setAlignmentX(Component.LEFT_ALIGNMENT);
        return p;
    }

    private void styleCheck(JCheckBox c) {
        c.setForeground(FG);
        c.setBackground(PANEL);
        c.setFont(new Font(Font.SANS_SERIF, Font.PLAIN, 12));
        c.setFocusPainted(false);
    }

    private void wireEvents() {
        AIManager mgr = AIManager.get();
        weightSlider.setValue((int) Math.round(mgr.weightAi() * 100));
        chkWindow.setSelected(mgr.showWindowAtStartup());
        chkOverlay.setSelected(mgr.showOverlay());

        weightSlider.addChangeListener(e -> {
            int v = weightSlider.getValue();
            mgr.setWeightAi(v / 100.0);
            updateWeightLabel();
        });
        chkWindow.addActionListener(e -> mgr.setShowWindowAtStartup(chkWindow.isSelected()));
        chkOverlay.addActionListener(e -> mgr.setShowOverlay(chkOverlay.isSelected()));
    }

    private void updateWeightLabel() {
        int ai = weightSlider.getValue();
        int algo = 100 - ai;
        weightLabel.setText(String.format(
                "<html><b style='color:%s'>%d%%</b> AI &nbsp;+&nbsp; <b style='color:%s'>%d%%</b> 原算法"
                        + "<br><span style='color:%s'>震中定位在服务器端完成；此处系数供展示与服务器端融合预留</span></html>",
                C_ACCENT, ai, C_OK, algo, C_DIM));
    }

    private void refresh() {
        AIManager mgr = AIManager.get();
        EpicenterAI ai = mgr.model();

        switch (mgr.state()) {
            case LOADING:
                stateBadge.setState(WARN);
                stateText.setText("<html><b style='color:" + C_WARN + "'>AI 引擎加载中…</b></html>");
                break;
            case READY:
                stateBadge.setState(OK);
                stateText.setText("<html><b style='color:" + C_OK + "'>AI 引擎就绪</b> "
                        + "<span style='color:" + C_DIM + "'>· 自检通过</span></html>");
                break;
            case FAILED:
            default:
                stateBadge.setState(ERR);
                stateText.setText("<html><b style='color:" + C_ERR + "'>AI 引擎不可用</b></html>");
                break;
        }

        if (ai != null) {
            modelInfo.setText(String.format(
                    "<html>名称：<b>%s</b> &nbsp; 版本：%s<br>"
                            + "网络结构：<b style='color:%s'>%s</b>（MLP 前馈网络）<br>"
                            + "参数量：<b>%s</b> &nbsp; 激活函数：%s<br>"
                            + "输入特征：<b>%d</b> 维 = %d 个台站 × 3（东向／北向／到时差）<br>"
                            + "输出：东向偏移、北向偏移、震源深度<br>"
                            + "训练时间：%s</html>",
                    ai.name, ai.version, C_ACCENT, ai.architecture(),
                    String.format("%,d", ai.nParams), ai.activation,
                    ai.inputDim, ai.maxStations, ai.trainedAt));

            // 训练精度:按评估口径分行(同分布 / 留出事件 / 跨分布),数字全部来自模型元信息
            boolean hasSplit = ai.splitStrategy != null && !ai.splitStrategy.isEmpty();
            StringBuilder trainHtml = new StringBuilder("<html>");
            trainHtml.append(row("训练集(同分布·事件可重复)",
                    statRow(ai.trainMedianKm, ai.trainMeanKm, ai.trainP90Km)));
            trainHtml.append(row(hasSplit ? "验证集(留出事件)" : "验证集(旧口径·含事件重复)",
                    statRow(ai.valMedianKm, ai.valMeanKm, ai.valP90Km, ai.valMedianDepthKm)));
            if (ai.hasValRegions) {
                trainHtml.append(row("留出区域(跨分布)",
                        statRow(ai.valRegionsMedianKm, ai.valRegionsMeanKm, ai.valRegionsP90Km,
                                ai.valRegionsMedianDepthKm)));
            }
            trainHtml.append("<span style='color:").append(C_DIM)
                    .append(hasSplit
                            ? "'>同分布指标含事件重复;跨分布请参考留出区域与自检样本</span></html>"
                            : "'>旧口径模型(未按事件留出),跨分布请参考自检样本</span></html>");
            trainInfo.setText(trainHtml.toString());
        } else {
            String err = mgr.error() == null ? "模型文件缺失" : String.valueOf(mgr.error().getMessage());
            modelInfo.setText("<html><span style='color:" + C_ERR + "'>模型未加载：</span> " + err + "</html>");
            trainInfo.setText("<html>—</html>");
        }

        SelfCheckResult sc = mgr.selfCheck();
        if (sc == null) {
            selfCheckInfo.setText("<html><span style='color:" + C_WARN + "'>正在独立样本集上运行 Java 推理…</span></html>");
        } else {
            String statusColor = sc.ok ? C_OK : C_ERR;
            String status = sc.ok ? "通过 ✓" : "未通过 ✗";
            String judge = sc.perSample
                    ? String.format("逐样本 |Δout|max %.2e(限 %.0e) · |Δerr|max %.4f km(限 %.3f)",
                            sc.maxOutDelta, SelfCheck.OUT_ABS_TOL, sc.maxErrDeltaKm, SelfCheck.ERR_DELTA_TOL_KM)
                    : String.format("旧格式样本(无逐样本输出),仅中位校验 Δ=%.2f km", sc.medianDeltaKm());
            String golden;
            if (sc.goldenSkipped) {
                golden = "逐层金标准:未部署(已跳过)";
            } else if (sc.goldenOk) {
                golden = String.format("逐层金标准:%d 条通过(容差占用 %.2f)",
                        sc.goldenVectors, sc.goldenMaxTolRatio);
            } else {
                golden = "逐层金标准:未通过";
            }
            selfCheckInfo.setText(String.format(
                    "<html>状态：<b style='color:%s'>%s</b> &nbsp; "
                            + "<span style='color:%s'>样本 %s · 耗时 %d ms</span><br>"
                            + "<span style='color:%s'>Java</span> 中位 <b>%.1f</b> / 均值 %.1f / P90 %.1f / P99 %s / 深度 %.1f km<br>"
                            + "<span style='color:%s'>Python</span> 中位 <b>%.1f</b> / 均值 %.1f / P90 %.1f / P99 %s / 深度 %.1f km<br>"
                            + "<span style='color:%s'>%s<br>%s</span></html>",
                    statusColor, status,
                    C_DIM, String.format("%,d", sc.n), sc.elapsedMs,
                    C_DIM, sc.javaMedianKm, sc.javaMeanKm, sc.javaP90Km, km1(sc.javaP99Km), sc.javaMedianDepthKm,
                    C_DIM, sc.pyMedianKm, sc.pyMeanKm, sc.pyP90Km, km1(sc.pyP99Km), sc.pyMedianDepthKm,
                    C_DIM, judge, golden));
        }

        if (sc != null && sc.epicenterHistogram != null) {
            histEpicenter.setData(sc.epicenterHistogram, sc.javaMedianKm);
            histDepth.setData(sc.depthHistogram, sc.javaMedianDepthKm);
            if (histBorder != null) {
                histBorder.setTitle("◆ 自检误差分布（" + String.format("%,d", sc.n) + " 样本）");
            }
        }

        updateFooter(ai);
        updateWeightLabel();
        chkWindow.setSelected(mgr.showWindowAtStartup());
        chkOverlay.setSelected(mgr.showOverlay());
    }

    /** 页脚:结构与参数量取自模型元信息,并明确标注离线演示状态。 */
    private void updateFooter(EpicenterAI ai) {
        String structure = ai == null
                ? "模型未加载"
                : String.format("v%s · %s · %s 个参数", ai.version, ai.architecture(),
                        String.format("%,d", ai.nParams));
        footer.setText("<html><center>离线演示 · 未接入实时数据（震中定位仍在服务器端）"
                + "<br><span style='color:#6e7a90'>" + structure + " · 纯 Java2D 渲染</span></center></html>");
    }

    /** 训练指标行:标签 + 统计值 + 换行。 */
    private static String row(String label, String stats) {
        return "<span style='color:" + C_DIM + "'>" + label + "</span> &nbsp; " + stats + "<br>";
    }

    /** 负值表示该项缺失(旧格式样本没有 P99 基准),显示为 —。 */
    private static String km1(double v) {
        return v < 0 ? "—" : String.format("%.1f", v);
    }

    /**
     * 生成 "中位 X.X km  /  均值 X.X km  /  P90 X.X km" 的 HTML 行；
     * 中位加粗+柔色，均值/P90 暗色。NaN 表示该项不显示。
     */
    private static String statRow(double median, double mean, double p90) {
        return statRow(median, mean, p90, Double.NaN, true);
    }

    private static String statRow(double median, double mean, double p90, double depthMedian) {
        return statRow(median, mean, p90, depthMedian, true);
    }

    private static String statRow(double median, double mean, double p90, double depthMedian, boolean withMedian) {
        StringBuilder sb = new StringBuilder();
        if (withMedian) {
            sb.append("中位 <b style='color:").append(C_FG).append("'>")
                    .append(String.format("%.1f", median)).append("</b> km");
        } else {
            sb.append("<b style='color:").append(C_FG).append("'>")
                    .append(String.format("%.1f", median)).append("</b> km");
        }
        if (!Double.isNaN(mean)) {
            sb.append(" &nbsp;/&nbsp; 均值 <span style='color:").append(C_SOFT).append("'>")
                    .append(String.format("%.1f", mean)).append("</span> km");
        }
        if (!Double.isNaN(p90)) {
            sb.append(" &nbsp;/&nbsp; P90 <span style='color:").append(C_SOFT).append("'>")
                    .append(String.format("%.1f", p90)).append("</span> km");
        }
        if (!Double.isNaN(depthMedian)) {
            sb.append(" &nbsp;/&nbsp; 深度中位 <span style='color:").append(C_SOFT).append("'>")
                    .append(String.format("%.1f", depthMedian)).append("</span> km");
        }
        return sb.toString();
    }

    // ------------------------------------------------------------------ 徽章

    /**
     * 顶部左侧的"AI 徽章"：圆角矩形 + 居中双层环（根据状态变色）+ 角点装饰。
     * 完全静态绘制，颜色由外部状态驱动。
     */
    private static final class BadgePanel extends JPanel {
        private Color stateColor = WARN;

        void setState(Color c) {
            this.stateColor = c;
            repaint();
        }

        @Override
        protected void paintComponent(Graphics g0) {
            super.paintComponent(g0);
            Graphics2D g = (Graphics2D) g0.create();
            g.setRenderingHint(RenderingHints.KEY_ANTIALIASING, RenderingHints.VALUE_ANTIALIAS_ON);
            int w = getWidth();
            int h = getHeight();
            int pad = 3;
            int arc = 10;
            int r = w - 2 * pad;
            int x0 = (w - r) / 2;
            int y0 = (h - r) / 2;

            // 外发光
            g.setColor(GLOW);
            g.fillRoundRect(x0 - 3, y0 - 3, r + 6, r + 6, arc + 6, arc + 6);
            // 徽章底
            g.setColor(new Color(28, 38, 54));
            g.fillRoundRect(x0, y0, r, r, arc, arc);
            // 边框
            g.setColor(new Color(stateColor.getRed(), stateColor.getGreen(), stateColor.getBlue(), 180));
            g.drawRoundRect(x0, y0, r, r, arc, arc);
            // 内部环 + 实心点
            int cx = w / 2;
            int cy = h / 2;
            int rOuter = r / 2 - 3;
            int rInner = Math.max(3, r / 2 - 8);
            g.setColor(new Color(stateColor.getRed(), stateColor.getGreen(), stateColor.getBlue(), 80));
            g.fillOval(cx - rOuter, cy - rOuter, rOuter * 2, rOuter * 2);
            g.setColor(stateColor);
            g.fillOval(cx - rInner, cy - rInner, rInner * 2, rInner * 2);
            // 角点装饰
            g.setColor(new Color(stateColor.getRed(), stateColor.getGreen(), stateColor.getBlue(), 180));
            int dot = 2;
            int inset = pad + 4;
            g.fillOval(x0 + inset, y0 + inset, dot, dot);
            g.fillOval(x0 + r - inset - dot, y0 + inset, dot, dot);
            g.fillOval(x0 + inset, y0 + r - inset - dot, dot, dot);
            g.fillOval(x0 + r - inset - dot, y0 + r - inset - dot, dot, dot);
            g.dispose();
        }
    }

    // ------------------------------------------------------------------ 直方图

    /** 小型直方图面板：10 桶柱状图 + 实测中位虚线 + 标题与轴标签，纯 Java2D 绘制。 */
    private static final class HistogramPanel extends JPanel {
        private final String title;
        private final double maxKm;
        private final Color barColor;
        private int[] data;
        private double median = -1;

        HistogramPanel(String title, double maxKm, Color barColor) {
            this.title = title;
            this.maxKm = maxKm;
            this.barColor = barColor;
            setPreferredSize(new Dimension(220, 130));
        }

        void setData(int[] d, double median) {
            this.data = d;
            this.median = median;
            repaint();
        }

        @Override
        protected void paintComponent(Graphics g0) {
            super.paintComponent(g0);
            Graphics2D g = (Graphics2D) g0.create();
            g.setRenderingHint(RenderingHints.KEY_TEXT_ANTIALIASING, RenderingHints.VALUE_TEXT_ANTIALIAS_ON);
            g.setRenderingHint(RenderingHints.KEY_ANTIALIASING, RenderingHints.VALUE_ANTIALIAS_ON);
            int w = getWidth();
            int h = getHeight();
            g.setFont(new Font(Font.SANS_SERIF, Font.PLAIN, 10));
            g.setColor(DIM);
            g.drawString(title, 6, 14);
            if (data == null) {
                g.drawString("自检运行中…", 6, h / 2);
                g.dispose();
                return;
            }

            int left = 8;
            int right = w - 8;
            int top = 22;
            int bottom = h - 18;
            int max = 1;
            for (int v : data) {
                max = Math.max(max, v);
            }
            // 基线
            g.setColor(new Color(60, 80, 108, 140));
            g.drawLine(left, bottom, right, bottom);

            // 实测中位虚线（柔和青蓝）
            if (median > 0 && median < maxKm) {
                int mx = (int) (left + median / maxKm * (right - left));
                g.setColor(new Color(110, 197, 230, 200));
                g.setStroke(new BasicStroke(1.2f, BasicStroke.CAP_BUTT,
                        BasicStroke.JOIN_MITER, 10f, new float[]{4f, 3f}, 0f));
                g.drawLine(mx, top - 2, mx, bottom);
                g.setStroke(new BasicStroke(1f));
                g.setFont(new Font(Font.SANS_SERIF, Font.PLAIN, 9));
                String lab = String.format("中位 %.1f km", median);
                FontMetrics fm = g.getFontMetrics();
                int tx = Math.max(left, Math.min(right - fm.stringWidth(lab), mx - fm.stringWidth(lab) / 2));
                g.setColor(new Color(110, 197, 230, 230));
                g.drawString(lab, tx, top - 4);
            }

            // 柱子
            int n = data.length;
            double bw = (double) (right - left) / n;
            for (int i = 0; i < n; i++) {
                int bh = (int) Math.round((double) data[i] / max * (bottom - top));
                int x = (int) Math.round(left + i * bw) + 1;
                int bwPx = Math.max(2, (int) Math.round(bw) - 2);
                g.setColor(barColor);
                g.fillRect(x, bottom - bh, bwPx, bh);
                g.setColor(new Color(barColor.getRed(), barColor.getGreen(), barColor.getBlue(), 80));
                g.fillRect(x, bottom - bh, bwPx, Math.min(4, bh));
            }

            // 轴标签
            g.setColor(DIM);
            g.setFont(new Font(Font.SANS_SERIF, Font.PLAIN, 9));
            g.drawString("0", left, h - 4);
            String rightLab = (int) maxKm + " km";
            int rw = g.getFontMetrics().stringWidth(rightLab);
            g.drawString(rightLab, right - rw, h - 4);
        }
    }
}
