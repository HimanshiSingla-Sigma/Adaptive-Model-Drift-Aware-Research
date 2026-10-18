# AMDA — MATHEMATICAL FOUNDATIONS & DRIFT FORMULATIONS

**Document Version:** 1.0.0  
**Phase:** 3 (Mathematical Foundations)  
**Date:** October 18, 2026  

---

## 1. Overview and Core Philosophy

In AMDA, mathematical rigor is strictly preserved:
1. **Statistical methods** quantify whether and by how much data distributions have changed.
2. **Predictive performance metrics** quantify the impact on model accuracy when ground-truth labels are available.
3. **The deterministic policy engine** makes the authoritative adaptation decision based on verifiable numerical evidence.
4. **The LLM (Groq)** provides natural-language interpretation of the verified numbers and never serves as a mathematical or statistical authority.

---

## 2. Statistical Drift Detection Metrics

### 2.1 Kolmogorov–Smirnov Statistic & Test
For continuous feature $j$, given reference empirical cumulative distribution function $F_{\mathrm{ref}}(x)$ and current empirical cumulative distribution function $F_{\mathrm{cur}}(x)$:
$$D_{KS} = \sup_{x} \left| F_{\mathrm{ref}}(x) - F_{\mathrm{cur}}(x) \right|$$

- **Mathematical Properties:**
  - Scale-invariant: invariant under strictly monotonic transformations.
  - Bounded in $[0, 1]$.
  - Two-sample asymptotic p-value: $p = 2 \sum_{k=1}^{\infty} (-1)^{k-1} e^{-2 k^2 \lambda^2}$, where $\lambda = \sqrt{\frac{n_1 n_2}{n_1 + n_2}} D_{KS}$.
- **Interpretation in AMDA:** Measures maximal vertical separation between probability distributions. Sensitivity parameter $\alpha = 0.05$.

### 2.2 Normalized Wasserstein-1 Distance (Earth Mover's Distance)
$$W_1(P, Q) = \inf_{\gamma \in \Pi(P, Q)} \mathbb{E}_{(X, Y) \sim \gamma}[|X - Y|] = \int_{-\infty}^{\infty} |F_{\mathrm{ref}}(x) - F_{\mathrm{cur}}(x)| \, dx$$

- **Normalization Scheme (Shakhovska & Pukach 2025):**
  $$d_W = \frac{W_1(P, Q)}{\max(X_{\mathrm{pooled}}) - \min(X_{\mathrm{pooled}}) + \epsilon}$$
  where $X_{\mathrm{pooled}} = X_{\mathrm{ref}} \cup X_{\mathrm{cur}}$ and $\epsilon = 10^{-7}$.
- **Interpretation in AMDA:** Captures horizontal displacement across the feature axis, providing geometric complementary information to the vertical $D_{KS}$. Normalized to $[0, 1]$.

### 2.3 Jensen–Shannon Divergence
Let $M = \frac{1}{2}(P + Q)$:
$$JS(P, Q) = \frac{1}{2} KL(P \parallel M) + \frac{1}{2} KL(Q \parallel M)$$
where Kullback–Leibler divergence is defined as:
$$KL(P \parallel M) = \sum_{i=1}^k p_i \ln\left(\frac{p_i}{m_i}\right)$$

- **Mathematical Properties:**
  - Symmetric: $JS(P, Q) = JS(Q, P)$.
  - Bounded: $0 \le JS(P, Q) \le 1$ when using base 2 logarithm.
  - Distance metric: $d_{JS} = \sqrt{JS(P, Q)}$.
- **Implementation Safeguards:** Additive Laplace smoothing $\epsilon = 10^{-7}$ is applied across $k=10$ empirical bins to eliminate zero-probability log singularities:
  $$p_i = \frac{c_i + \epsilon}{\sum_{j=1}^k (c_j + \epsilon)}$$

### 2.4 Population Stability Index (PSI)
$$PSI = \sum_{i=1}^k (q_i - p_i) \ln\left(\frac{q_i}{p_i}\right)$$

- **Quantile Binning:** Bins $1, \dots, k$ ($k=10$) are established on the reference distribution such that $p_i \approx \frac{1}{k} = 0.10$.
- **Zero Smoothing:** $q_i = \frac{n_{i, \mathrm{cur}} + \epsilon}{\sum (n_{j, \mathrm{cur}} + \epsilon)}$, with $\epsilon = 10^{-4}$.
- **Gating Convention:**
  - $PSI < 0.10$: Stable; no noticeable shift.
  - $0.10 \le PSI < 0.25$: Moderate shift; heightened vigilance.
  - $PSI \ge 0.25$: Significant population shift.

---

## 3. Drift Severity Aggregation

Following Shakhovska & Pukach (2025), per-feature drift metrics are aggregated into a composite severity score:
$$S_j = \alpha \cdot d_{KS, j} + \beta \cdot d_{W, j} + \gamma \cdot d_{JS, j}$$
with validated literature weights:
$$\alpha = 0.40, \quad \beta = 0.30, \quad \gamma = 0.30$$

The window-level aggregate drift severity across $m$ features is:
$$S = \frac{\sum_{j=1}^m w_j S_j}{\sum_{j=1}^m w_j}$$
where $w_j \ge 0$ can be uniform ($w_j = 1$) or weighted by model feature importance $I_j$.

### Severity Thresholds:
- $S < \theta_1$ ($0.05$): **Low Severity** $\rightarrow$ Action space: `SKIP` / `REUSE`.
- $\theta_1 \le S < \theta_2$ ($0.05 \le S < 0.10$): **Moderate Severity** $\rightarrow$ Action space: `UPDATE`.
- $S \ge \theta_2$ ($S \ge 0.10$): **High Severity** $\rightarrow$ Action space: `RETRAIN`.

---

## 4. Performance Degradation Tracking

When true labels $y$ are available in the monitoring window:
- For higher-is-better metrics (Accuracy, F1, ROC-AUC):
  $$\Delta_t = \frac{M_{\mathrm{base}} - M_t}{|M_{\mathrm{base}}| + \epsilon}$$
- For lower-is-better losses (Log Loss, MAE, RMSE):
  $$\Delta_t = \frac{L_t - L_{\mathrm{base}}}{|L_{\mathrm{base}}| + \epsilon}$$

### Essential Rule on Missing Labels
If ground truth labels are missing in a production window:
$$\Delta_t = \text{UNAVAILABLE}$$
**Predictive performance degradation must NEVER be inferred or imputed from feature drift.** Feature drift measures $P(X)$, whereas performance degradation reflects $P(y \mid X)$.

---

## 5. AMDA Utility Function

$$U(a \mid E_t) = \Delta \hat{P}(a \mid E_t) - \lambda \cdot \hat{C}(a), \quad a \in \mathcal{A}_t^{\mathrm{feas}}$$

Under drift-severity weighting:
$$U(\mathrm{RETRAIN}) = w_d S_t - \lambda \cdot c_{\mathrm{retrain}}$$
$$U(\mathrm{UPDATE}) = w_d S_t^{\mathrm{mod}} - \lambda \cdot c_{\mathrm{update}}$$
$$U(\mathrm{REUSE}) = w_s \cdot \mathrm{Sim}(D_t, D_{\mathrm{hist}}) - \lambda \cdot c_{\mathrm{reuse}}$$
$$U(\mathrm{SKIP}) = 0 - \lambda \cdot (c_{\mathrm{stale}} \cdot Z_t)$$
where $\lambda = 0.50$, $c_{\mathrm{retrain}} = 1.00$, $c_{\mathrm{update}} = 0.30$, $c_{\mathrm{reuse}} = 0.10$, $c_{\mathrm{skip}} = 0.00$, $c_{\mathrm{stale}} = 0.20$.
