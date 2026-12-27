"""纯 NumPy 实现的前馈神经网络(MLP)+ Adam 优化器。

网络结构:输入(36 = 12 个台站 × 3 特征) -> 96(ReLU) -> 96(ReLU) -> 3(线性),
由 config.HIDDEN_SIZES 与 features.MAX_STATIONS 决定(当前 96/96、12 个台站)。
实现要点:
- 前向/反向均手写,便于导出权重供 Java 端做一致推理;
- 使用 Adam(修正一阶/二阶矩);
- 均方误差损失,位置(x,y)与深度按权重 LOSS_DEPTH_W 加权。
"""
from __future__ import annotations

import json
import math

import numpy as np

from config import BATCH_SIZE, EPOCHS, HIDDEN_SIZES, LEARNING_RATE, LOSS_DEPTH_W, LOSS_LOC_W


class MLP:
    """支持任意层数的 MLP(隐藏层 ReLU,输出线性)。"""

    def __init__(self, input_dim: int, hidden_sizes: list[int], output_dim: int = 3, seed: int = 42) -> None:
        self.input_dim = input_dim
        self.hidden_sizes = list(hidden_sizes)
        self.output_dim = output_dim

        rng = np.random.default_rng(seed)
        sizes = [input_dim] + hidden_sizes + [output_dim]
        self.W: list[np.ndarray] = []
        self.b: list[np.ndarray] = []
        for i in range(len(sizes) - 1):
            # He 初始化
            scale = math.sqrt(2.0 / sizes[i])
            self.W.append(rng.normal(0.0, scale, size=(sizes[i], sizes[i + 1])).astype(np.float32))
            self.b.append(np.zeros(sizes[i + 1], dtype=np.float32))

        # Adam 状态
        self.mW = [np.zeros_like(w) for w in self.W]
        self.vW = [np.zeros_like(w) for w in self.W]
        self.mb = [np.zeros_like(b) for b in self.b]
        self.vb = [np.zeros_like(b) for b in self.b]
        self.t = 0

    # ------------------------------------------------------------------ 前向
    def forward(self, x: np.ndarray) -> list[np.ndarray]:
        """x: (..., input_dim)。返回各层输入列表(最后一层为输出)。"""
        acts = [x]
        h = x
        for i in range(len(self.W) - 1):
            z = h @ self.W[i] + self.b[i]
            h = np.maximum(z, 0.0)  # ReLU
            acts.append(h)
        out = h @ self.W[-1] + self.b[-1]
        acts.append(out)
        return acts

    def predict(self, x: np.ndarray) -> np.ndarray:
        return self.forward(x)[-1]

    # ---------------------------------------------------------------- 训练
    def loss(self, x: np.ndarray, y: np.ndarray) -> float:
        out = self.predict(x)
        loc = out[:, :2] - y[:, :2]      # (N,2)
        dep = out[:, 2] - y[:, 2]        # (N,)
        per_sample = LOSS_LOC_W * np.mean(loc * loc, axis=1) + LOSS_DEPTH_W * dep * dep
        return float(np.mean(per_sample))

    def train_step(self, x: np.ndarray, y: np.ndarray, lr: float) -> float:
        """对一批数据执行一次梯度更新,返回该批损失。"""
        n = x.shape[0]
        acts = self.forward(x)          # acts[0]=x, acts[-1]=out
        out = acts[-1]

        loc = out[:, :2] - y[:, :2]
        dep = out[:, 2] - y[:, 2]
        per_sample = LOSS_LOC_W * np.mean(loc * loc, axis=1) + LOSS_DEPTH_W * dep * dep
        loss = np.mean(per_sample)

        # d loss / d out
        dout = np.zeros_like(out)
        dout[:, :2] = (2.0 / n) * LOSS_LOC_W * loc
        dout[:, 2] = (2.0 / n) * LOSS_DEPTH_W * dep

        gW = [None] * len(self.W)
        gb = [None] * len(self.b)
        dh = dout
        for i in range(len(self.W) - 1, -1, -1):
            h_prev = acts[i]
            gW[i] = h_prev.T @ dh
            gb[i] = np.sum(dh, axis=0)
            if i > 0:
                dh = (dh @ self.W[i].T) * (acts[i] > 0).astype(np.float32)  # ReLU 导数

        self._adam_update(gW, gb, lr)
        return float(loss)

    def _adam_update(self, gW: list[np.ndarray], gb: list[np.ndarray], lr: float) -> None:
        self.t += 1
        beta1, beta2, eps = 0.9, 0.999, 1e-8
        bc1 = 1.0 - beta1 ** self.t
        bc2 = 1.0 - beta2 ** self.t
        for i in range(len(self.W)):
            self.mW[i] = beta1 * self.mW[i] + (1 - beta1) * gW[i]
            self.vW[i] = beta2 * self.vW[i] + (1 - beta2) * gW[i] * gW[i]
            m_hat = self.mW[i] / bc1
            v_hat = self.vW[i] / bc2
            self.W[i] -= lr * m_hat / (np.sqrt(v_hat) + eps)

            self.mb[i] = beta1 * self.mb[i] + (1 - beta1) * gb[i]
            self.vb[i] = beta2 * self.vb[i] + (1 - beta2) * gb[i] * gb[i]
            m_hatb = self.mb[i] / bc1
            v_hatb = self.vb[i] / bc2
            self.b[i] -= lr * m_hatb / (np.sqrt(v_hatb) + eps)

    def train(self, x_train: np.ndarray, y_train: np.ndarray, x_val: np.ndarray, y_val: np.ndarray,
              epochs: int = EPOCHS, batch_size: int = BATCH_SIZE, lr: float = LEARNING_RATE,
              lr_decay: float = 0.985, on_epoch=None) -> dict[str, list[float]]:
        """完整训练循环,返回 {loss, val_loss} 曲线。"""
        n = x_train.shape[0]
        history = {"loss": [], "val_loss": []}
        for epoch in range(epochs):
            perm = np.random.default_rng(epoch).permutation(n)
            epoch_loss = 0.0
            steps = 0
            for s in range(0, n, batch_size):
                idx = perm[s: s + batch_size]
                epoch_loss += self.train_step(x_train[idx], y_train[idx], lr)
                steps += 1
            history["loss"].append(epoch_loss / max(steps, 1))
            history["val_loss"].append(self.loss(x_val, y_val))
            lr *= lr_decay
            if on_epoch is not None:
                on_epoch(epoch, history["loss"][-1], history["val_loss"][-1])
        return history

    # ------------------------------------------------------------- 权重导出
    def export_weights(self) -> dict:
        """导出为可 JSON 序列化、Java 可直接读取的结构。"""
        return {
            "weights": [w.tolist() for w in self.W],
            "biases": [b.tolist() for b in self.b],
        }


def load_weights(model: "MLP", data: dict) -> None:
    """从 export_weights 的结构加载权重。"""
    model.W = [np.asarray(w, dtype=np.float32) for w in data["weights"]]
    model.b = [np.asarray(b, dtype=np.float32) for b in data["biases"]]
