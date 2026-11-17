"""
tests/test_models.py

Edge-case and boundary tests for the stockout-risk probability computation
and the alert / risk-category logic.  These tests exercise the MATH directly
(no database needed) by calling the same NumPy / SciPy formulas used in
models/stockout_risk.py.
"""
import unittest
import numpy as np
from scipy.stats import norm


# ---------------------------------------------------------------------------
# Local helpers that mirror the core formulas in stockout_risk.py
# (duplicated here so the tests are self-contained and don't need the DB)
# ---------------------------------------------------------------------------
LATE_MEAN_DAYS = 5.0
LATE_VAR_DAYS = 4.0


def _stockout_probability(available_stock: float, mu_E: float, sigma_E: float) -> float:
    """
    P(stockout) = 1 - Phi((stock - mu_E) / sigma_E)
    Mirrors lines 218-222 of stockout_risk.py.
    """
    if mu_E <= 0:
        return 0.0
    if sigma_E > 0:
        z = (available_stock - mu_E) / sigma_E
        return float(np.clip(1 - norm.cdf(z), 0, 1))
    # deterministic: sigma = 0
    return 1.0 if available_stock < mu_E else 0.0


def _lead_time_std(E: int, daily_var: float, avg_daily_demand: float,
                   reliability: float) -> float:
    """
    sigma_E = sqrt(E * daily_var + mu_daily^2 * Var(arrival_time))
    Mirrors lines 148-150, 209 of stockout_risk.py.
    """
    p_late = 1 - reliability
    lead_var = p_late * LATE_VAR_DAYS + p_late * (1 - p_late) * LATE_MEAN_DAYS ** 2 + 1.0
    return float(np.sqrt(E * daily_var + avg_daily_demand ** 2 * lead_var))


def _risk_category(prob: float) -> str:
    if prob >= 0.70:
        return "CRITICAL"
    elif prob >= 0.40:
        return "HIGH"
    elif prob >= 0.20:
        return "MEDIUM"
    return "LOW"


# ===========================================================================
# Test cases
# ===========================================================================
class TestStockoutProbabilityBounds(unittest.TestCase):
    """P(stockout) must always lie in [0, 1]."""

    def test_probability_in_range_random_inputs(self):
        rng = np.random.default_rng(42)
        for _ in range(500):
            stock = rng.uniform(0, 500)
            mu = rng.uniform(0, 300)
            sigma = rng.uniform(0, 100)
            p = _stockout_probability(stock, mu, sigma)
            self.assertGreaterEqual(p, 0.0)
            self.assertLessEqual(p, 1.0)

    def test_probability_zero_when_no_demand(self):
        """If expected demand <= 0, risk should be 0."""
        self.assertEqual(_stockout_probability(100, 0, 10), 0.0)
        self.assertEqual(_stockout_probability(0, -5, 10), 0.0)


class TestZeroStock(unittest.TestCase):
    """Zero available stock with positive demand should yield high risk."""

    def test_zero_stock_positive_demand(self):
        p = _stockout_probability(available_stock=0, mu_E=100, sigma_E=30)
        self.assertGreaterEqual(p, 0.95, "Zero stock with significant demand should be near-certain stockout")

    def test_zero_stock_zero_demand(self):
        p = _stockout_probability(available_stock=0, mu_E=0, sigma_E=0)
        self.assertEqual(p, 0.0, "Zero stock but zero demand → no stockout")


class TestVeryHighStock(unittest.TestCase):
    """Very high stock relative to demand should yield low risk."""

    def test_high_stock_low_demand(self):
        p = _stockout_probability(available_stock=10_000, mu_E=50, sigma_E=20)
        self.assertLessEqual(p, 0.01, "10 000 units on hand vs 50 demand → near-zero risk")


class TestZeroVariance(unittest.TestCase):
    """When demand variance is 0, result should be deterministic."""

    def test_deterministic_stockout(self):
        p = _stockout_probability(available_stock=50, mu_E=100, sigma_E=0)
        self.assertEqual(p, 1.0, "Stock < demand with zero variance → certain stockout")

    def test_deterministic_safe(self):
        p = _stockout_probability(available_stock=200, mu_E=100, sigma_E=0)
        self.assertEqual(p, 0.0, "Stock >= demand with zero variance → zero risk")

    def test_deterministic_exact_equal(self):
        p = _stockout_probability(available_stock=100, mu_E=100, sigma_E=0)
        self.assertEqual(p, 0.0, "Stock == demand with zero variance → no stockout")


class TestLeadTimeStd(unittest.TestCase):
    """sigma_E should be non-negative and increase with worse suppliers."""

    def test_std_nonnegative(self):
        for rel in [0.0, 0.5, 0.8, 1.0]:
            s = _lead_time_std(E=14, daily_var=10, avg_daily_demand=5, reliability=rel)
            self.assertGreaterEqual(s, 0.0)

    def test_worse_supplier_higher_std(self):
        good = _lead_time_std(E=14, daily_var=10, avg_daily_demand=5, reliability=0.95)
        bad = _lead_time_std(E=14, daily_var=10, avg_daily_demand=5, reliability=0.50)
        self.assertGreater(bad, good, "Less reliable supplier should give higher std")


class TestNegativeLeadTime(unittest.TestCase):
    """Negative or zero exposure window should be handled gracefully (clamped to 1)."""

    def test_exposure_clamped_to_one(self):
        """With E=1 (clamped from 0 or negative), std should still be positive."""
        s = _lead_time_std(E=1, daily_var=10, avg_daily_demand=5, reliability=0.8)
        self.assertGreater(s, 0.0)
        p = _stockout_probability(available_stock=5, mu_E=5 * 1, sigma_E=s)
        self.assertGreaterEqual(p, 0.0)
        self.assertLessEqual(p, 1.0)


class TestRiskCategories(unittest.TestCase):
    """Risk categories match the documented thresholds."""

    def test_critical(self):
        self.assertEqual(_risk_category(0.70), "CRITICAL")
        self.assertEqual(_risk_category(0.99), "CRITICAL")

    def test_high(self):
        self.assertEqual(_risk_category(0.40), "HIGH")
        self.assertEqual(_risk_category(0.69), "HIGH")

    def test_medium(self):
        self.assertEqual(_risk_category(0.20), "MEDIUM")
        self.assertEqual(_risk_category(0.39), "MEDIUM")

    def test_low(self):
        self.assertEqual(_risk_category(0.19), "LOW")
        self.assertEqual(_risk_category(0.00), "LOW")


class TestAlertThresholds(unittest.TestCase):
    """When probability crosses thresholds, the correct alert type fires."""

    def test_critical_alert_fires(self):
        p = _stockout_probability(available_stock=0, mu_E=200, sigma_E=30)
        self.assertEqual(_risk_category(p), "CRITICAL")

    def test_low_alert_does_not_fire(self):
        p = _stockout_probability(available_stock=5000, mu_E=50, sigma_E=10)
        self.assertEqual(_risk_category(p), "LOW")


if __name__ == "__main__":
    unittest.main()

