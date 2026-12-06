"""核心规则自测：python -m unittest test_core -v（不需要安装 AstrBot）。"""

from __future__ import annotations

import time
import unittest
from datetime import datetime

from dice_core import (
    align_up,
    dice_probability,
    evaluate,
    is_in_quiet_hours,
    next_gate_open_at,
    parse_quiet_hours,
    summarize_stats,
)

BASE_PARAMS = {
    "mode": "dice",
    "idle_threshold_ms": 15 * 60_000,
    "guarantee_count": 90,
    "base_probability": 0.006,
    "ramp_start": 74,
    "ramp_step": 0.06,
    "random_probability": 0.3,
    "quiet_segments": [],
    "defer_private": True,
    "defer_phrases": ["晚安"],
}


class DiceCoreTest(unittest.TestCase):
    def test_probability_boundaries(self):
        self.assertAlmostEqual(dice_probability(BASE_PARAMS, 1), 0.006)
        self.assertAlmostEqual(dice_probability(BASE_PARAMS, 73), 0.006)
        self.assertAlmostEqual(dice_probability(BASE_PARAMS, 74), 0.066)
        self.assertAlmostEqual(dice_probability(BASE_PARAMS, 75), 0.126)
        self.assertAlmostEqual(dice_probability(BASE_PARAMS, 89), 0.966)  # 0.006 + 16*0.06
        self.assertEqual(dice_probability(BASE_PARAMS, 90), 1.0)  # 保底必中

    def test_quiet_hours(self):
        segments = parse_quiet_hours("23-8,12-13")
        self.assertEqual(segments, [(23, 8), (12, 13)])
        night = int(datetime.now().replace(hour=23, minute=10).timestamp() * 1000)
        noon = int(datetime.now().replace(hour=12, minute=30).timestamp() * 1000)
        morning = int(datetime.now().replace(hour=9, minute=30).timestamp() * 1000)
        self.assertTrue(is_in_quiet_hours(segments, night))
        self.assertTrue(is_in_quiet_hours(segments, noon))
        self.assertFalse(is_in_quiet_hours(segments, morning))

    def test_gates_freeze_count(self):
        now = int(time.time() * 1000)
        st = {"last_incoming_at": now - 2 * 60_000, "roll_count": 5}
        result = evaluate(BASE_PARAMS, st, "group:1", now, rnd=lambda: 0.0)
        self.assertFalse(result["fire"])
        self.assertEqual(result["reason"], "idle-not-enough")
        self.assertNotIn("count", result)  # 门控期计数必须冻结

        st = {"last_incoming_at": now - 30 * 60_000, "roll_count": 5}
        quiet = dict(BASE_PARAMS, quiet_segments=[(0, 24)])
        result = evaluate(quiet, st, "group:1", now, rnd=lambda: 0.0)
        self.assertEqual(result["reason"], "quiet-hours")
        self.assertNotIn("count", result)

        st = {"last_incoming_at": now - 30 * 60_000, "roll_count": 5, "last_peer_text": "晚安"}
        result = evaluate(BASE_PARAMS, st, "private:1", now, rnd=lambda: 0.0)
        self.assertEqual(result["reason"], "deferred-chat")
        self.assertNotIn("count", result)

        # AstrBot 的 UMO 不是 private: 前缀，靠会话上的 is_private 判定。
        result = evaluate(
            BASE_PARAMS, dict(st, is_private=True), "aiocqhttp:FriendMessage:123", now,
            rnd=lambda: 0.0,
        )
        self.assertEqual(result["reason"], "deferred-chat")

    def test_dice_miss_and_hit(self):
        now = int(time.time() * 1000)
        st = {"last_incoming_at": now - 30 * 60_000, "roll_count": 73}
        miss = evaluate(BASE_PARAMS, st, "group:1", now, rnd=lambda: 0.9)
        self.assertFalse(miss["fire"])
        self.assertEqual(miss["roll"], 74)
        self.assertEqual(miss["count"], 74)

        hit = evaluate(BASE_PARAMS, st, "group:1", now, rnd=lambda: 0.0)
        self.assertTrue(hit["fire"])
        self.assertEqual(hit["count"], 0)  # 命中归零
        self.assertEqual(hit["roll"], 74)

        guaranteed = evaluate(BASE_PARAMS, {"last_incoming_at": now - 30 * 60_000, "roll_count": 89}, "group:1", now, rnd=lambda: 0.999)
        self.assertTrue(guaranteed["fire"])  # 第 90 投必中

    def test_next_gate_open_and_align(self):
        now = int(time.time() * 1000)
        st = {"last_incoming_at": now - 30 * 60_000}
        gate = next_gate_open_at(dict(BASE_PARAMS, quiet_segments=[(0, 24)]), st, now)
        self.assertGreater(gate, now)
        self.assertGreaterEqual(align_up(now, 60_000, gate + 1000), gate + 1000)

    def test_stats_summary(self):
        stats = {
            "hits": 3, "rolls": 100, "resets": 2,
            "intervals": [
                {"r": 20, "t": 1, "v": 2},
                {"r": 30, "t": 2, "v": 2},
                {"r": 108, "t": 3, "v": 1},  # 旧口径不参与平均
            ],
        }
        result = summarize_stats(stats)
        self.assertEqual(result["avg"], 25.0)
        self.assertEqual(result["best"], 20)
        self.assertEqual(result["worst"], 30)
        self.assertEqual(result["sampled"], 2)


if __name__ == "__main__":
    unittest.main()
