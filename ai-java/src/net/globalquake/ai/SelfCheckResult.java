package net.globalquake.ai;

/**
 * 自检结果:逐层金标准比对 + 逐样本端到端比对 + Python 基准误差。
 *
 * <p>v0.1 起自检不再只看中位误差:对每一条样本比较 Java 与 Python 的归一化输出
 * ({@link #maxOutDelta}) 与震中误差({@link #maxErrDeltaKm}),并用固定金标准向量
 * 逐层比对激活值({@link #goldenMaxRelErr})。</p>
 */
public final class SelfCheckResult {

    public final int n;
    public final long elapsedMs;

    /** 样本是否带逐样本 Python 输出(schema_version >= 2) */
    public final boolean perSample;
    /** 逐样本归一化输出的最大绝对偏差 */
    public final double maxOutDelta;
    /** 逐样本震中误差(km)的最大绝对偏差 */
    public final double maxErrDeltaKm;

    // Java 端实测
    public final double javaMedianKm;
    public final double javaMeanKm;
    public final double javaP90Km;
    public final double javaP99Km;
    public final double javaMedianDepthKm;

    // Python 端基准(导出时写入)
    public final double pyMedianKm;
    public final double pyMeanKm;
    public final double pyP90Km;
    public final double pyP99Km;
    public final double pyMedianDepthKm;

    // 逐层金标准
    public final int goldenVectors;
    /** 逐层比对的容差占用率(<=1 通过,0 表示与 Python 完全一致) */
    public final double goldenMaxTolRatio;
    public final boolean goldenOk;
    public final boolean goldenSkipped;

    /** 震中误差直方图(10 桶, 0-300km, 每桶 30km, 超 300 计入末桶)。 */
    public final int[] epicenterHistogram;
    /** 深度误差直方图(10 桶, 0-200km, 每桶 20km, 超 200 计入末桶)。 */
    public final int[] depthHistogram;

    public final boolean ok;
    public final String message;

    SelfCheckResult(int n, long elapsedMs, boolean perSample,
                    double maxOutDelta, double maxErrDeltaKm,
                    double javaMedianKm, double javaMeanKm, double javaP90Km, double javaP99Km,
                    double javaMedianDepthKm,
                    double pyMedianKm, double pyMeanKm, double pyP90Km, double pyP99Km,
                    double pyMedianDepthKm,
                    int goldenVectors, double goldenMaxTolRatio, boolean goldenOk, boolean goldenSkipped,
                    int[] epicenterHistogram, int[] depthHistogram, boolean ok, String message) {
        this.n = n;
        this.elapsedMs = elapsedMs;
        this.perSample = perSample;
        this.maxOutDelta = maxOutDelta;
        this.maxErrDeltaKm = maxErrDeltaKm;
        this.javaMedianKm = javaMedianKm;
        this.javaMeanKm = javaMeanKm;
        this.javaP90Km = javaP90Km;
        this.javaP99Km = javaP99Km;
        this.javaMedianDepthKm = javaMedianDepthKm;
        this.pyMedianKm = pyMedianKm;
        this.pyMeanKm = pyMeanKm;
        this.pyP90Km = pyP90Km;
        this.pyP99Km = pyP99Km;
        this.pyMedianDepthKm = pyMedianDepthKm;
        this.goldenVectors = goldenVectors;
        this.goldenMaxTolRatio = goldenMaxTolRatio;
        this.goldenOk = goldenOk;
        this.goldenSkipped = goldenSkipped;
        this.epicenterHistogram = epicenterHistogram;
        this.depthHistogram = depthHistogram;
        this.ok = ok;
        this.message = message;
    }

    /** 失败结果(模型/样本缺失、格式不符、模型与样本不匹配等)。 */
    static SelfCheckResult failed(String message) {
        return new SelfCheckResult(0, 0, false, -1, -1,
                -1, -1, -1, -1, -1, -1, -1, -1, -1, -1,
                0, -1, false, true,
                null, null, false, message);
    }

    /** Java 与 Python 中位误差的绝对偏差(km)。 */
    public double medianDeltaKm() {
        return Math.abs(javaMedianKm - pyMedianKm);
    }
}
