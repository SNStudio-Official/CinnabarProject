package net.globalquake.ai;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;

import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;

/**
 * 精度自检(v0.1 硬化):
 *
 * <ol>
 *   <li>逐样本:在 ai/selfcheck_samples.json 上推理,与 Python 对同一输入的输出/误差逐条比较,
 *       取最大偏差,而不是只看中位误差;</li>
 *   <li>逐层:在 ai/golden_vectors.json 的固定输入上比对每一层激活值(相对/绝对混合容差);</li>
 *   <li>绑定:校验样本/金标准的 schema_version、模型指纹(trained_at / n_params / input_dim)
 *       与缩放系数,防止"权重换了但样本没换"的静默不一致。</li>
 * </ol>
 *
 * <p>旧部署只有 schema 1 的样本(无逐样本 out)与无金标准文件时,自动退化为中位校验并给出提示,
 * 不影响主程序启动。</p>
 */
public final class SelfCheck {

    private static final String SAMPLES_RESOURCE = "ai/selfcheck_samples.json";
    private static final String GOLDEN_RESOURCE = "ai/golden_vectors.json";

    private static final int SAMPLES_SCHEMA_MIN = 1;
    private static final int SAMPLES_SCHEMA_MAX = 2;

    /** 逐样本判定阈值(与 ai/export_selfcheck.py 的 tolerance 一致)。 */
    public static final double OUT_ABS_TOL = 1e-5;
    public static final double ERR_DELTA_TOL_KM = 0.002;
    /** 逐层判定阈值(与 ai/export_golden.py 的 tolerance 一致)。 */
    public static final double GOLDEN_RTOL = 1e-5;
    public static final double GOLDEN_ATOL = 1e-6;

    private SelfCheck() {
    }

    public static SelfCheckResult run() {
        EpicenterAI ai = EpicenterAI.get();
        if (ai == null) {
            return SelfCheckResult.failed("模型未加载: "
                    + (EpicenterAI.error() == null ? "未知" : EpicenterAI.error().getMessage()));
        }
        long t0 = System.currentTimeMillis();
        try {
            JsonObject root = readJson(SAMPLES_RESOURCE);
            if (root == null) {
                return SelfCheckResult.failed("找不到自检样本资源: " + SAMPLES_RESOURCE);
            }
            int schema = intOf(root, "schema_version", 1);
            if (schema < SAMPLES_SCHEMA_MIN || schema > SAMPLES_SCHEMA_MAX) {
                return SelfCheckResult.failed("自检样本格式不支持: schema_version=" + schema
                        + "(客户端支持 " + SAMPLES_SCHEMA_MIN + ".." + SAMPLES_SCHEMA_MAX + ")");
            }
            String mismatch = checkModelBinding(ai, root);
            if (mismatch != null) {
                return SelfCheckResult.failed(mismatch);
            }
            if (schema < 2 && ai.splitStrategy != null && !ai.splitStrategy.isEmpty()) {
                // v0.1 模型(带事件级切分信息)必须配 v2 样本,否则无法逐样本校验
                return SelfCheckResult.failed("自检样本过旧(无逐样本输出),与 v0.1 模型不匹配;"
                        + "请重新运行 ai/export_selfcheck.py 并部署到 bin/Cinnabar/ai/");
            }
            mismatch = checkScales(ai, root);
            if (mismatch != null) {
                return SelfCheckResult.failed(mismatch);
            }

            JsonObject base = root.getAsJsonObject("python_baseline");
            double pyMedian = d(base, "median_km");
            double pyMean = d(base, "mean_km");
            double pyP90 = d(base, "p90_km");
            double pyP99 = d(base, "p99_km");
            double pyMedianDepth = d(base, "median_depth_km");

            JsonArray samples = root.getAsJsonArray("samples");
            int n = samples == null ? 0 : samples.size();
            if (n == 0) {
                return SelfCheckResult.failed("自检样本为空: " + SAMPLES_RESOURCE);
            }
            double[] errs = new double[n];
            double[] depthErrs = new double[n];
            double maxOutDelta = 0.0;
            double maxErrDelta = 0.0;
            boolean perSample = false;

            for (int i = 0; i < n; i++) {
                JsonObject s = samples.get(i).getAsJsonObject();
                JsonArray xArr = s.getAsJsonArray("x");
                // 严格校验:不允许静默补零/截断,否则 forwardLayers 的维度校验会被绕过
                if (xArr == null || xArr.size() != ai.inputDim) {
                    return SelfCheckResult.failed("样本 #" + i + " 特征维度不符: 期望 " + ai.inputDim
                            + ", 实际 " + (xArr == null ? "null" : String.valueOf(xArr.size())));
                }
                double[] x = new double[ai.inputDim];
                for (int k = 0; k < x.length; k++) {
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

                if (s.has("out") && s.get("out").isJsonArray()) {
                    perSample = true;
                    JsonArray pyOut = s.getAsJsonArray("out");
                    for (int k = 0; k < out.length && k < pyOut.size(); k++) {
                        maxOutDelta = Math.max(maxOutDelta,
                                Math.abs(out[k] - pyOut.get(k).getAsDouble()));
                    }
                    if (s.has("err_km") && !s.get("err_km").isJsonNull()) {
                        maxErrDelta = Math.max(maxErrDelta,
                                Math.abs(errs[i] - s.get("err_km").getAsDouble()));
                    }
                }
            }

            double jMedian = median(errs);
            double jMean = mean(errs);
            double jP90 = percentile(errs, 90);
            double jP99 = percentile(errs, 99);
            double jMedianDepth = median(depthErrs);
            long elapsed = System.currentTimeMillis() - t0;

            Golden golden = checkGolden(ai);

            boolean ok;
            String msg;
            if (perSample) {
                ok = maxOutDelta <= OUT_ABS_TOL && maxErrDelta <= ERR_DELTA_TOL_KM && golden.ok;
                msg = String.format(
                        "逐样本 |Δout|max=%.2e(限 %.0e), |Δerr|max=%.4fkm(限 %.3fkm); %s",
                        maxOutDelta, OUT_ABS_TOL, maxErrDelta, ERR_DELTA_TOL_KM, golden.summary());
            } else {
                double delta = Math.abs(jMedian - pyMedian);
                ok = delta <= 3.0 && golden.ok;
                msg = String.format("旧格式样本(无逐样本输出),仅中位校验 Δ=%.2fkm; %s",
                        delta, golden.summary());
            }

            return new SelfCheckResult(n, elapsed, perSample, maxOutDelta, maxErrDelta,
                    jMedian, jMean, jP90, jP99, jMedianDepth,
                    pyMedian, pyMean, pyP90, pyP99, pyMedianDepth,
                    golden.vectors, golden.maxTolRatio, golden.ok, golden.skipped,
                    histogram(errs, 300.0), histogram(depthErrs, 200.0), ok, msg);
        } catch (Throwable t) {
            return SelfCheckResult.failed("自检失败: " + t);
        }
    }

    // ------------------------------------------------------------------ 金标准

    private static Golden checkGolden(EpicenterAI ai) {
        JsonObject root;
        try {
            root = readJson(GOLDEN_RESOURCE);
        } catch (Throwable t) {
            return Golden.failed("金标准读取失败: " + t.getMessage());
        }
        if (root == null) {
            return Golden.skipped("未找到金标准向量(旧部署),跳过逐层比对");
        }
        int schema = intOf(root, "schema_version", -1);
        if (schema != 1) {
            return Golden.failed("金标准格式不支持: schema_version=" + schema);
        }
        String mismatch = checkModelBinding(ai, root);
        if (mismatch != null) {
            return Golden.failed(mismatch);
        }
        JsonArray vectors = root.getAsJsonArray("vectors");
        if (vectors == null || vectors.size() == 0) {
            return Golden.failed("金标准向量为空");
        }
        double maxRatio = 0.0;
        for (int v = 0; v < vectors.size(); v++) {
            JsonObject vec = vectors.get(v).getAsJsonObject();
            JsonArray xArr = vec.getAsJsonArray("x");
            // 与样本侧同样严格:维度不符直接报错,不做补零/截断
            if (xArr == null || xArr.size() != ai.inputDim) {
                return Golden.failed("金标准向量 #" + v + " 特征维度不符: 期望 " + ai.inputDim
                        + ", 实际 " + (xArr == null ? "null" : String.valueOf(xArr.size())));
            }
            double[] x = new double[ai.inputDim];
            for (int k = 0; k < x.length; k++) {
                x[k] = xArr.get(k).getAsDouble();
            }
            JsonArray layers = vec.getAsJsonArray("layers");
            double[][] javaLayers;
            try {
                javaLayers = ai.forwardLayers(x);
            } catch (Throwable t) {
                return Golden.failed("金标准前向失败: " + t.getMessage());
            }
            if (layers.size() != javaLayers.length) {
                return Golden.failed("金标准层数与模型不一致: " + layers.size() + " vs " + javaLayers.length);
            }
            for (int l = 0; l < javaLayers.length; l++) {
                JsonArray pyLayer = layers.get(l).getAsJsonArray();
                if (pyLayer.size() != javaLayers[l].length) {
                    return Golden.failed("金标准第 " + l + " 层维度不一致: "
                            + pyLayer.size() + " vs " + javaLayers[l].length);
                }
                for (int k = 0; k < pyLayer.size(); k++) {
                    double p = pyLayer.get(k).getAsDouble();
                    double diff = Math.abs(javaLayers[l][k] - p);
                    // 容差占用率:<=1 即通过(0 表示与 Python 完全一致)
                    double ratio = diff / (GOLDEN_ATOL + GOLDEN_RTOL * Math.abs(p));
                    maxRatio = Math.max(maxRatio, ratio);
                    if (ratio > 1.0) {
                        return Golden.failed(String.format(
                                "逐层比对失败: 向量 %d 第 %d 层第 %d 维 |Δ|=%.3e,容差占用 %.2f",
                                v, l, k, diff, ratio));
                    }
                }
            }
        }
        return new Golden(vectors.size(), maxRatio, true, false, "");
    }

    /** 金标准/样本与模型指纹绑定,防止"权重换了、资源没换"。 */
    private static String checkModelBinding(EpicenterAI ai, JsonObject root) {
        if (!root.has("model") || !root.get("model").isJsonObject()) {
            return null;
        }
        JsonObject m = root.getAsJsonObject("model");
        String trainedAt = str(m, "trained_at", "");
        if (!trainedAt.isEmpty() && !trainedAt.equals(ai.trainedAt)) {
            return "资源与模型不匹配: trained_at=" + trainedAt + ", 当前 " + ai.trainedAt
                    + ";请重新运行 ai/export*.py 并部署到 bin/Cinnabar/ai/";
        }
        int nParams = intOf(m, "n_params", -1);
        if (nParams >= 0 && nParams != ai.nParams) {
            return "资源与模型不匹配: n_params=" + nParams + ", 当前 " + ai.nParams;
        }
        int inputDim = intOf(m, "input_dim", -1);
        if (inputDim >= 0 && inputDim != ai.inputDim) {
            return "资源与模型不匹配: input_dim=" + inputDim + ", 当前 " + ai.inputDim;
        }
        return null;
    }

    private static String checkScales(EpicenterAI ai, JsonObject root) {
        if (!root.has("scales") || !root.get("scales").isJsonObject()) {
            return null;
        }
        JsonObject sc = root.getAsJsonObject("scales");
        double[][] pairs = {
                {d(sc, "out_dist_scale_km"), ai.outDistScaleKm},
                {d(sc, "depth_scale_km"), ai.depthScaleKm},
                {d(sc, "km_per_deg_lat"), ai.kmPerDegLat},
                {d(sc, "km_per_deg_lon"), ai.kmPerDegLon},
        };
        for (double[] p : pairs) {
            if (p[0] < 0) {
                continue;
            }
            if (Math.abs(p[0] - p[1]) > 1e-9 * Math.max(1.0, Math.abs(p[1]))) {
                return "自检样本缩放系数与模型不一致: " + p[0] + " vs " + p[1];
            }
        }
        return null;
    }

    // ------------------------------------------------------------------ 工具

    private static final class Golden {
        final int vectors;
        final double maxTolRatio;
        final boolean ok;
        final boolean skipped;
        final String detail;

        Golden(int vectors, double maxTolRatio, boolean ok, boolean skipped, String detail) {
            this.vectors = vectors;
            this.maxTolRatio = maxTolRatio;
            this.ok = ok;
            this.skipped = skipped;
            this.detail = detail;
        }

        static Golden skipped(String detail) {
            return new Golden(0, -1, true, true, detail);
        }

        static Golden failed(String detail) {
            return new Golden(0, -1, false, false, detail);
        }

        String summary() {
            if (!ok) {
                return detail;
            }
            if (skipped) {
                return detail;
            }
            return String.format("逐层金标准 %d 条通过(最大容差占用 %.2f)", vectors, maxTolRatio);
        }
    }

    private static JsonObject readJson(String resource) {
        try (InputStream in = openResource(resource)) {
            if (in == null) {
                return null;
            }
            return JsonParser.parseReader(
                    new InputStreamReader(in, StandardCharsets.UTF_8)).getAsJsonObject();
        } catch (java.io.IOException e) {
            throw new IllegalStateException("读取资源失败: " + resource, e);
        }
    }

    private static InputStream openResource(String resource) {
        InputStream in = ClassLoader.getSystemResourceAsStream(resource);
        if (in == null) {
            in = SelfCheck.class.getResourceAsStream("/" + resource);
        }
        return in;
    }

    private static int intOf(JsonObject o, String key, int def) {
        return o.has(key) && !o.get(key).isJsonNull() ? o.get(key).getAsInt() : def;
    }

    private static String str(JsonObject o, String key, String def) {
        return o.has(key) && !o.get(key).isJsonNull() ? o.get(key).getAsString() : def;
    }

    private static double d(JsonObject o, String key) {
        return o.has(key) && !o.get(key).isJsonNull() ? o.get(key).getAsDouble() : -1;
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
