package net.globalquake.ai;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.lang.reflect.Field;
import java.util.ArrayList;
import java.util.List;
import java.util.Properties;

/**
 * AI 子系统管理器(单例)。
 *
 * <p>负责后台加载模型与运行自检,维护运行状态、融合权重以及界面显示开关,
 * 并把用户设置持久化到数据目录下的 {@code ai.properties}。</p>
 *
 * <p>关于"加权融合":震中定位在服务器端完成,客户端拿不到台站到时,因此这里的融合权重
 * 是 AI 预测与原算法(服务器定位)结果的融合系数,供界面展示与调节,并为将来在服务器端
 * 进行真正的融合预留统一参数。权重 wAi 表示 AI 结果占比,wAlgo = 1 - wAi。</p>
 */
public final class AIManager {

    public enum State { LOADING, READY, FAILED }

    private static volatile AIManager instance;

    private volatile State state = State.LOADING;
    private volatile SelfCheckResult selfCheck;
    private volatile Throwable error;

    private final Properties props = new Properties();
    private final File propsFile;

    private double weightAi = 0.5;
    private boolean showWindow = true;
    private boolean showOverlay = true;

    private final List<Runnable> listeners = new ArrayList<>();

    private AIManager() {
        this.propsFile = new File(resolveDataDir(), "ai.properties");
        loadProps();
        start();
    }

    public static AIManager get() {
        AIManager local = instance;
        if (local == null) {
            synchronized (AIManager.class) {
                if (instance == null) {
                    instance = new AIManager();
                }
                local = instance;
            }
        }
        return local;
    }

    /** 在后台线程加载模型并运行自检,不阻塞 UI / 主程序启动。 */
    private void start() {
        Thread t = new Thread(() -> {
            try {
                EpicenterAI ai = EpicenterAI.get();
                if (ai == null) {
                    throw new IllegalStateException("模型加载失败", EpicenterAI.error());
                }
                SelfCheckResult r = SelfCheck.run();
                selfCheck = r;
                state = r.ok ? State.READY : State.FAILED;
                if (!r.ok) {
                    error = new IllegalStateException(r.message);
                }
            } catch (Throwable th) {
                error = th;
                state = State.FAILED;
            }
            fireChanged();
        }, "Cinnabar-AI-Loader");
        t.setDaemon(true);
        t.start();
    }

    // ------------------------------------------------------------------ 状态
    public State state() {
        return state;
    }

    public SelfCheckResult selfCheck() {
        return selfCheck;
    }

    public Throwable error() {
        return error;
    }

    public EpicenterAI model() {
        return EpicenterAI.get();
    }

    // ------------------------------------------------------------------ 融合权重
    public double weightAi() {
        return weightAi;
    }

    public double weightAlgo() {
        return 1.0 - weightAi;
    }

    public void setWeightAi(double w) {
        this.weightAi = Math.max(0.0, Math.min(1.0, w));
        saveProps();
        fireChanged();
    }

    // ------------------------------------------------------------------ 显示开关
    public boolean showWindowAtStartup() {
        return showWindow;
    }

    public void setShowWindowAtStartup(boolean v) {
        this.showWindow = v;
        saveProps();
        fireChanged();
    }

    public boolean showOverlay() {
        return showOverlay;
    }

    public void setShowOverlay(boolean v) {
        this.showOverlay = v;
        saveProps();
        fireChanged();
    }

    public void addListener(Runnable r) {
        synchronized (listeners) {
            listeners.add(r);
        }
    }

    private void fireChanged() {
        List<Runnable> copy;
        synchronized (listeners) {
            copy = new ArrayList<>(listeners);
        }
        for (Runnable r : copy) {
            try {
                r.run();
            } catch (Throwable ignored) {
                // 监听器异常不影响 AI 子系统
            }
        }
    }

    // ------------------------------------------------------------------ 持久化
    private void loadProps() {
        if (propsFile.exists()) {
            try (InputStream in = new FileInputStream(propsFile)) {
                props.load(in);
            } catch (Throwable ignored) {
                // 读取失败用默认值
            }
        }
        this.weightAi = parseDouble(props.getProperty("weight_ai"), 0.5);
        this.showWindow = parseBool(props.getProperty("show_window_at_startup"), true);
        this.showOverlay = parseBool(props.getProperty("show_overlay"), true);
    }

    private void saveProps() {
        props.setProperty("weight_ai", Double.toString(weightAi));
        props.setProperty("show_window_at_startup", Boolean.toString(showWindow));
        props.setProperty("show_overlay", Boolean.toString(showOverlay));
        try {
            File parent = propsFile.getParentFile();
            if (parent != null && !parent.exists()) {
                parent.mkdirs();
            }
            try (OutputStream out = new FileOutputStream(propsFile)) {
                props.store(out, "Cinnabar AI settings");
            }
        } catch (Throwable ignored) {
            // 持久化失败不影响运行
        }
    }

    private static double parseDouble(String s, double def) {
        try {
            return s == null ? def : Double.parseDouble(s.trim());
        } catch (NumberFormatException e) {
            return def;
        }
    }

    private static boolean parseBool(String s, boolean def) {
        return s == null ? def : Boolean.parseBoolean(s.trim());
    }

    /** 尽量复用主程序的数据目录(net.globalquake.client.main.Main.MAIN_FOLDER),失败则用 ./data。 */
    private static File resolveDataDir() {
        try {
            Class<?> mainClass = Class.forName("net.globalquake.client.main.Main");
            Field f = mainClass.getField("MAIN_FOLDER");
            Object val = f.get(null);
            if (val instanceof File) {
                return (File) val;
            }
        } catch (Throwable ignored) {
            // 主类尚未加载或不可用,回退
        }
        return new File("data");
    }
}
