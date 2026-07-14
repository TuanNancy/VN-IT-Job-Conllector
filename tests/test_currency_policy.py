from __future__ import annotations

import sys
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from job_collector.dataset.currency import load_currency_conversion_policy


class CurrencyConversionPolicyTests(unittest.TestCase):
    def test_default_policy_uses_the_project_selected_fixed_usd_rate(self) -> None:
        policy = load_currency_conversion_policy()

        self.assertEqual(policy.version, "v1")
        self.assertEqual(policy.usd_to_vnd_rate, 26000)
        self.assertEqual(policy.source, "project_owner_fixed_rate")


if __name__ == "__main__":
    unittest.main()
