"""莉莉放完大招进梦乡后别切回来 (搬自 ok-ww ef5f68d / #1877, 2026-11-27)。

梦乡 50 秒: 普攻、共鸣技能、声骸都没了, 平切进来什么也做不了。
同一下大招给的摇篮曲 25 秒, 莉莉一回场就没了, 所以前 25 秒连变奏入场也不要; 之后她的变奏会结束梦乡, 变奏可以进。
在场上看到她在睡但不知道睡了多久, 只拦 10 秒。
2027-01-01 实机: 离场 40 秒的饿死保护把她硬切上来, 按钮晚 0.1~0.2 秒才亮, 判脱战按了 15 秒中键。
现在有变奏先给她, 睡着上了场就按 R 叫醒。

在 coco-ww 根目录跑:  python\\python.exe -X utf8 tests\\test_lily_slumberland.py
"""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.char.BaseChar import CharType, SwitchPriority  # noqa: E402
from src.char.Lily import Lily  # noqa: E402


class FakeTask:
    now = 1000.0
    freeze = 0.0

    def time_elapsed_accounting_for_freeze(self, start, intro_motion_freeze=False):
        return self.now - start - self.freeze


class LilySlumberlandTest(unittest.TestCase):
    def setUp(self):
        self.task = FakeTask()
        self.lily = Lily(self.task, 0, char_type=CharType.HEALER)

    def asleep_for(self, elapsed, block=Lily.SLUMBERLAND_DURATION):
        self.lily.slumberland_start = self.task.now - elapsed
        self.lily.slumberland_block = block

    def priority(self, has_intro):
        return self.lily.get_switch_priority(has_intro=has_intro)

    def test_awake_lily_is_a_normal_target(self):
        self.assertFalse(self.lily.slumberland_block_active())
        self.assertGreater(self.priority(False), SwitchPriority.NO)
        self.assertGreater(self.priority(True), SwitchPriority.NO)

    def test_plain_switch_refused_for_the_whole_slumberland(self):
        for elapsed in (1, 25.1, 49.9):
            with self.subTest(elapsed=elapsed):
                self.asleep_for(elapsed)
                self.assertEqual(SwitchPriority.NO, self.priority(False))
        self.asleep_for(50.1)
        self.assertGreater(self.priority(False), SwitchPriority.NO)

    def test_intro_refused_only_while_cradle_lullaby_lasts(self):
        self.asleep_for(24.9)
        self.assertEqual(SwitchPriority.NO, self.priority(True))
        self.asleep_for(25.1)
        self.assertGreater(self.priority(True), SwitchPriority.NO)

    def test_sighting_blocks_briefly(self):
        self.asleep_for(9.9, block=Lily.SLUMBERLAND_SIGHTING_BLOCK)
        self.assertEqual(SwitchPriority.NO, self.priority(False))
        self.asleep_for(10.1, block=Lily.SLUMBERLAND_SIGHTING_BLOCK)
        self.assertGreater(self.priority(False), SwitchPriority.NO)

    def test_freeze_does_not_use_up_the_window(self):
        # 时停/卡肉不算时间
        self.asleep_for(55)
        self.task.freeze = 10
        self.assertEqual(SwitchPriority.NO, self.priority(False))

    def test_intro_goes_to_her_first_while_asleep(self):
        self.asleep_for(25.1)
        self.assertEqual(SwitchPriority.HIGH, self.priority(True))
        self.asleep_for(50.1)
        self.assertEqual(SwitchPriority.NORMAL, self.priority(True))


class SleepingOnField(FakeTask):
    """睡着被平切上场: 按钮 0.15 秒后才亮, 按 R 0.3 秒后醒; 醒了再按 R 就是放大招。"""

    def __init__(self, asleep=True):
        self.switched_at, self.asleep, self.woken_at, self.presses = self.now, asleep, None, []

    def time(self):
        return self.now

    def next_frame(self):
        self.now += 0.03

    def awake(self):
        return not self.asleep or (self.woken_at is not None and self.now >= self.woken_at)

    def find_one(self, *_, **__):
        return not self.awake() and self.now - self.switched_at >= 0.15

    def in_team(self):
        return True, 0, 3

    def press_r(self):
        self.presses.append('cast' if self.awake() else 'wake')
        self.woken_at = self.woken_at or self.now + 0.3

    def wait_until(self, condition, time_out=0, settle_time=0, **_):
        start, settled = self.now, None
        while self.now - start <= time_out:
            self.next_frame()
            settled = (settled or self.now) if condition() else None
            if settled and self.now - settled >= settle_time:
                return True


class LilyWakeUpTest(unittest.TestCase):
    def switch_in(self, slept, **task):
        task = SleepingOnField(**task)
        lily = Lily(task, 0, char_type=CharType.HEALER)
        lily.slumberland_start = task.now - slept
        lily.last_switch_in_time = task.now if slept > 1 else task.now - 10
        lily.click = lambda **_: None
        lily.send_liberation_key = task.press_r
        return lily, task

    def test_combat_check_is_skipped_before_the_button_shows(self):
        lily, task = self.switch_in(slept=43)
        self.assertFalse(lily.in_slumberland())
        self.assertTrue(lily.skip_combat_check())
        task.now += 0.3
        self.assertTrue(lily.skip_combat_check())

    def test_one_press_wakes_her(self):
        lily, task = self.switch_in(slept=43)
        with patch('src.char.Lily.time.time', task.time):
            self.assertTrue(lily.wake_up())
        self.assertEqual(['wake'], task.presses)

    def test_awake_lily_never_gets_the_key(self):
        lily, task = self.switch_in(slept=60, asleep=False)
        with patch('src.char.Lily.time.time', task.time):
            self.assertTrue(lily.wake_up())
        self.assertEqual([], task.presses)
        self.assertFalse(lily.skip_combat_check())

    def test_fresh_cast_is_not_undone(self):
        lily, task = self.switch_in(slept=0.5)
        with patch('src.char.Lily.time.time', task.time):
            self.assertFalse(lily.wake_up())
        self.assertEqual([], task.presses)


if __name__ == '__main__':
    unittest.main()
