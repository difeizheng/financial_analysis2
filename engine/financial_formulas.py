"""
常用财务公式库：IRR、NPV、XIRR、折旧、还本付息
"""
from __future__ import annotations
import math
from datetime import date


# ─── IRR / NPV ────────────────────────────────────────────────────────────────

def npv(rate: float, cashflows: list[float]) -> float:
    """
    净现值计算。
    cashflows[0] 为第0期（通常为负的初始投资），cashflows[1..n] 为第1~n期现金流。
    NPV = sum( CF_t / (1+r)^t )
    """
    return sum(cf / (1 + rate) ** t for t, cf in enumerate(cashflows))


def irr(cashflows: list[float], guess: float = 0.1, tol: float = 1e-8, max_iter: int = 1000) -> float | None:
    """
    内部收益率（牛顿迭代法）。
    若无解则返回 None。
    """
    if not any(cf < 0 for cf in cashflows) or not any(cf > 0 for cf in cashflows):
        return None

    rate = guess
    for _ in range(max_iter):
        f = npv(rate, cashflows)
        # 一阶导数
        df = sum(-t * cf / (1 + rate) ** (t + 1) for t, cf in enumerate(cashflows))
        if abs(df) < 1e-12:
            return None
        rate_new = rate - f / df
        if abs(rate_new - rate) < tol:
            return rate_new
        rate = rate_new

    return None


def xnpv(rate: float, cashflows: list[float], dates: list[date]) -> float:
    """
    不定期现金流净现值（Excel XNPV）。
    dates[0] 为基准日期。
    """
    d0 = dates[0]
    return sum(
        cf / (1 + rate) ** ((d - d0).days / 365.0)
        for cf, d in zip(cashflows, dates)
    )


def xirr(cashflows: list[float], dates: list[date],
          guess: float = 0.1, tol: float = 1e-8, max_iter: int = 1000) -> float | None:
    """不定期现金流内部收益率（Excel XIRR）"""
    rate = guess
    d0 = dates[0]
    for _ in range(max_iter):
        f = xnpv(rate, cashflows, dates)
        df = sum(
            -((d - d0).days / 365.0) * cf / (1 + rate) ** ((d - d0).days / 365.0 + 1)
            for cf, d in zip(cashflows, dates)
        )
        if abs(df) < 1e-12:
            return None
        rate_new = rate - f / df
        if abs(rate_new - rate) < tol:
            return rate_new
        rate = rate_new
    return None


def payback_period(cashflows: list[float]) -> float | None:
    """
    静态投资回收期（年）。
    cashflows[0] 通常为负的初始投资。
    """
    cumulative = 0.0
    for t, cf in enumerate(cashflows):
        prev = cumulative
        cumulative += cf
        if cumulative >= 0 and prev < 0:
            # 线性插值
            return t - 1 + abs(prev) / cf
    return None  # 未回收


def dynamic_payback_period(cashflows: list[float], rate: float) -> float | None:
    """折现投资回收期"""
    discounted = [cf / (1 + rate) ** t for t, cf in enumerate(cashflows)]
    return payback_period(discounted)


# ─── 折旧 ──────────────────────────────────────────────────────────────────────

def straight_line_depreciation(
    original_value: float,
    salvage_rate: float,
    useful_life: int,
) -> list[float]:
    """
    直线法折旧（平均年限法）。
    返回长度为 useful_life 的每年折旧额列表。
    salvage_rate: 残值率（0~1）
    """
    salvage = original_value * salvage_rate
    annual = (original_value - salvage) / useful_life
    return [annual] * useful_life


def double_declining_balance(
    original_value: float,
    salvage_rate: float,
    useful_life: int,
) -> list[float]:
    """双倍余额递减法折旧"""
    rate = 2.0 / useful_life
    salvage = original_value * salvage_rate
    book_value = original_value
    result = []
    for yr in range(useful_life):
        remaining = useful_life - yr
        if remaining <= 2:
            # 最后两年改用直线法
            dep = (book_value - salvage) / remaining
        else:
            dep = book_value * rate
        dep = max(dep, 0)
        result.append(dep)
        book_value -= dep
    return result


# ─── 还本付息 ──────────────────────────────────────────────────────────────────

def equal_principal_repayment(
    principal: float,
    annual_rate: float,
    periods: int,
    periods_per_year: int = 4,  # 季度还款
) -> list[dict]:
    """
    等额本金还款计划。
    返回每期 {period, principal_repaid, interest, total_payment, balance} 列表。
    """
    total_periods = periods * periods_per_year
    rate_per_period = annual_rate / periods_per_year
    principal_per_period = principal / total_periods
    balance = principal
    schedule = []
    for i in range(1, total_periods + 1):
        interest = balance * rate_per_period
        total = principal_per_period + interest
        balance -= principal_per_period
        schedule.append({
            "period": i,
            "principal_repaid": principal_per_period,
            "interest": interest,
            "total_payment": total,
            "balance": max(balance, 0),
        })
    return schedule


def equal_installment_repayment(
    principal: float,
    annual_rate: float,
    periods: int,
    periods_per_year: int = 4,
) -> list[dict]:
    """
    等额本息还款计划（PMT 公式）。
    """
    total_periods = periods * periods_per_year
    r = annual_rate / periods_per_year
    if r == 0:
        pmt = principal / total_periods
    else:
        pmt = principal * r * (1 + r) ** total_periods / ((1 + r) ** total_periods - 1)

    balance = principal
    schedule = []
    for i in range(1, total_periods + 1):
        interest = balance * r
        principal_repaid = pmt - interest
        balance -= principal_repaid
        schedule.append({
            "period": i,
            "principal_repaid": principal_repaid,
            "interest": interest,
            "total_payment": pmt,
            "balance": max(balance, 0),
        })
    return schedule


def construction_period_interest(
    drawdowns: list[float],
    annual_rate: float,
) -> float:
    """
    简化建设期利息计算（假设每年借款均匀发生，当年计半年利息）。
    drawdowns: 每年借款额列表
    返回建设期利息合计。
    """
    total_interest = 0.0
    accumulated = 0.0
    for yr, amount in enumerate(drawdowns):
        # 上年累计借款 × 全年利率 + 本年借款 × 半年利率
        interest = accumulated * annual_rate + amount * annual_rate / 2
        total_interest += interest
        accumulated += amount + interest
    return total_interest
