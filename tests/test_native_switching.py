"""内置代码的队怎么下场、切给谁(2027-01-01 矩阵实机 60 多局看出来的):

- 协奏差一点就走(守岸人 42 次下场 24 次在 85% 以上): 补满再走, 下一个人才有变奏
- 主C 下场以后两个辅助来回互切二三十秒: 各上一次就轮到主C; 只给下一位的延奏交给主C
- 队伍头像被演出挡住时不按大招; 处决的时停要扣

在 coco-ww 根目录跑:  python\\python.exe -X utf8 tests\\test_native_switching.py
"""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))

from src.char.Augusta import Augusta  # noqa: E402
from src.char.Baizhi import Baizhi  # noqa: E402
from src.char.BaseChar import BaseChar, CharType, SwitchPriority  # noqa: E402
from src.char.Camellya import Camellya  # noqa: E402
from src.char.Iuno import Iuno  # noqa: E402
from src.char.Mortefi import Mortefi  # noqa: E402
from src.char.Sanhua import Sanhua  # noqa: E402
from src.char.ShoreKeeper import ShoreKeeper  # noqa: E402
from src.task import kit_switch  # noqa: E402
from src.task.BaseCombatTask import BaseCombatTask  # noqa: E402
from test_kit_switch import FakeTask  # noqa: E402

MAIN, SUB, HEALER = CharType.MAIN_DPS, CharType.SUB_DPS, CharType.HEALER


class TeamCase(unittest.TestCase):
    def team(self, *members):
        self.task = FakeTask()
        clock = patch('time.time', lambda: self.task.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.task.use_liberation, self.task.in_liberation = True, False
        self.task.chars = [cls(self.task, i, char_type=role, buff_time=buff)
                           for i, (cls, role, buff) in enumerate(members)]
        self.task.has_char = lambda cls: next((char for char in self.task.chars if isinstance(char, cls)), None)
        for char in self.task.chars:
            char.liberation_available = lambda: False
        names = frozenset(type(char).__name__ for char in self.task.chars)
        listed = patch.object(kit_switch, 'SIMPLE_TEAMS', (names,))
        listed.start()
        self.addCleanup(listed.stop)
        return self.task.chars

    def augusta_team(self):
        return self.team((Augusta, MAIN, 0), (Iuno, SUB, 14), (ShoreKeeper, HEALER, 30))

    def leave(self, char, intro=False):
        """char 下场, 返回切给谁; 上场下场的时间照真的记。"""
        target = self.task._choose_switch_target(char, intro)
        char.last_switch_time = self.task.now
        if intro:
            char.last_buff_time = self.task.now
        target.last_switch_in_time = self.task.now
        self.task.now += 3
        return target


class WhoIsNextTest(TeamCase):
    def test_supports_take_one_turn_each_then_the_main_dps(self):
        augusta, iuno, shorekeeper = self.augusta_team()
        self.assertIs(self.leave(augusta), iuno)
        self.assertIs(self.leave(iuno), shorekeeper)
        self.assertIs(self.leave(shorekeeper), augusta)  # 原来又切回尤诺, 来回 7 次

    def test_supports_who_open_the_fight_take_one_turn_each_too(self):
        augusta, iuno, shorekeeper = self.augusta_team()
        self.assertIs(self.leave(iuno), shorekeeper)
        self.assertIs(self.leave(shorekeeper), augusta)

    def test_next_only_outro_goes_to_the_main_dps(self):
        augusta, iuno, shorekeeper = self.augusta_team()
        self.assertIs(self.leave(augusta), iuno)
        self.assertIs(self.leave(iuno, intro=True), augusta)  # 守岸人还没挂增益, 也先给主C

    def test_team_outro_still_lets_the_sub_go_first(self):
        augusta, iuno, shorekeeper = self.augusta_team()
        augusta.last_switch_time = self.task.now
        self.assertIs(self.leave(shorekeeper, intro=True), iuno)

    def test_teams_without_exactly_one_main_dps_are_left_alone(self):
        self.team((Augusta, SUB, 14), (Iuno, SUB, 14), (ShoreKeeper, HEALER, 30))
        self.assertFalse(kit_switch.simple(self.task))

    def test_custom_team_code_is_left_alone(self):
        augusta, _, shorekeeper = self.augusta_team()

        class Macro(Iuno):
            __module__ = 'configs.custom_teams.x.Iuno'

            def do_perform(self):
                pass
        self.task.chars[1] = Macro(self.task, 1, char_type=SUB, buff_time=14)
        self.task.con = 0.9
        self.assertFalse(kit_switch.simple(self.task))
        self.assertEqual(kit_switch.hold(self.task, shorekeeper, False), 0)

    def test_baizhi_outro_goes_straight_to_camellya(self):
        camellya, sanhua, baizhi = self.team((Camellya, MAIN, 0), (Sanhua, SUB, 14), (Baizhi, HEALER, 30))
        self.assertIs(self.leave(baizhi, intro=True), camellya)


class TopUpTest(TeamCase):
    def hold(self, char, con, intro=False):
        self.task.con, char.current_con = con, 0
        return kit_switch.hold(self.task, char, intro)

    def test_stays_when_concerto_is_close(self):
        augusta, iuno, shorekeeper = self.augusta_team()
        for char, con, seconds in ((iuno, 0.72, kit_switch.CON_HOLD), (shorekeeper, 0.94, kit_switch.CON_HOLD),
                                   (iuno, 0.5, 0), (augusta, 0.93, kit_switch.NEAR_FULL_HOLD), (augusta, 0.8, 0)):
            self.assertEqual(self.hold(char, con), seconds, (char, con))
        self.assertEqual(self.hold(iuno, 1, intro=True), 0)

    def test_someone_in_a_hurry_goes_first(self):
        augusta, iuno, shorekeeper = self.augusta_team()
        augusta.get_switch_priority = lambda **_: SwitchPriority.MUST
        self.task.get_current_char = lambda raise_exception=False: iuno
        self.assertEqual(self.hold(iuno, 0.9), 0)

    def top_up(self, *cons):
        """每 0.1 秒一帧, 依次读到 cons(最后一个一直重复); 返回补了几秒。"""
        _, iuno, _ = self.augusta_team()
        start, iuno.current_con = self.task.now, 0
        self.task.get_current_con = lambda: cons[min(int((self.task.now - start) * 10), len(cons) - 1)]
        self.task.click = lambda **_: None
        self.task.next_frame = lambda: setattr(self.task, 'now', self.task.now + 0.1)
        iuno.check_combat = lambda: None
        iuno.top_up(3)
        return round(self.task.now - start, 1)

    def test_gives_up_when_the_boss_flew_away(self):
        self.assertLess(self.top_up(0.92), 1.5)

    def test_keeps_going_while_it_rises(self):
        self.assertAlmostEqual(self.top_up(*[0.74 + 0.015 * i for i in range(18)], 1), 1.8, delta=0.15)

    def test_only_listed_teams(self):
        _, iuno, _ = self.augusta_team()
        with patch.object(kit_switch, 'SIMPLE_TEAMS', ()):
            self.assertEqual(self.hold(iuno, 0.9), 0)
            self.assertFalse(kit_switch.simple(self.task))

    def test_once_per_visit(self):
        _, iuno, _ = self.augusta_team()
        iuno.kit_held_for = iuno.last_switch_in_time = self.task.now
        self.assertEqual(self.hold(iuno, 0.9), 0)


class HiddenHudTest(TeamCase):
    def test_waits_for_the_hud_before_pressing(self):
        _, iuno, _ = self.augusta_team()
        seen = iter([False, False, True])
        self.task.in_team = lambda: (next(seen), 1, 3)
        self.task.wait_until = lambda check, time_out=0: any(check() for _ in range(2))
        self.assertTrue(iuno.native_hud_ready())
        self.task.in_team = lambda: (False, -1, 0)
        iuno.task.get_current_con = lambda: 0
        pressed = []
        iuno.send_liberation_key = lambda **_: pressed.append(1)
        iuno.liberation_available = lambda: True
        self.assertFalse(BaseChar.click_liberation(iuno))
        self.assertFalse(pressed)

    def test_execution_freeze_is_counted(self):
        _, iuno, _ = self.augusta_team()
        froze = []
        self.task.f_break = lambda: True
        self.task.add_freeze_duration = lambda start, duration, freeze_time: froze.append(duration)
        iuno.f_break()
        self.assertEqual(froze, [BaseChar.BREAK_FREEZE])


if __name__ == '__main__':
    unittest.main()
