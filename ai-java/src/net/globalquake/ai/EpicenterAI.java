package net.globalquake.ai;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;

import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;

/**
 * 震中预测 MLP 推理引擎(纯 Java 前向传播)。
 *
 * <p>权重与缩放参数从 classpath 资源 {@code /ai/epicenter_model.json} 加载,该文件由
 * Python 端(ai/export.py)导出。网络结构为 输入(36) -> 隐藏(96,ReLU) -> 隐藏(96,ReLU)
 * -> 输出(3,线性),输出三维依次为:东向偏移(归一化)、北向偏移(归一化)、深度(归一化)。</p>
 *
 * <p>前向计算与 Python 端 model.py 完全一致:{@code out = h · W + b}(W 形状为 [in][out]),
 * 隐藏层接 ReLU,输出层线性。</p>
 */
public final class EpicenterAI {

    private static final String MODEL_RESOURCE = "ai/epicenter_model.json";

    /** 客户端支持的模型格式版本(与 ai/export.py 的 schema_version 对应)。 */
    public static final int SCHEMA_VERSION = 1;

    private static volatile EpicenterAI instance;
    private static volatile Throwable loadError;

    // ---- 模型元信息 ----
    public final int schemaVersion;
    public final String name;
    public final String version;
    public final String trainedAt;
    public final String activation;
    public final int inputDim;
    public final int outputDim;
    public final int nParams;
    public final int[] hiddenSizes;

    // ---- 权重:weights[layer][in][out],biases[layer][out] ----
    public final double[][][] weights;
    public final double[][] biases;

    // ---- 缩放参数(与 Python config.py / features.py 一致) ----
    public final double distScaleKm;
    public final double timeScaleS;
    public final double outDistScaleKm;
    public final double depthScaleKm;
    public final double kmPerDegLat;
    public final double kmPerDegLon;
    public final int maxStations;

    // ---- 训练/验证误差(来自导出 JSON) ----
    public final double trainMedianKm;
    public final double trainMeanKm;
    public final double trainP90Km;
    public final double valMedianKm;
    public final double valMeanKm;
    public final double valP90Km;
    public final double valMedianDepthKm;
    /** 留出区域(跨分布)指标;旧模型 JSON 无此字段时为 -1 */
    public final double valRegionsMedianKm;
    public final double valRegionsMeanKm;
    public final double valRegionsP90Km;
    public final double valRegionsMedianDepthKm;
    public final boolean hasValRegions;
    /** 评估口径说明(同分布/跨分布的定义与旧口径由来) */
    public final String metricsNotes;
    /** 切分策略名,例如 event_holdout+region_holdout */
    public final String splitStrategy;

    private EpicenterAI(JsonObject root) {
        this.schemaVersion = root.has("schema_version") && !root.get("schema_version").isJsonNull()
                ? root.get("schema_version").getAsInt() : -1;
        if (this.schemaVersion != SCHEMA_VERSION) {
            throw new IllegalStateException("不支持的模型格式: schema_version=" + this.schemaVersion
                    + "(客户端支持 " + SCHEMA_VERSION + "),请用 ai/export.py 重新导出并部署到 bin/Cinnabar/ai/");
        }
        JsonObject model = root.getAsJsonObject("model");
        this.name = str(model, "name", "EpicenterPredictorMLP");
        this.version = str(model, "version", "1.0.0");
        this.trainedAt = str(model, "trained_at", "");
        this.activation = str(model, "activation", "relu");
        this.inputDim = model.get("input_dim").getAsInt();
        this.outputDim = model.get("output_dim").getAsInt();
        this.nParams = model.has("n_params") && !model.get("n_params").isJsonNull()
                ? model.get("n_params").getAsInt() : -1;
        this.hiddenSizes = toIntArray(model.getAsJsonArray("hidden_sizes"));

        this.weights = toDouble3(model.getAsJsonArray("weights"));
        this.biases = toDouble2(model.getAsJsonArray("biases"));

        // 加载期结构校验:层数/维度与元信息不一致时立即失败,避免推理时静默算错或数组越界
        if (weights.length != hiddenSizes.length + 1 || biases.length != weights.length) {
            throw new IllegalStateException("模型层数不一致: weights=" + weights.length
                    + ", biases=" + biases.length + ", hidden_sizes=" + hiddenSizes.length);
        }
        int layerIn = inputDim;
        for (int l = 0; l < weights.length; l++) {
            double[][] w = weights[l];
            int layerOut = biases[l].length;
            int firstRow = w.length > 0 ? w[0].length : -1;
            if (w.length != layerIn || firstRow != layerOut) {
                throw new IllegalStateException("模型第 " + l + " 层维度不一致: 期望 "
                        + layerIn + "x" + layerOut + ", 实际 " + w.length + "x" + firstRow);
            }
            for (double[] row : w) {
                if (row.length != layerOut) {
                    throw new IllegalStateException("模型第 " + l + " 层权重行长度不一致");
                }
            }
            layerIn = layerOut;
        }
        if (layerIn != outputDim) {
            throw new IllegalStateException("模型输出维度不一致: weights=" + layerIn + ", output_dim=" + outputDim);
        }

        JsonObject sc = model.getAsJsonObject("scales");
        this.distScaleKm = sc.get("dist_scale_km").getAsDouble();
        this.timeScaleS = sc.get("time_scale_s").getAsDouble();
        this.outDistScaleKm = sc.get("out_dist_scale_km").getAsDouble();
        this.depthScaleKm = sc.get("depth_scale_km").getAsDouble();
        this.kmPerDegLat = sc.get("km_per_deg_lat").getAsDouble();
        this.kmPerDegLon = sc.get("km_per_deg_lon").getAsDouble();
        this.maxStations = sc.get("max_stations").getAsInt();

        double tm = -1, tmean = -1, tp90 = -1, vm = -1, vmean = -1, vp90 = -1, vmd = -1;
        double rm = -1, rmean = -1, rp90 = -1, rmd = -1;
        boolean hasRegions = false;
        String notes = "";
        String splitName = "";
        if (model.has("training") && model.get("training").isJsonObject()) {
            JsonObject training = model.getAsJsonObject("training");
            JsonObject metrics = training.has("metrics") && training.get("metrics").isJsonObject()
                    ? training.getAsJsonObject("metrics") : null;
            if (metrics != null) {
                if (metrics.has("train")) {
                    JsonObject tr = metrics.getAsJsonObject("train");
                    tm = d(tr, "median_km");
                    tmean = d(tr, "mean_km");
                    tp90 = d(tr, "p90_km");
                }
                if (metrics.has("val")) {
                    JsonObject va = metrics.getAsJsonObject("val");
                    vm = d(va, "median_km");
                    vmean = d(va, "mean_km");
                    vp90 = d(va, "p90_km");
                    vmd = d(va, "median_depth_km");
                }
                if (metrics.has("val_regions")) {
                    JsonObject vr = metrics.getAsJsonObject("val_regions");
                    rm = d(vr, "median_km");
                    rmean = d(vr, "mean_km");
                    rp90 = d(vr, "p90_km");
                    rmd = d(vr, "median_depth_km");
                    hasRegions = rm >= 0;
                }
            }
            notes = str(training, "notes", "");
            if (training.has("split") && training.get("split").isJsonObject()) {
                splitName = str(training.getAsJsonObject("split"), "strategy", "");
            }
        }
        this.trainMedianKm = tm;
        this.trainMeanKm = tmean;
        this.trainP90Km = tp90;
        this.valMedianKm = vm;
        this.valMeanKm = vmean;
        this.valP90Km = vp90;
        this.valMedianDepthKm = vmd;
        this.valRegionsMedianKm = rm;
        this.valRegionsMeanKm = rmean;
        this.valRegionsP90Km = rp90;
        this.valRegionsMedianDepthKm = rmd;
        this.hasValRegions = hasRegions;
        this.metricsNotes = notes;
        this.splitStrategy = splitName;
    }

    /** 加载模型(单例)。失败时返回 null,可通过 {@link #error()} 查看异常。 */
    public static EpicenterAI get() {
        EpicenterAI local = instance;
        if (local != null) {
            return local;
        }
        synchronized (EpicenterAI.class) {
            if (instance == null && loadError == null) {
                try (InputStream in = openResource()) {
                    if (in == null) {
                        throw new IllegalStateException("找不到模型资源: " + MODEL_RESOURCE);
                    }
                    JsonObject root = JsonParser.parseReader(
                            new InputStreamReader(in, StandardCharsets.UTF_8)).getAsJsonObject();
                    instance = new EpicenterAI(root);
                } catch (Throwable t) {
                    loadError = t;
                }
            }
            return instance;
        }
    }

    public static Throwable error() {
        return loadError;
    }

    public static boolean ready() {
        return get() != null;
    }

    private static InputStream openResource() {
        InputStream in = ClassLoader.getSystemResourceAsStream(MODEL_RESOURCE);
        if (in == null) {
            in = EpicenterAI.class.getResourceAsStream("/" + MODEL_RESOURCE);
        }
        return in;
    }

    /**
     * 前向推理。
     *
     * @param x 长度为 {@link #inputDim} 的归一化特征向量
     * @return 长度为 {@link #outputDim} 的归一化输出 [东向偏移, 北向偏移, 深度]
     */
    public double[] forward(double[] x) {
        double[][] acts = forwardLayers(x);
        return acts[acts.length - 1];
    }

    /**
     * 逐层前向,返回每一层的激活值(包含输入层与输出层),供金标准逐层比对。
     *
     * @param x 长度为 {@link #inputDim} 的归一化特征向量
     * @return {@code [输入, 隐藏层1, ..., 输出]},长度为层数+1
     */
    public double[][] forwardLayers(double[] x) {
        if (x == null || x.length != inputDim) {
            throw new IllegalArgumentException("特征维度不符: 期望 " + inputDim
                    + ", 实际 " + (x == null ? "null" : x.length));
        }
        int layers = weights.length;
        double[][] acts = new double[layers + 1][];
        acts[0] = x.clone();
        double[] h = acts[0];
        for (int l = 0; l < layers; l++) {
            double[][] w = weights[l];      // [in][out]
            double[] b = biases[l];         // [out]
            int inDim = w.length;
            int outLen = b.length;
            double[] next = new double[outLen];
            for (int k = 0; k < inDim; k++) {
                double hk = h[k];
                if (hk == 0.0) {
                    continue;
                }
                double[] wk = w[k];
                for (int j = 0; j < outLen; j++) {
                    next[j] += hk * wk[j];
                }
            }
            boolean hidden = (l < layers - 1);
            for (int j = 0; j < outLen; j++) {
                double v = next[j] + b[j];
                if (hidden) {
                    v = Math.max(v, 0.0);   // ReLU
                }
                next[j] = v;
            }
            h = next;
            acts[l + 1] = h;
        }
        return acts;
    }

    /** 网络结构的可读描述,例如 "36-96-96-3"。 */
    public String architecture() {
        StringBuilder sb = new StringBuilder().append(inputDim);
        for (int hs : hiddenSizes) {
            sb.append('-').append(hs);
        }
        sb.append('-').append(outputDim);
        return sb.toString();
    }

    // ------------------------------------------------------------------ 工具
    private static String str(JsonObject o, String key, String def) {
        return o.has(key) && !o.get(key).isJsonNull() ? o.get(key).getAsString() : def;
    }

    private static double d(JsonObject o, String key) {
        return o.has(key) && !o.get(key).isJsonNull() ? o.get(key).getAsDouble() : -1;
    }

    private static int[] toIntArray(JsonArray arr) {
        int[] out = new int[arr.size()];
        for (int i = 0; i < arr.size(); i++) {
            out[i] = arr.get(i).getAsInt();
        }
        return out;
    }

    private static double[][] toDouble2(JsonArray arr) {
        double[][] out = new double[arr.size()][];
        for (int i = 0; i < arr.size(); i++) {
            JsonArray row = arr.get(i).getAsJsonArray();
            double[] r = new double[row.size()];
            for (int j = 0; j < row.size(); j++) {
                r[j] = row.get(j).getAsDouble();
            }
            out[i] = r;
        }
        return out;
    }

    private static double[][][] toDouble3(JsonArray arr) {
        double[][][] out = new double[arr.size()][][];
        for (int i = 0; i < arr.size(); i++) {
            out[i] = toDouble2(arr.get(i).getAsJsonArray());
        }
        return out;
    }
}
