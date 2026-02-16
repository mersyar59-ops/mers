# tests/test_financial.py

import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from shared.financial_utils import _interpolate_volume, calculate_payment_details


# ─────────────────────────────────────────────
# Helper: Fake preset plan
# ─────────────────────────────────────────────
def make_plan(volume_gb, duration_days, price):
    """Build a fake preset plan object."""
    plan = MagicMock()
    plan.volume_gb = volume_gb
    plan.duration_days = duration_days
    plan.price = price
    return plan


# ─────────────────────────────────────────────
# Test: _interpolate_volume (pure math, no DB)
# ─────────────────────────────────────────────
class TestInterpolateVolume:

    def test_exact_match(self):
        """Volume exactly matches a plan → return that price."""
        plans = [make_plan(10, 30, 50000), make_plan(20, 30, 90000)]
        result = _interpolate_volume(10, plans)
        assert result == 50000

    def test_between_two_plans(self):
        """Volume between two plans → interpolate."""
        plans = [make_plan(10, 30, 50000), make_plan(20, 30, 100000)]
        result = _interpolate_volume(15, plans)
        assert result == 75000

    def test_below_all_plans(self):
        """Volume below all plans → extrapolate from first two."""
        plans = [make_plan(10, 30, 50000), make_plan(20, 30, 100000)]
        result = _interpolate_volume(5, plans)
        assert result == 25000

    def test_above_all_plans(self):
        """Volume above all plans → extrapolate from last two."""
        plans = [make_plan(10, 30, 50000), make_plan(20, 30, 100000)]
        result = _interpolate_volume(30, plans)
        assert result == 150000

    def test_single_plan_exact(self):
        """Only one plan, exact match → return that price."""
        plans = [make_plan(10, 30, 50000)]
        result = _interpolate_volume(10, plans)
        assert result == 50000

    def test_single_plan_different_volume(self):
        """Only one plan, different volume → return that price."""
        plans = [make_plan(10, 30, 50000)]
        result = _interpolate_volume(20, plans)
        assert result == 50000

    def test_empty_plans(self):
        """No plans → return None."""
        result = _interpolate_volume(10, [])
        assert result is None

    def test_three_plans_middle(self):
        """Three plans, volume in middle range."""
        plans = [
            make_plan(10, 30, 50000),
            make_plan(20, 30, 80000),
            make_plan(50, 30, 200000),
        ]
        result = _interpolate_volume(35, plans)
        # Between 20→80000 and 50→200000
        # ratio = (35-20)/(50-20) = 0.5
        # price = 80000 + 0.5 * (200000-80000) = 140000
        assert result == 140000


# ─────────────────────────────────────────────
# Test: calculate_payment_details (wallet logic)
# ─────────────────────────────────────────────
class TestPaymentDetails:

    @pytest.mark.asyncio(loop_scope="session")
    async def test_wallet_sufficient(self):
        """Wallet has enough → payable = 0."""
        with patch("shared.financial_utils.crud_user.get_user_wallet_balance",
                    new_callable=AsyncMock, return_value=100000):
            result = await calculate_payment_details(123, 50000)

        assert result["total_price"] == 50000
        assert result["paid_from_wallet"] == 50000
        assert result["payable_amount"] == 0
        assert result["has_sufficient_funds"] == True

    @pytest.mark.asyncio(loop_scope="session")
    async def test_wallet_insufficient(self):
        """Wallet not enough → payable = difference."""
        with patch("shared.financial_utils.crud_user.get_user_wallet_balance",
                    new_callable=AsyncMock, return_value=30000):
            result = await calculate_payment_details(123, 50000)

        assert result["total_price"] == 50000
        assert result["paid_from_wallet"] == 30000
        assert result["payable_amount"] == 20000
        assert result["has_sufficient_funds"] == False

    @pytest.mark.asyncio(loop_scope="session")
    async def test_wallet_empty(self):
        """Wallet is zero → payable = total."""
        with patch("shared.financial_utils.crud_user.get_user_wallet_balance",
                    new_callable=AsyncMock, return_value=0):
            result = await calculate_payment_details(123, 80000)

        assert result["total_price"] == 80000
        assert result["paid_from_wallet"] == 0
        assert result["payable_amount"] == 80000
        assert result["has_sufficient_funds"] == False

    @pytest.mark.asyncio(loop_scope="session")
    async def test_wallet_exact_amount(self):
        """Wallet exactly equals price."""
        with patch("shared.financial_utils.crud_user.get_user_wallet_balance",
                    new_callable=AsyncMock, return_value=50000):
            result = await calculate_payment_details(123, 50000)

        assert result["paid_from_wallet"] == 50000
        assert result["payable_amount"] == 0
        assert result["has_sufficient_funds"] == True

    @pytest.mark.asyncio(loop_scope="session")
    async def test_wallet_none(self):
        """Wallet returns None → treat as zero."""
        with patch("shared.financial_utils.crud_user.get_user_wallet_balance",
                    new_callable=AsyncMock, return_value=None):
            result = await calculate_payment_details(123, 50000)

        assert result["wallet_balance"] == 0
        assert result["payable_amount"] == 50000
        assert result["has_sufficient_funds"] == False