# tests/test_discount.py

import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from datetime import datetime, timedelta
from database.crud.discount_code import calculate_discount, validate_discount_code
from database.models.discount_code import DiscountType


# ─────────────────────────────────────────────
# Helper: Fake discount object
# ─────────────────────────────────────────────
def make_discount(
    code="TEST20",
    discount_type=DiscountType.PERCENT,
    discount_value=20,
    is_active=True,
    max_uses=None,
    used_count=0,
    expires_at=None,
    specific_user_id=None,
):
    d = MagicMock()
    d.code = code
    d.discount_type = discount_type
    d.discount_value = discount_value
    d.is_active = is_active
    d.max_uses = max_uses
    d.used_count = used_count
    d.expires_at = expires_at
    d.specific_user_id = specific_user_id
    return d


# ─────────────────────────────────────────────
# Test: calculate_discount (pure math, no DB)
# ─────────────────────────────────────────────
class TestCalculateDiscount:

    @pytest.mark.asyncio(loop_scope="session")
    async def test_percent_20(self):
        """20% off 100,000 → 80,000."""
        discount = make_discount(discount_type=DiscountType.PERCENT, discount_value=20)
        result = await calculate_discount(100000, discount)
        assert result == 80000

    @pytest.mark.asyncio(loop_scope="session")
    async def test_percent_50(self):
        """50% off 100,000 → 50,000."""
        discount = make_discount(discount_type=DiscountType.PERCENT, discount_value=50)
        result = await calculate_discount(100000, discount)
        assert result == 50000

    @pytest.mark.asyncio(loop_scope="session")
    async def test_percent_100(self):
        """100% off → 0."""
        discount = make_discount(discount_type=DiscountType.PERCENT, discount_value=100)
        result = await calculate_discount(100000, discount)
        assert result == 0

    @pytest.mark.asyncio(loop_scope="session")
    async def test_fixed_30000(self):
        """30,000 off 100,000 → 70,000."""
        discount = make_discount(discount_type=DiscountType.FIXED, discount_value=30000)
        result = await calculate_discount(100000, discount)
        assert result == 70000

    @pytest.mark.asyncio(loop_scope="session")
    async def test_fixed_more_than_price(self):
        """Fixed discount more than price → 0 (not negative)."""
        discount = make_discount(discount_type=DiscountType.FIXED, discount_value=150000)
        result = await calculate_discount(100000, discount)
        assert result == 0

    @pytest.mark.asyncio(loop_scope="session")
    async def test_fixed_exact_price(self):
        """Fixed discount equals price → 0."""
        discount = make_discount(discount_type=DiscountType.FIXED, discount_value=100000)
        result = await calculate_discount(100000, discount)
        assert result == 0


# ─────────────────────────────────────────────
# Test: validate_discount_code (mocked DB)
# ─────────────────────────────────────────────
class TestValidateDiscount:

    @pytest.mark.asyncio(loop_scope="session")
    async def test_valid_code(self):
        """Valid active code → True."""
        discount = make_discount(is_active=True)
        with patch("database.crud.discount_code.get_discount_by_code",
                    new_callable=AsyncMock, return_value=discount):
            is_valid, obj, msg = await validate_discount_code("TEST20", user_id=123)
            assert is_valid == True
            assert obj is not None
            assert msg == ""

    @pytest.mark.asyncio(loop_scope="session")
    async def test_code_not_found(self):
        """Code doesn't exist → False."""
        with patch("database.crud.discount_code.get_discount_by_code",
                    new_callable=AsyncMock, return_value=None):
            is_valid, obj, msg = await validate_discount_code("FAKE", user_id=123)
            assert is_valid == False
            assert obj is None

    @pytest.mark.asyncio(loop_scope="session")
    async def test_inactive_code(self):
        """Inactive code → False."""
        discount = make_discount(is_active=False)
        with patch("database.crud.discount_code.get_discount_by_code",
                    new_callable=AsyncMock, return_value=discount):
            is_valid, obj, msg = await validate_discount_code("TEST20", user_id=123)
            assert is_valid == False

    @pytest.mark.asyncio(loop_scope="session")
    async def test_expired_code(self):
        """Expired code → False."""
        discount = make_discount(
            is_active=True,
            expires_at=datetime.utcnow() - timedelta(days=1)  # yesterday
        )
        with patch("database.crud.discount_code.get_discount_by_code",
                    new_callable=AsyncMock, return_value=discount):
            is_valid, obj, msg = await validate_discount_code("TEST20", user_id=123)
            assert is_valid == False

    @pytest.mark.asyncio(loop_scope="session")
    async def test_max_uses_reached(self):
        """Code used max times → False."""
        discount = make_discount(is_active=True, max_uses=5, used_count=5)
        with patch("database.crud.discount_code.get_discount_by_code",
                    new_callable=AsyncMock, return_value=discount):
            is_valid, obj, msg = await validate_discount_code("TEST20", user_id=123)
            assert is_valid == False

    @pytest.mark.asyncio(loop_scope="session")
    async def test_max_uses_not_reached(self):
        """Code still has uses left → True."""
        discount = make_discount(is_active=True, max_uses=5, used_count=3)
        with patch("database.crud.discount_code.get_discount_by_code",
                    new_callable=AsyncMock, return_value=discount):
            is_valid, obj, msg = await validate_discount_code("TEST20", user_id=123)
            assert is_valid == True

    @pytest.mark.asyncio(loop_scope="session")
    async def test_specific_user_wrong(self):
        """Code for different user → False."""
        discount = make_discount(is_active=True, specific_user_id=999)
        with patch("database.crud.discount_code.get_discount_by_code",
                    new_callable=AsyncMock, return_value=discount):
            is_valid, obj, msg = await validate_discount_code("TEST20", user_id=123)
            assert is_valid == False

    @pytest.mark.asyncio(loop_scope="session")
    async def test_specific_user_correct(self):
        """Code for this user → True."""
        discount = make_discount(is_active=True, specific_user_id=123)
        with patch("database.crud.discount_code.get_discount_by_code",
                    new_callable=AsyncMock, return_value=discount):
            is_valid, obj, msg = await validate_discount_code("TEST20", user_id=123)
            assert is_valid == True

    @pytest.mark.asyncio(loop_scope="session")
    async def test_unlimited_uses(self):
        """max_uses=None means unlimited → True."""
        discount = make_discount(is_active=True, max_uses=None, used_count=100)
        with patch("database.crud.discount_code.get_discount_by_code",
                    new_callable=AsyncMock, return_value=discount):
            is_valid, obj, msg = await validate_discount_code("TEST20", user_id=123)
            assert is_valid == True

    @pytest.mark.asyncio(loop_scope="session")
    async def test_no_expiry(self):
        """expires_at=None means no expiry → True."""
        discount = make_discount(is_active=True, expires_at=None)
        with patch("database.crud.discount_code.get_discount_by_code",
                    new_callable=AsyncMock, return_value=discount):
            is_valid, obj, msg = await validate_discount_code("TEST20", user_id=123)
            assert is_valid == True