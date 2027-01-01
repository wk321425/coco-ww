"""切守岸人带变奏: 她约 4.8 秒演出里队伍 HUD 和怪都看不到, 不能当成脱战。

2027-01-01 矩阵实机(安可+莫特斐+守岸人) 6 局中 2 局: 切人那圈里按键后的 sleep 判了脱战, 接着打时还当场上是安可, 每次白丢 18 秒。

在 coco-ww 根目录跑:  python\\python.exe -X utf8 tests\\test_shorekeeper_intro_switch.py
"""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.char.BaseChar import CharType  # noqa: E402
from src.char.Encore import Encore  # noqa: E402
from src.char.Mortefi import Mortefi  # noqa: E402
from src.char.ShoreKeeper import ShoreKeeper  # noqa: E402
from src.task.BaseCombatTask import BaseCombatTask, NotInCombatException  # noqa: E402


class FakeTask:
    """按下号码键后 hidden 秒看不到队伍 HUD, 也锁不到怪; 真的切人循环和脱战检查。"""
    now = 1000.0
    _in_combat = True
    _result_seen = False
    skip_combat_check = False
    switch_char_time_out = 5
    debug = False
    in_liberation = False

    def __init__(self, hidden):
        self.hidden, self.pressed_at = hidden, None

    def gone(self):
        return self.pressed_at is not None and self.now - self.pressed_at < self.hidden

    def in_team(self):
        return not self.gone(), -1 if self.gone() else 0 if self.pressed_at is None else 1, 3

    def in_combat(self):
        return not self.gone()

    def next_frame(self):
        self.now += 0.03

    def sleep(self, timeout):
        self.now += timeout
        self.sleep_check()

    def send_key(self, _):
        if self.pressed_at is None:
            self.pressed_at = self.now

    def raise_not_in_combat(self, message):
        self.skip_combat_check = False  # 真的那个会清掉(do_reset_to_false)
        raise NotInCombatException(message)

    def nothing(self, *_, **__):
        return None

    click = log_debug = check_perform_watch = check_team_changed = update_lib_portrait_icon = nothing
    add_freeze_duration = _apply_intro_flags = nothing


for _name in ('_press_until_switched', 'switch_next_char', 'check_combat', 'sleep_check'):
    setattr(FakeTask, _name, getattr(BaseCombatTask, _name))


class ShoreKeeperIntroTest(unittest.TestCase):
    def switch(self, target_class, hidden, has_intro=True):
        self.task = task = FakeTask(hidden)
        current = Encore(task, 0, char_type=CharType.MAIN_DPS)
        target = target_class(task, 1, char_type=CharType.HEALER)
        task.chars = [current, target]
        current.is_current_char = True
        current.f_break = task.nothing
        current.is_con_full = lambda: has_intro
        current.get_current_con = lambda: 1 if has_intro else 0.5
        target.wait_switch = lambda: False
        task._choose_switch_target = lambda *_, **__: target
        with patch('time.time', lambda: task.now), patch('src.task.kit_switch.hold', lambda *_: 0):
            task.switch_next_char(current)
        return current, target

    def test_her_cutscene_is_not_the_end_of_the_fight(self):
        for hidden in (4.9, 6):
            current, target = self.switch(ShoreKeeper, hidden)
            self.assertTrue(target.is_current_char)
            self.assertFalse(current.is_current_char)
            self.assertFalse(self.task.skip_combat_check)  # 切完照常判脱战

    def test_still_gives_up_when_the_hud_never_comes_back(self):
        with self.assertRaises(NotInCombatException):
            self.switch(ShoreKeeper, 99)
        self.assertLess(self.task.now, 1000 + 10)
        self.assertFalse(self.task.skip_combat_check)

    def test_others_still_check_combat(self):
        for target, has_intro in ((Mortefi, True), (ShoreKeeper, False)):
            with self.assertRaises(NotInCombatException):
                self.switch(target, 4.9, has_intro)
            self.assertLess(self.task.now, 1001)


if __name__ == '__main__':
    unittest.main()
