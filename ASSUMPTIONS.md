# Assumptions & Methodology

> **IBM Supply Chain Intelligence Platform — Capstone Project**
> CHRIST University · IBM SkillsBuild Internship

---

## 1. Why Stock Is Simulated

The three source datasets (DataCo Supply Chain, Olist Brazilian E‑Commerce,
M5 Walmart Sales) **do not contain inventory state** (stock‑on‑hand, warehouse
levels, or replenishment orders). To build an end‑to‑end supply‑chain
dashboard with live stockout risk and replenishment logic, the platform
generates a **synthetic inventory layer** seeded from real order volumes.

| Dataset | What it provides | What it lacks |
|---------|-----------------|---------------|
| DataCo | Orders, shipments, carrier delays | Warehouse stock, supplier POs |
| Olist | Sellers, reviews, delivery dates | Inventory levels, reorder data |
| M5 | Daily store‑level unit sales | Stock positions, purchase orders |

---

## 2. Inventory Simulation — Continuous‑Review (s, Q) Policy

The simulation (`models/inventory_sim.py`) uses a **continuous‑review
(s, Q) policy** where each product × warehouse pair maintains:

| Parameter | Formula | Notes |
|-----------|---------|-------|
| **Reorder point** *s* | $s = \mu_L + 1.65\,\sigma\sqrt{L}$ | ≈ 95 % cycle‑service level |
| **Order quantity** *Q* | $Q = \lceil 2 \times L \times \mu_{\text{daily}} \rceil$ | 2× lead-time days of average demand |
| **Starting stock** | $s + Q$ | Buffer above the reorder point |

Where:
- $\mu$ = full-history mean daily demand in `models/inventory_sim.py` (while `models/stockout_risk.py` uses Ridge forecasts or a trailing-90-day fallback)
- $\sigma$ = std dev of daily demand
- $L$ = supplier lead time in days (from Olist seller delivery history)

A replenishment purchase order is placed whenever `inventory_position (stock_level + open_orders) ≤ s`.

---

## 3. Stockout Risk Formula

$$
P(\text{Stockout}) = 1 - \Phi\!\left(\frac{\text{Available Stock} - \mu_E}{\sigma_E}\right)
$$

Where:
- $\mu_E$ = expected demand over the **exposure window** $E$
- $\sigma_E = \sqrt{E \cdot \text{Var}_{\text{daily}} + \mu_{\text{daily}}^2 \cdot \text{Var}(\text{arrival time})}$
- $\Phi$ = standard‑normal CDF

If $\sigma_E = 0$, the probability is deterministic: 1.0 when stock < demand,
0.0 otherwise.

---

## 4. Exposure Window

The **exposure window** $E$ is the number of days current stock must last
until the next replenishment can arrive:

| Scenario | Exposure $E$ |
|----------|-------------|
| Open PO due in $k$ days ($k \geq 1$) | $\min(k, L)$ |
| Open PO overdue by ≤ 10 days | 3 days (expected remaining wait) |
| Open PO overdue by > 10 days | Ignored (treated as lost) |
| No PO on order | Full supplier lead time $L$ |

This matters because comparing total stock against total lead‑time demand
hides stockouts that occur **before** a purchase order lands.

---

## 5. Supplier Delay Model

Each supplier's on‑time performance is derived from Olist seller delivery
history:

- **Reliability score** = fraction of orders delivered on time (within 2 days
  of promise)
- A PO is **late** with probability $p = 1 - \text{reliability}$
- When late, the extra delay = $2 + \text{Poisson}(3)$ days

The arrival‑time variance used in the risk formula:

$$
\text{Var}(\text{arrival}) = p \cdot \sigma_{\text{late}}^2 + p(1-p) \cdot \mu_{\text{late}}^2 + 1
$$

---

## 6. Demand Source Priority

| Priority | Source | When used |
|----------|--------|-----------|
| 1 | **Ridge regression forecast** (`models/demand_forecast.py`) | Forecast rows exist for the product × warehouse |
| 2 | **Trailing 90‑day history** | No forecast available (`demand_source = 'HISTORY'`) |

The Ridge model is trained on temporal + product features from DataCo/M5 and
benchmarked against M5 public‑leaderboard WRMSSE scores.

---

## 7. Supplier–Product Assignment

Each `(product_id, warehouse_id)` pair is assigned **one Olist seller** as its
supplier using a **stable hash**:

```python
supplier_id = olist_sellers[hash(product_id + warehouse_id) % len(olist_sellers)]
```

This ensures consistent, reproducible mappings across pipeline runs.

---

## 8. Key Constants

| Constant | Value | Location |
|----------|-------|----------|
| `LATE_TOLERANCE_DAYS` | 2 | `models/stockout_risk.py` |
| `LATE_MEAN_DAYS` | 5.0 | `models/stockout_risk.py` |
| `LATE_VAR_DAYS` | 4.0 | `models/stockout_risk.py` |
| `OVERDUE_GRACE_DAYS` | 10 | `models/stockout_risk.py` |
| `OVERDUE_EXPECTED_WAIT` | 3 | `models/stockout_risk.py` |
| Service level (default) | 0.95 | `calculate_stockout_risk()` |
| History window | 90 days | `calculate_stockout_risk()` |
| Reorder quantity | 2× lead-time days of demand | `models/inventory_sim.py` |

---

## 9. Risk Categories

| Category | Stockout Probability |
|----------|---------------------|
| **CRITICAL** | ≥ 70 % |
| **HIGH** | ≥ 40 % |
| **MEDIUM** | ≥ 20 % |
| **LOW** | < 20 % |

---

## 10. Data Refresh

The pipeline runs in simulated‑time mode:
- `pipeline_state.sim_date` advances one day per tick
- Demand is consumed, POs are placed/received, and stockout risk is
  recalculated each tick
- The dashboard reads the latest snapshot from SQLite (`supply_chain.db`)

---

*Document generated for the IBM SkillsBuild Capstone Evaluation.*

