package net.globalquake.ai;

import javax.swing.JCheckBoxMenuItem;
import javax.swing.JComponent;
import javax.swing.JFrame;
import javax.swing.JMenu;
import javax.swing.JMenuBar;
import javax.swing.JPanel;
import javax.swing.SwingUtilities;
import javax.swing.WindowConstants;
import java.awt.Component;
import java.awt.Container;
import java.awt.Frame;
import java.awt.Graphics;
import java.awt.Graphics2D;
import java.awt.Rectangle;
import java.awt.Window;
import java.util.ArrayDeque;
import java.util.Deque;

/**
 * Cinnabar AI 增强版启动入口。
 *
 * <p>包装原始主类 {@code net.globalquake.client.main.Main}:先在后台启动 AI 子系统
 * (加载模型、运行自检),再启动原程序;主窗口出现后在 EDT 上装配全部 AI 界面:</p>
 * <ul>
 *   <li>地图角落的 AI 状态条 —— 通过主窗口的透明 glassPane 绘制(鼠标事件穿透),
 *       不修改任何主程序字节码;</li>
 *   <li>"选项"菜单中的两个显示开关 —— 运行时追加菜单项,与 {@link AIManager}
 *       及 AI 信息窗口内的复选框双向同步;</li>
 *   <li>{@link AIInfoWindow} 独立信息窗口 —— 按"启动时显示"开关决定是否自动弹出。</li>
 * </ul>
 *
 * <p>原始 GlobalQuake/Cinnabar 逻辑完全不被修改,AI 能力以附加方式接入;
 * 所有装配代码均有异常保护,任何失败都不影响主程序运行。</p>
 */
public final class AILauncher {

    private static volatile AIInfoWindow aiWindow;

    private AILauncher() {
    }

    public static void main(String[] args) {
        // 触发 AI 子系统初始化(后台守护线程加载模型 + 自检,不阻塞)
        AIManager.get();

        Thread launcher = new Thread(() -> {
            try {
                Frame mainWindow = waitForMainWindow(120);
                if (mainWindow instanceof JFrame) {
                    final JFrame frame = (JFrame) mainWindow;
                    SwingUtilities.invokeLater(() -> installUi(frame));
                }
            } catch (Throwable ignored) {
                // AI 界面装配失败不影响主程序
            }
        }, "Cinnabar-AI-Launcher");
        launcher.setDaemon(true);
        launcher.start();

        // 启动原始主程序(会阻塞在 EDT 事件循环)
        net.globalquake.client.main.Main.main(args);
    }

    /** 在主窗口上装配 AI 界面:地图状态条、选项菜单开关、AI 信息窗口。 */
    private static void installUi(JFrame frame) {
        try {
            installOverlay(frame);
            installMenu(frame);
            if (AIManager.get().showWindowAtStartup()) {
                showAiWindow(frame);
            }
        } catch (Throwable ignored) {
            // 任何装配异常都不得影响主程序
        }
    }

    // ------------------------------------------------------------------ 地图状态条

    /**
     * 通过透明 glassPane 在主窗口上绘制 AI 状态条。
     *
     * <p>相比字节码注入地图面板的绘制方法,本方案零修改主程序类文件、无 VerifyError 风险:
     * glassPane 覆盖整个主窗口,{@code contains()} 恒返回 false 使鼠标/键盘事件完全穿透;
     * {@code AIOverlay} 自行决定绘制位置并受 showOverlay 开关控制;
     * 1 秒定时重绘以刷新"加载中 → 就绪"等状态。</p>
     */
    private static void installOverlay(JFrame frame) {
        Component existing = frame.getGlassPane();
        // 仅替换 Swing 默认 glassPane(普通 JPanel);若主程序自定义了 glassPane 则跳过,避免破坏原功能
        if (existing != null && existing.getClass() != JPanel.class) {
            return;
        }
        final Component[] mapHolder = new Component[1];
        JComponent glass = new JComponent() {
            @Override
            protected void paintComponent(Graphics g) {
                try {
                    Component map = mapHolder[0];
                    if (map == null) {
                        map = findMapPanel(frame);
                        mapHolder[0] = map;
                    }
                    Rectangle bounds = null;
                    if (map != null && map.getParent() != null) {
                        bounds = SwingUtilities.convertRectangle(map.getParent(), map.getBounds(), this);
                    }
                    AIOverlay.render((Graphics2D) g, bounds);
                } catch (Throwable ignored) {
                    // 绘制异常不得影响主界面
                }
            }

            @Override
            public boolean contains(int x, int y) {
                return false; // 鼠标事件穿透到主程序界面
            }
        };
        glass.setOpaque(false);
        frame.setGlassPane(glass);
        glass.setVisible(true);

        // 事件驱动重绘:仅在 AI 状态/开关/权重变化时刷新状态条。
        // 不做定时全屏重绘——overlay 覆盖地图区域,定时重绘会连带地图面板
        // 一起重绘,而地图渲染开销极大,会压垮 EDT。
        AIManager.get().addListener(glass::repaint);
        glass.repaint();
    }

    /** 在组件树中查找地图面板(绘制时间文字的 net.globalquake.client.h.d.* 面板,取面积最大者)。 */
    private static Component findMapPanel(JFrame frame) {
        Component best = null;
        int bestArea = 0;
        Deque<Container> stack = new ArrayDeque<>();
        stack.push(frame.getContentPane());
        while (!stack.isEmpty()) {
            Container c = stack.pop();
            for (Component child : c.getComponents()) {
                if (child instanceof Container) {
                    stack.push((Container) child);
                }
                if (child.getClass().getName().startsWith("net.globalquake.client.h.d.")
                        && child.getWidth() > 400 && child.getHeight() > 300) {
                    int area = child.getWidth() * child.getHeight();
                    if (area > bestArea) {
                        bestArea = area;
                        best = child;
                    }
                }
            }
        }
        return best;
    }

    // ------------------------------------------------------------------ 选项菜单开关

    /** 在"选项"菜单中追加 AI 窗口与地图状态条的显示开关(运行时装配,不改字节码)。 */
    private static void installMenu(JFrame frame) {
        JMenuBar bar = frame.getJMenuBar();
        if (bar == null) {
            return;
        }
        JMenu options = null;
        for (int i = 0; i < bar.getMenuCount(); i++) {
            JMenu m = bar.getMenu(i);
            String text = m == null ? null : m.getText();
            if (text != null && (text.contains("选项") || text.toLowerCase().contains("option"))) {
                options = m;
                break;
            }
        }
        if (options == null) {
            return;
        }

        final AIManager mgr = AIManager.get();
        options.addSeparator();

        final JCheckBoxMenuItem windowItem =
                new JCheckBoxMenuItem("AI 震中预测窗口", mgr.showWindowAtStartup());
        final JCheckBoxMenuItem overlayItem =
                new JCheckBoxMenuItem("地图 AI 状态条", mgr.showOverlay());

        windowItem.addActionListener(e -> {
            boolean on = windowItem.isSelected();
            mgr.setShowWindowAtStartup(on);
            if (on) {
                showAiWindow(frame);
            } else {
                hideAiWindow();
            }
        });
        overlayItem.addActionListener(e -> {
            mgr.setShowOverlay(overlayItem.isSelected());
            frame.getGlassPane().repaint();
        });

        options.add(windowItem);
        options.add(overlayItem);

        // AI 信息窗口内复选框/权重的改动经 AIManager 监听器反向同步菜单勾选状态
        mgr.addListener(() -> SwingUtilities.invokeLater(() -> {
            windowItem.setSelected(mgr.showWindowAtStartup());
            overlayItem.setSelected(mgr.showOverlay());
        }));
    }

    // ------------------------------------------------------------------ AI 信息窗口

    /** 显示(必要时创建)AI 信息窗口,定位在主窗口右侧。 */
    private static void showAiWindow(JFrame owner) {
        try {
            if (aiWindow == null) {
                // 点 X 仅隐藏窗口;"启动时显示"只由选项菜单/AI 窗口内复选框显式控制
                AIInfoWindow w = new AIInfoWindow();
                w.setDefaultCloseOperation(WindowConstants.HIDE_ON_CLOSE);
                aiWindow = w;
            }
            AIInfoWindow w = aiWindow;
            w.setLocation(owner.getX() + owner.getWidth() + 24, owner.getY() + 60);
            w.setVisible(true);
            w.toFront();
        } catch (Throwable ignored) {
            // 窗口弹出失败不影响主程序
        }
    }

    private static void hideAiWindow() {
        try {
            if (aiWindow != null) {
                aiWindow.setVisible(false);
            }
        } catch (Throwable ignored) {
            // 忽略
        }
    }

    /**
     * 轮询等待主窗口出现。启动闪屏宽约 780px 且很快被 dispose,主窗口 pack 后宽约 1000px,
     * 因此用"可见且宽度 > 800、标题含 Cinnabar 的 Frame"判定主窗口(排除 AI 自己的窗口)。
     */
    private static Frame waitForMainWindow(int timeoutSeconds) throws InterruptedException {
        long deadline = System.currentTimeMillis() + timeoutSeconds * 1000L;
        while (System.currentTimeMillis() < deadline) {
            Thread.sleep(1000L);
            for (Window w : Window.getWindows()) {
                if (w instanceof Frame && w.isShowing() && w.getWidth() > 800) {
                    Frame f = (Frame) w;
                    String title = f.getTitle();
                    if (title != null && title.contains("Cinnabar")
                            && !f.getClass().getName().startsWith("net.globalquake.ai.")) {
                        return f;
                    }
                }
            }
        }
        return null;
    }
}
