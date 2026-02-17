# --- START OF FILE shared/financial_utils.py (REVISED) ---

# FILE: shared/financial_utils.py

import logging
from typing import Dict, Union, List, Optional
from database.crud import user as crud_user
from database.crud import preset_plan as crud_preset
from database.crud import volumetric_tier as crud_volumetric
from database.crud import duration_tier as crud_duration
from database.crud import financial_setting as crud_financial

LOGGER = logging.getLogger(__name__)


async def calculate_custom_price(volume: int, duration: int, panel_id: int = None) -> int:
    """
    Calculates the price for a custom plan using interpolation
    based on preset plans. Falls back to tier-based pricing
    if no suitable preset plans are found.

    Steps:
    1. Find preset plans that match the requested duration range
    2. Interpolate duration price between nearest duration brackets
    3. For each duration bracket, interpolate volume price
    4. Final price = interpolation of both dimensions

    Args:
        volume: Requested volume in GB
        duration: Requested duration in days

    Returns:
        Calculated price as integer (toman)
    """
    all_plans = await crud_preset.get_all_preset_plans()

    # Filter plans by panel_id if specified
    if panel_id:
        plans = [
            p for p in all_plans
            if any(cat.panel_id == panel_id for cat in p.categories)
        ]
        if not plans:
            LOGGER.warning(f"No preset plans found for panel {panel_id}, using all plans")
            plans = all_plans
    else:
        plans = all_plans

    if not plans:
        LOGGER.warning("No active preset plans found, falling back to tier pricing")
        return await _fallback_tier_price(volume, duration)

    # Get unique sorted durations from preset plans
    available_durations = sorted(set(p.duration_days for p in plans))

    if not available_durations:
        return await _fallback_tier_price(volume, duration)

    # Find lower and upper duration brackets
    lower_dur = None
    upper_dur = None

    for d in available_durations:
        if d <= duration:
            lower_dur = d
        if d >= duration and upper_dur is None:
            upper_dur = d

    # Edge cases: duration outside preset range
    if lower_dur is None:
        lower_dur = available_durations[0]
    if upper_dur is None:
        upper_dur = available_durations[-1]

    # Get price at lower duration bracket
    price_at_lower_dur = _interpolate_volume(
        volume, [p for p in plans if p.duration_days == lower_dur]
    )

    # If same bracket, no duration interpolation needed
    if lower_dur == upper_dur:
        if price_at_lower_dur is not None:
            return int(price_at_lower_dur)
        return await _fallback_tier_price(volume, duration)

    # Get price at upper duration bracket
    price_at_upper_dur = _interpolate_volume(
        volume, [p for p in plans if p.duration_days == upper_dur]
    )

    # If either interpolation failed, fallback
    if price_at_lower_dur is None or price_at_upper_dur is None:
        return await _fallback_tier_price(volume, duration)

    # Interpolate between two duration brackets
    dur_ratio = (duration - lower_dur) / (upper_dur - lower_dur)
    final_price = price_at_lower_dur + dur_ratio * (price_at_upper_dur - price_at_lower_dur)

    return int(round(final_price))


def _interpolate_volume(volume: int, plans: list) -> Optional[float]:
    """
    Interpolates price based on volume within a set of plans
    that share the same duration.

    Args:
        volume: Requested volume in GB
        plans: List of preset plans with same duration_days

    Returns:
        Interpolated price or None if not possible
    """
    if not plans:
        return None

    # Sort by volume
    sorted_plans = sorted(plans, key=lambda p: p.volume_gb)

    # Deduplicate: keep only one plan per volume_gb
    seen = {}
    for p in sorted_plans:
        seen[p.volume_gb] = p
    sorted_plans = sorted(seen.values(), key=lambda p: p.volume_gb)

    # Exact match
    for p in sorted_plans:
        if p.volume_gb == volume:
            return float(p.price)

    # Find lower and upper bounds
    lower_plan = None
    upper_plan = None

    for p in sorted_plans:
        if p.volume_gb <= volume:
            lower_plan = p
        if p.volume_gb >= volume and upper_plan is None:
            upper_plan = p

    # Volume below all plans - extrapolate from first two
    if lower_plan is None:
        if len(sorted_plans) >= 2:
            p1, p2 = sorted_plans[0], sorted_plans[1]
            price_per_gb = (p2.price - p1.price) / (p2.volume_gb - p1.volume_gb)
            return float(p1.price + (volume - p1.volume_gb) * price_per_gb)
        elif len(sorted_plans) == 1:
            return float(sorted_plans[0].price)
        return None

    # Volume above all plans - extrapolate from last two
    if upper_plan is None:
        if len(sorted_plans) >= 2:
            p1, p2 = sorted_plans[-2], sorted_plans[-1]
            price_per_gb = (p2.price - p1.price) / (p2.volume_gb - p1.volume_gb)
            return float(p2.price + (volume - p2.volume_gb) * price_per_gb)
        elif len(sorted_plans) == 1:
            return float(sorted_plans[0].price)
        return None

    # Same plan (shouldn't happen, caught by exact match above)
    if lower_plan.volume_gb == upper_plan.volume_gb:
        return float(lower_plan.price)

    # Linear interpolation
    vol_ratio = (volume - lower_plan.volume_gb) / (upper_plan.volume_gb - lower_plan.volume_gb)
    return float(lower_plan.price + vol_ratio * (upper_plan.price - lower_plan.price))


async def _fallback_tier_price(volume: int, duration: int) -> int:
    """
    Fallback to the original tier-based pricing system.
    Used when no preset plans are available for interpolation.
    """
    financial_settings = await crud_financial.load_financial_settings()
    tiers = await crud_volumetric.get_all_pricing_tiers()
    duration_tiers = await crud_duration.get_all_duration_tiers()

    base_price = financial_settings.base_daily_price if financial_settings else 1000

    # Volume price
    price_per_gb = base_price
    for tier in sorted(tiers, key=lambda t: t.volume_limit_gb):
        if volume <= tier.volume_limit_gb:
            price_per_gb = tier.price_per_gb
            break

    # Duration price
    price_per_day = base_price
    for tier in sorted(duration_tiers, key=lambda t: t.day_limit):
        if duration <= tier.day_limit:
            price_per_day = tier.price_per_day
            break

    return int(price_per_gb * volume) + int(price_per_day * duration)


async def calculate_payment_details(user_id: int, total_price: Union[int, float]) -> Dict[str, Union[int, float, bool]]:
    """
    Calculates the final payment details by considering the user's wallet balance.
    This is the central payment calculation engine for the bot.

    Args:
        user_id: The Telegram user ID.
        total_price: The total price of the service or item.

    Returns:
        A dictionary containing:
        - 'total_price': The original total price.
        - 'wallet_balance': The current balance of the user's wallet.
        - 'paid_from_wallet': The amount that will be deducted from the wallet.
        - 'payable_amount': The remaining amount that needs to be paid via invoice.
        - 'has_sufficient_funds': True if the wallet balance covers the total price.
    """
    wallet_balance = await crud_user.get_user_wallet_balance(user_id)
    if wallet_balance is None:
        wallet_balance = 0

    # Convert total_price to float for consistent calculations
    total_price = float(total_price)

    if wallet_balance >= total_price:
        paid_from_wallet = total_price
        payable_amount = 0
        has_sufficient_funds = True
    else:
        paid_from_wallet = float(wallet_balance)
        payable_amount = total_price - float(wallet_balance)
        has_sufficient_funds = False

    return {
        "total_price": total_price,
        "wallet_balance": float(wallet_balance),
        "paid_from_wallet": paid_from_wallet,
        "payable_amount": payable_amount,
        "has_sufficient_funds": has_sufficient_funds
    }

# --- END OF FILE shared/financial_utils.py (REVISED) ---