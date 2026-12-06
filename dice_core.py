"""投骰核心规则：纯逻辑，不依赖 AstrBot，便于单独测试。

规则口径移植自 dsh-qq-dice + qq-bridge（MIT），保持与原版一致：
  · 第 1 ~ ramp_start-1 投：固定基础概率；
  · 第 ramp_start 投起：基础概率 + (n - ramp_start + 1) × ramp_step；
  · 第 guarantee_count 投起：100% 命中；
  · 安静不足 / 静音时段 / 私聊「改天聊」期间：门控不投、计数冻结；
  · 命中记「本轮第几投」= 命中前计数 + 1（天然 ≤ 保底次数）。
"""

from __future__ import annotations

import math
import random
from datetime import datetime
from typing import Any

# 私聊免打扰短语：最后一条对方消息命中其中任一个就暂停冒泡，对方再发新消息即解除。
DEFER_PHRASES: tuple[str, ...] = (
    "明天聊", "明天再聊", "明天再说", "明天说", "明天见",
    "改天聊", "改天再聊", "改天再说", "回头聊", "回头再聊", "回头再说",
    "下次聊", "下次再聊", "下次再说", "晚安", "睡了", "去睡了", "先睡了",
    "先下了", "下线了", "不聊了", "就到这", "今天到这", "先这样",
)


def clamp(value: Any, low: float, high: float, default: float) -> float:
    """把任意输入夹到 [low, high]，非法值回退 default。"""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(number):
        return default
    return min(high, max(low, number))


def as_int(value: Any, default: int, minimum: int = 0) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, number)


def parse_quiet_hours(text: Any) -> list[tuple[int, int]]:
    """把 '23-8,12-13' 解析成 [(23, 8), (12, 13)]，左闭右开、可跨零点。"""
    if not isinstance(text, str) or not text.strip():
        return []
    segments: list[tuple[int, int]] = []
    for part in text.replace("，", ",").split(","):
        part = part.strip()
        if not part or "-" not in part:
            continue
        left, _, right = part.partition("-")
        try:
            start, end = int(left.strip()), int(right.strip())
        except ValueError:
            continue
        if 0 <= start <= 24 and 0 <= end <= 24 and start != end:
            segments.append((start, end))
    return segments


def is_in_quiet_hours(segments: list[tuple[int, int]], now_ms: int | None = None) -> bool:
    """按本地整点判断是否处于静音时段。"""
    if not segments:
        return False
    hour = datetime.fromtimestamp((now_ms or 0) / 1000).hour if now_ms else datetime.now().hour
    for start, end in segments:
        if start < end:
            if start <= hour < end:
                return True
        elif hour >= start or hour < end:  # 跨零点，例如 23 → 8
            return True
    return False


def dice_probability(params: dict[str, Any], roll: int) -> float:
    """第 roll 投的命中概率（1-based），规则与 qq-bridge 完全一致。"""
    n = as_int(roll, 1, 1)
    base = clamp(params.get("base_probability"), 0.0, 1.0, 0.006)
    guarantee = as_int(params.get("guarantee_count"), 90, 1)
    ramp_start = as_int(params.get("ramp_start"), 74, 2)
    step = clamp(params.get("ramp_step"), 0.0, 1.0, 0.06)
    if n >= guarantee:
        return 1.0
    if n < ramp_start:
        return base
    # 保留 6 位小数，避免 0.006 + 0.06 变成 0.06600000000000001
    return min(1.0, round((base + (n - ramp_start + 1) * step) * 1e6) / 1e6)


def random_probability(params: dict[str, Any], state: dict[str, Any], now_ms: int) -> float:
    """random 模式概率：基础值 + 深夜/刚聊过/一小时说太多 的衰减。"""
    prob = clamp(params.get("random_probability"), 0.0, 1.0, 0.3)
    last_reply = as_int(state.get("last_bot_reply_at"), 0)
    if last_reply and now_ms - last_reply < 30 * 60 * 1000:
        prob *= 0.5
    hour = datetime.fromtimestamp(now_ms / 1000).hour
    if hour >= 23 or hour < 8:
        prob *= 0.3
    recent = state.get("recent_bot_texts") or []
    if len(recent) >= 5:
        prob *= 0.3
    return min(1.0, max(0.0, prob))


def is_deferred(key: str, state: dict[str, Any], params: dict[str, Any]) -> bool:
    """仅私聊：最后一条对方消息含免打扰短语 → 暂缓。"""
    if not params.get("defer_private", True):
        return False
    is_private = bool(state.get("is_private")) or str(key).startswith("private:")
    if not is_private and not params.get("defer_all", False):
        return False
    text = str(state.get("last_peer_text") or "")
    if not text:
        return False
    phrases = params.get("defer_phrases") or list(DEFER_PHRASES)
    return any(str(word) in text for word in phrases if str(word))


def evaluate(
    params: dict[str, Any],
    state: dict[str, Any],
    key: str = "",
    now_ms: int | None = None,
    rnd: Any = None,
) -> dict[str, Any]:
    """一次主动机会判定。

    返回 {fire, reason, idle_ms, probability, roll, count}。
    门控不通过时不返回 count（保持计数冻结，这是原版的关键口径）。
    """
    now = now_ms if now_ms is not None else int(datetime.now().timestamp() * 1000)
    random_fn = rnd or random.random
    mode = str(params.get("mode") or "dice")
    if mode not in ("dice", "always", "random"):
        mode = "dice"
    idle_threshold = as_int(params.get("idle_threshold_ms"), 15 * 60 * 1000)
    last_incoming = as_int(state.get("last_incoming_at"), 0)
    idle = max(0, now - last_incoming)

    if idle < idle_threshold:
        return {"fire": False, "reason": "idle-not-enough", "idle_ms": idle, "probability": 0.0}
    if is_in_quiet_hours(params.get("quiet_segments") or [], now):
        return {"fire": False, "reason": "quiet-hours", "idle_ms": idle, "probability": 0.0}
    if is_deferred(key, state, params):
        return {"fire": False, "reason": "deferred-chat", "idle_ms": idle, "probability": 0.0}

    if mode == "always":
        return {
            "fire": True, "reason": "always", "idle_ms": idle,
            "probability": 1.0, "roll": None, "count": None,
        }
    if mode == "random":
        prob = random_probability(params, state, now)
        return {
            "fire": bool(random_fn() < prob), "reason": "random", "idle_ms": idle,
            "probability": prob, "roll": None, "count": None,
        }

    count = as_int(state.get("roll_count"), 0)
    roll = count + 1
    probability = dice_probability(params, roll)
    fire = probability >= 1 or bool(random_fn() < probability)
    return {
        "fire": fire,
        "reason": "dice-hit" if fire else "dice-miss",
        "idle_ms": idle,
        "probability": probability,
        "roll": roll,
        "count": 0 if fire else roll,  # 命中归零，未命中累加
    }


def next_gate_open_at(
    params: dict[str, Any], state: dict[str, Any], now_ms: int | None = None
) -> int:
    """门控预计解除时刻（毫秒时间戳）；用于跳过静音期空转。"""
    now = now_ms if now_ms is not None else int(datetime.now().timestamp() * 1000)
    idle_threshold = as_int(params.get("idle_threshold_ms"), 15 * 60 * 1000)
    last_incoming = as_int(state.get("last_incoming_at"), 0)
    idle_open = last_incoming + idle_threshold
    candidate = max(now + 1000, idle_open)
    segments = params.get("quiet_segments") or []
    if segments and is_in_quiet_hours(segments, candidate):
        # 按整点步进，最多找 49 小时，避免死循环。
        for _ in range(49):
            candidate = (candidate // 3_600_000 + 1) * 3_600_000
            if not is_in_quiet_hours(segments, candidate):
                break
    return candidate


def align_up(anchor_ms: int, interval_ms: int, not_before_ms: int) -> int:
    """把下次投骰时刻对齐到原相位刻度，且不早于 not_before_ms。"""
    interval = max(1000, as_int(interval_ms, 60_000, 1000))
    anchor = as_int(anchor_ms, 0)
    target = not_before_ms
    if anchor > 0:
        steps = max(0, math.ceil((target - anchor) / interval))
        target = anchor + steps * interval
    return max(target, not_before_ms)


def summarize_stats(stats: dict[str, Any]) -> dict[str, Any]:
    """按 DSH 版口径汇总：平均 = 每轮命中实际用了几投的均值。"""
    intervals = [
        as_int(item.get("r"), 0, 1)
        for item in (stats.get("intervals") or [])
        if isinstance(item, dict) and item.get("v") == 2
    ]
    hits = as_int(stats.get("hits"), 0)
    return {
        "hits": hits,
        "rolls": as_int(stats.get("rolls"), 0),
        "resets": as_int(stats.get("resets"), 0),
        "sampled": len(intervals),
        "avg": round(sum(intervals) / len(intervals), 2) if intervals else None,
        "best": min(intervals) if intervals else None,
        "worst": max(intervals) if intervals else None,
        "recent": intervals[-5:],
    }
