package net.globalquake.ai;

/** 自检结果:Java 端在独立样本集上推理得到的误差,以及 Python 端基准误差。 */
public final class SelfCheckResult {

    public final int n;
    public final long elapsedMs;

    // Java 端实测
    public final double javaMedianKm;
    public final double javaMeanKm;
    public final double javaP90Km;
    public final double javaMedianDepthKm;

    // Python 端基准(导出时写入)
    public final double pyMedianKm;
    public final double pyMeanKm;
    public final double pyP90Km;
    public final double pyMedianDepthKm;

    /** 震中误差直方图(10 桶, 0-300km, 每桶 30km, 超 300 计入末桶)。 */
    public final int[] epicenterHistogram;
    /** 深度误差直方图(10 桶, 0-200km, 每桶 20km, 超 200 计入末桶)。 */
    public final int[] depthHistogram;

    public final boolean ok;
    public final String message;

    public SelfCheckResult(int n, long elapsedMs,
                           double javaMedianKm, double javaMeanKm, double javaP90Km, double javaMedianDepthKm,
                           double pyMedianKm, double pyMeanKm, double pyP90Km, double pyMedianDepthKm,
                           int[] epicenterHistogram, int[] depthHistogram,
                           boolean ok, String message) {
        this.n = n;
        this.elapsedMs = elapsedMs;
        this.javaMedianKm = javaMedianKm;
        this.javaMeanKm = javaMeanKm;
        this.javaP90Km = javaP90Km;
        this.javaMedianDepthKm = javaMedianDepthKm;
        this.pyMedianKm = pyMedianKm;
        this.pyMeanKm = pyMeanKm;
        this.pyP90Km = pyP90Km;
        this.pyMedianDepthKm = pyMedianDepthKm;
        this.epicenterHistogram = epicenterHistogram;
        this.depthHistogram = depthHistogram;
        this.ok = ok;
        this.message = message;
    }

    /** Java 与 Python 中位误差的绝对偏差(km),用于判断推理是否一致。 */
    public double medianDeltaKm() {
        return Math.abs(javaMedianKm - pyMedianKm);
    }
}
