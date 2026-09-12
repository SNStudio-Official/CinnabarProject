package net.globalquake.ai;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;

import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;

/**
 * 精度自检:在 Python 端导出的独立样本集(ai/selfcheck_samples.json)上运行 Java 推理,
 * 按与 Python(features.decode_output + train.eval_errors)完全相同的公式反归一化并计算
 * 震中 km 误差,把 Java 实测误差与 Python 基准误差对比,证明 Java 端推理正确、精度一致。
 */
public final class SelfCheck {

    private static final String RESOURCE = "ai/selfcheck_samples.json";

    private SelfCheck() {
    }

    public static SelfCheckResult run() {
        EpicenterAI ai = EpicenterAI.get();
        if (ai == null) {
            return new SelfCheckResult(0, 0, -1, -1, -1, -1, -1, -1, -1, -1, null, null, false,
                    "模型未加载: " + (EpicenterAI.error() == null ? "未知" : EpicenterAI.error().getMessage()));
        }
        long t0 = System.currentTimeMillis();
        try (InputStream in = openResource()) {
            if (in == null) {
                return new SelfCheckResult(0, 0, -1, -1, -1, -1, -1, -1, -1, -1, null, null, false,
                        "找不到自检样本资源: " + RESOURCE);
            }
            JsonObject root = JsonParser.parseReader(
                    new InputStreamReader(in, StandardCharsets.UTF_8)).getAsJsonObject();

            JsonObject base = root.getAsJsonObject("python_baseline");
            double pyMedian = base.get("median_km").getAsDouble();
            double pyMean = base.get("mean_km").getAsDouble();
            double pyP90 = base.get("p90_km").getAsDouble();
            double pyMedianDepth = base.has("median_depth_km") && !base.get("median_depth_km").isJsonNull()
                    ? base.get("median_depth_km").getAsDouble() : -1;

            JsonArray samples = root.getAsJsonArray("samples");
            int n = samples.size();
            double[] errs = new double[n];
            double[] depthErrs = new double[n];

            for (int i = 0; i < n; i++) {
                JsonObject s = samples.get(i).getAsJsonObject();
                JsonArray xArr = s.getAsJsonArray("x");
                double[] x = new double[ai.inputDim];
                for (int k = 0; k < x.length && k < xArr.size(); k++) {
                    x[k] = xArr.get(k).getAsDouble();
                }
                double refLat = s.get("ref_lat").getAsDouble();
                double refLon = s.get("ref_lon").getAsDouble();
                double eqLat = s.get("eq_lat").getAsDouble();
                double eqLon = s.get("eq_lon").getAsDouble();
                double eqDepth = s.get("eq_depth").getAsDouble();

                double[] out = ai.forward(x);

                // 反归一化(与 features.decode_output 一致)
                double ex = out[0] * ai.outDistScaleKm;
                double ey = out[1] * ai.outDistScaleKm;
                double depth = out[2] * ai.depthScaleKm;
                double cosRef = Math.cos(Math.toRadians(refLat));
                double lon = refLon + ex / (ai.kmPerDegLon * cosRef);
                double lat = refLat + ey / ai.kmPerDegLat;

                // 震中误差(与 train.eval_errors 一致,平面近似)
                double dLat = lat - eqLat;
                double dLon = (lon - eqLon) * Math.cos(Math.toRadians(eqLat));
                errs[i] = Math.hypot(dLat * ai.kmPerDegLat, dLon * ai.kmPerDegLon);
                depthErrs[i] = Math.abs(depth - eqDepth);
            }

            double jMedian = median(errs);
            double jMean = mean(errs);
            double jP90 = percentile(errs, 90);
            double jMedianDepth = median(depthErrs);
            long elapsed = System.currentTimeMillis() - t0;

            double delta = Math.abs(jMedian - pyMedian);
            boolean ok = delta <= 3.0;   // 浮点/双精度差异应远小于 3km
            String msg = ok
                    ? String.format("Java 与 Python 中位误差偏差 %.2fkm,推理一致", delta)
                    : String.format("中位误差偏差 %.2fkm 偏大,请检查权重/公式", delta);

            return new SelfCheckResult(n, elapsed, jMedian, jMean, jP90, jMedianDepth,
                    pyMedian, pyMean, pyP90, pyMedianDepth,
                    histogram(errs, 300.0), histogram(depthErrs, 200.0), ok, msg);
        } catch (Throwable t) {
            return new SelfCheckResult(0, System.currentTimeMillis() - t0, -1, -1, -1, -1,
                    -1, -1, -1, -1, null, null, false, "自检失败: " + t);
        }
    }

    /** 10 桶直方图,范围 0-maxKm,超出计入末桶。 */
    private static int[] histogram(double[] v, double maxKm) {
        int[] h = new int[10];
        for (double e : v) {
            int idx = (int) (e / maxKm * 10);
            h[Math.max(0, Math.min(9, idx))]++;
        }
        return h;
    }

    private static InputStream openResource() {
        InputStream in = ClassLoader.getSystemResourceAsStream(RESOURCE);
        if (in == null) {
            in = SelfCheck.class.getResourceAsStream("/" + RESOURCE);
        }
        return in;
    }

    private static double mean(double[] v) {
        double s = 0;
        for (double a : v) {
            s += a;
        }
        return s / v.length;
    }

    private static double median(double[] v) {
        return percentile(v, 50);
    }

    /** 与 numpy.percentile(线性插值)一致的百分位。 */
    private static double percentile(double[] v, double pct) {
        double[] a = v.clone();
        Arrays.sort(a);
        if (a.length == 1) {
            return a[0];
        }
        double rank = pct / 100.0 * (a.length - 1);
        int lo = (int) Math.floor(rank);
        int hi = (int) Math.ceil(rank);
        if (lo == hi) {
            return a[lo];
        }
        double frac = rank - lo;
        return a[lo] * (1 - frac) + a[hi] * frac;
    }
}
