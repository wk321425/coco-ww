"""按角色机制切人(src/task/kit_switch.py + src/char/kits.py), 先在心锁莉的内置代码上试。

整场模拟里每次上场打多久是照心锁莉自定义轴的实机记录(2027-01-01 01:08、2026-12-23 19:41, 扣掉时停)填的,
验的是切人的次序和增益续得上不上, 打得出打不出技能要看实机。

在 coco-ww 根目录跑:  python\\python.exe -X utf8 tests\\test_kit_switch.py
"""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.char import kits  # noqa: E402
from src.char.BaseChar import CharType, SwitchPriority  # noqa: E402
from src.char.CharFactory import _char_dict_raw  # noqa: E402
from src.char.Hsin import Hsin  # noqa: E402
from src.char.Lily import Lily  # noqa: E402
from src.char.Suoming import Suoming  # noqa: E402
from src.char.Verina import Verina  # noqa: E402
from src.task import kit_switch  # noqa: E402
from src.task.BaseCombatTask import BaseCombatTask  # noqa: E402


class FakeTask:
    """只有选人要用到的那几样, 选人的代码是真的。"""
    char_config = {}
    now = 1000.0
    combat_start = 1000.0
    con = 0.0

    def time_elapsed_accounting_for_freeze(self, start, intro_motion_freeze=False):
        return 10000 if start < 0 else self.now - start

    def switchable(self, char):
        return True

    def get_current_con(self):
        return self.con

    def _log_switch_choice(self, current_char, target, has_intro, reason):
        self.reason = reason
        return target

    def _log_switch_candidate(self, char, priority):
        pass


for _name in ('_choose_switch_target', '_oldest_switch_target', '_unbuffed_support_target', '_switch_rule_3_target',
              '_target_has_switch_cd', '_buff_remaining', '_lowest_buff_remaining_target', '_unbuffed_non_main_target',
              '_choose_intro_switch_target', '_choose_switch_target_by_buff_time', '_starvation_guard_enabled',
              '_starving_priority', '_off_field_seconds', '_main_dps_waiting_too_long', 'STARVE_NORMAL_SECONDS',
              'STARVE_MUST_SECONDS', 'STARVE_PRIORITY', 'MAIN_DPS_MAX_WAIT'):
    setattr(FakeTask, _name, getattr(BaseCombatTask, _name))


class KitSwitchCase(unittest.TestCase):
    def setUp(self):
        self.task = FakeTask()
        clock = patch('time.time', lambda: self.task.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.lily = Lily(self.task, 0, char_type=CharType.HEALER, buff_time=30)
        self.suoming = Suoming(self.task, 1, char_type=CharType.SUB_DPS, buff_time=8)
        self.hsin = Hsin(self.task, 2, char_type=CharType.MAIN_DPS)
        self.task.chars = [self.lily, self.suoming, self.hsin]
        self.lily.in_slumberland = lambda: False
        for char in self.task.chars:
            char.last_switch_time = self.task.now

    def choose(self, current, has_intro):
        return self.task._choose_switch_target(current, has_intro)

    def later(self, seconds=100):
        """打了一阵了, 三个人都刚轮过(不触发太久没上场的保护)。"""
        self.task.now += seconds
        for char in self.task.chars:
            char.last_switch_time = self.task.now - 5

    def lily_gave_buff(self, ago, asleep=True):
        self.lily.last_buff_time = self.task.now - ago
        self.lily.last_full_con_switch_time = self.task.now - ago
        if asleep:
            self.lily.slumberland_start = self.task.now - ago


class PickTest(KitSwitchCase):
    def test_suoming_buff_goes_to_hsin_even_when_lily_has_no_buff(self):
        # 日志里 106 次只给下一位的增益有 28 次给了辅助、副C, 一换人就没了
        self.assertIs(self.hsin, self.choose(self.suoming, True))
        with patch.object(kit_switch, 'KIT_TEAMS', ()):
            self.assertIs(self.lily, self.choose(self.suoming, True))  # 原来的选法

    def test_lily_is_called_back_before_her_buff_runs_out(self):
        self.later()
        self.lily_gave_buff(26)  # 还剩 4 秒, 她攒满协奏要 8.5 秒
        self.assertIs(self.lily, self.choose(self.hsin, True))
        self.assertIs(self.lily, self.choose(self.hsin, False))  # 没变奏也叫, 睡着按 R 叫得醒

    def test_lily_is_left_alone_while_her_lullaby_lasts(self):
        self.later()
        self.lily_gave_buff(10)
        self.assertIs(self.suoming, self.choose(self.hsin, True))

    def test_lily_hands_over_to_whoever_is_ready(self):
        self.later()
        self.lily_gave_buff(0)
        self.assertIs(self.suoming, self.choose(self.lily, True))
        self.suoming.last_liberation = self.task.now - 5  # 锁暝的大招还要 20 秒, 心的都好了
        self.assertIs(self.hsin, self.choose(self.lily, True))
        self.hsin.kit_used['R 转相'] = self.task.now - 1  # 心的还要 24 秒: 锁暝先
        self.assertIs(self.suoming, self.choose(self.lily, True))

    def test_inner_cooldown_counts_too(self):
        # 转相好了, 镇红尘那个 24 秒一次的内置冷却没好, 也不算好
        self.hsin.kit_used['镇红尘(了尘愿)'] = self.task.now - 20
        self.assertAlmostEqual(4, kit_switch.ready_in(self.hsin))
        self.assertFalse(kit_switch.inner_ready(self.hsin, '镇红尘(了尘愿)'))
        self.assertEqual(0, kit_switch.ready_in(self.suoming))

    def test_unison_goes_to_suoming(self):
        self.later()
        self.lily_gave_buff(26)
        self.hsin.unison_start = self.task.now - 1
        self.assertIs(self.suoming, self.choose(self.hsin, True))
        self.hsin.unison_start = self.task.now - 6  # 同奏过了 5 秒
        self.assertIs(self.lily, self.choose(self.hsin, True))

    def test_must_still_wins(self):
        self.lily.get_switch_priority = lambda **kwargs: SwitchPriority.MUST
        self.assertIs(self.lily, self.choose(self.suoming, True))

    def test_only_the_pilot_team_with_builtin_code(self):
        self.assertTrue(kit_switch.enabled(self.task))
        self.task.chars[0] = Verina(self.task, 0, char_type=CharType.HEALER)
        self.assertFalse(kit_switch.enabled(self.task))
        self.task.chars[0] = self.lily
        self.task.char_config = {'Suoming DPS': True}  # 锁暝也当主C: 两个主C, 不插手
        self.assertFalse(kit_switch.enabled(self.task))
        self.task.char_config = {}
        with patch.object(Hsin, '__module__', 'custom'), patch.object(Hsin.do_perform, '__module__', 'custom'):
            self.assertFalse(kit_switch.enabled(self.task))


class HoldTest(KitSwitchCase):
    def hold(self, current, has_intro):
        return kit_switch.hold(self.task, current, has_intro)

    def test_waits_for_lily_a_few_seconds(self):
        self.later()
        self.lily_gave_buff(22)
        self.assertAlmostEqual(3, self.hold(self.hsin, True))
        self.lily_gave_buff(15)  # 还要 10 秒: 不等, 先上锁暝
        self.assertEqual(0, self.hold(self.hsin, True))
        self.lily_gave_buff(26)  # 已经能叫了
        self.assertEqual(0, self.hold(self.hsin, True))

    def test_tops_up_concerto_when_close(self):
        self.task.con = 0.8
        self.assertEqual(kit_switch.CON_HOLD, self.hold(self.suoming, False))
        self.assertEqual(kit_switch.CON_HOLD, self.hold(self.hsin, False))  # 莉莉等着变奏
        self.task.con = 0.5
        self.assertEqual(0, self.hold(self.suoming, False))

    def test_sleeping_lily_cannot_top_up(self):
        self.task.con = 0.8
        self.lily.in_slumberland = lambda: True
        self.assertEqual(0, self.hold(self.lily, False))

    def test_once_per_field_visit(self):
        self.task.con = 0.8
        self.suoming.last_switch_in_time = self.suoming.kit_held_for = self.task.now
        self.assertEqual(0, self.hold(self.suoming, False))

    def test_suoming_leaves_at_once_with_his_buff(self):
        self.later()
        self.lily_gave_buff(22)
        self.assertEqual(0, self.hold(self.suoming, True))


class RelayTest(KitSwitchCase):
    """心 转相 -> 同奏切锁暝 -> 锁暝协奏满变奏回来 -> 心接着打万阙垂天。"""

    def setUp(self):
        super().setUp()
        self.calls = []
        self.hsin.click_resonance = lambda **kwargs: self.calls.append('e')
        self.hsin.switch_next_char = lambda **kwargs: self.calls.append(kwargs)

    def test_hands_over_only_after_an_intro(self):
        self.hsin.perform_everything = lambda: self.calls.append(self.hsin.start_relay())
        self.hsin.has_intro = False
        self.hsin.do_perform()
        self.assertEqual([False, {'free_intro': False}], self.calls)  # 没有变奏·应世相, 转相不给同奏
        self.calls.clear()
        self.hsin.has_intro = True
        self.hsin.do_perform()
        self.assertEqual(['e', True, {'free_intro': True}], self.calls)

    def test_comes_back_into_the_finisher(self):
        seen = []
        self.hsin.perform_everything = lambda: seen.append((self.hsin.finisher_start, self.hsin.start_relay()))
        self.hsin.has_intro = True
        self.hsin.relay_start = self.task.now - 12
        self.hsin.do_perform()
        self.assertEqual([(self.task.now, False)], seen)  # 接着打收尾, 不再转手一次
        self.assertEqual([{'free_intro': False}], self.calls)
        self.hsin.relay_start = self.task.now - 50  # 心相心生 45 秒过了: 从头来
        self.hsin.do_perform()
        self.assertIsNone(seen[1][0])

    def test_no_second_liberation_while_the_hud_is_hidden(self):
        # 2027-01-01 06:31:20: 镇寰宇的演出里按了 R, 界面回来就当成万阙垂天放过了, 切给了莉莉
        hud = [False]
        self.task.in_team = lambda: (hud[0], 2, 3)
        self.task.find_one = lambda *args, **kwargs: None
        self.hsin.liberation_available = lambda: True
        self.hsin.click_liberation = lambda **kwargs: self.calls.append('r') or True
        self.hsin.lib2_cast_this_turn = False
        self.assertFalse(self.hsin.lib(after_heavy=True))
        self.assertEqual([], self.calls)
        self.assertFalse(self.hsin.lib2_cast_this_turn)
        hud[0] = True
        self.assertTrue(self.hsin.lib(after_heavy=True))
        self.assertEqual(['r'], self.calls)
        self.assertTrue(self.hsin.lib2_cast_this_turn)

    def test_no_relay_in_other_teams(self):
        self.task.chars[0] = Verina(self.task, 0, char_type=CharType.HEALER)
        self.hsin.unison_armed = True
        self.assertFalse(self.hsin.start_relay())
        self.assertEqual([], self.calls)


class SuomingEchoTest(KitSwitchCase):
    """锁暝的声骸在离场前一刻放(暗鸟会变身): 大招后一直按到放出来再切人, 第二次上场开头不放。"""

    def setUp(self):
        super().setUp()
        self.calls = []
        self.liberated = True
        so = self.suoming
        so.continues_normal_attack = lambda *args, **kwargs: self.calls.append('a')
        so.click_liberation = lambda **kwargs: self.calls.append('r') or self.liberated
        so.f_break = lambda **kwargs: self.calls.append('f')
        so.switch_next_char = lambda **kwargs: self.calls.append(('switch', kwargs.get('free_intro', False)))

    def swallow_echo(self, until):
        """until 之前按的声骸都被收招吞掉, 之后那一下才进冷却。"""
        self.task.fired = None

        def press():
            self.calls.append('q')
            if self.task.now >= until and self.task.fired is None:
                self.task.fired = self.task.now

        def next_frame():
            self.task.now += 0.05

        self.suoming.send_echo_key = press
        self.task.next_frame = next_frame
        self.task.is_open_world_auto_combat = lambda: False
        self.suoming.has_cd = lambda name: self.task.fired is not None
        self.suoming.echo_available = lambda: self.task.fired is None

    def test_presses_until_the_echo_is_out_then_leaves(self):
        self.swallow_echo(self.task.now + 0.5)
        self.suoming.has_intro = True
        self.suoming.do_perform()
        self.assertEqual(['a', 'r', 'f'], self.calls[:3])  # 先处决再变身
        self.assertEqual({'q'}, set(self.calls[3:-1]))
        self.assertGreater(self.calls.count('q'), 1)
        self.assertEqual(('switch', True), self.calls[-1])
        self.assertLess(self.task.now - self.task.fired, 0.1)  # 放出来马上切, 不等变身

    def test_leaves_anyway_when_the_echo_never_comes_out(self):
        self.swallow_echo(self.task.now + 999)
        start = self.task.now
        self.suoming.do_perform()
        self.assertEqual(('switch', True), self.calls[-1])
        self.assertLess(self.task.now - start, 1.2)

    def test_echo_on_cooldown_does_not_hold_her(self):
        self.swallow_echo(self.task.now)
        self.task.fired = start = self.task.now
        self.suoming.do_perform()
        self.assertNotIn('q', self.calls)
        self.assertEqual(start, self.task.now)

    def test_second_visit_keeps_the_echo_for_the_end(self):
        self.liberated = False
        self.suoming.has_intro = True
        self.suoming.click_echo = lambda **kwargs: self.calls.append('q')
        self.suoming.perform_forte = lambda: self.calls.append('forte')  # 里面最后才放声骸
        self.suoming.do_perform()
        self.assertEqual(['a', 'r', 'forte', ('switch', False)], self.calls)


class WholeFightTest(KitSwitchCase):
    def visit(self, char, intro):
        """上场一次: 返回 (打多久, 走的时候算不算变奏)。"""
        now = self.task.now
        if char is self.lily:
            self.lily.slumberland_start = now + 8.5
            return 8.5, True
        if char is self.suoming:
            if intro and kit_switch.ready_in(self.suoming) <= kit_switch.READY_SLACK:
                self.suoming.last_liberation = now + 2.5
                return 3.0, True
            return (10.0, True) if intro else (1.1, False)
        if self.relaying:
            self.relaying = False
            return 8.0, True
        if not intro or kit_switch.ready_in(self.hsin) > 0:
            return 6.0, False
        self.hsin.kit_used['R 转相'] = self.hsin.kit_used['镇红尘(了尘愿)'] = now + 4
        if kit_switch.enabled(self.task):
            self.relaying = True
            self.hsin.unison_start = now + 5
            return 5.5, True
        return 16.0, True

    def fight(self, seconds=300):
        self.relaying = False
        log, current, intro = [], self.hsin, False
        end = self.task.now + seconds
        while self.task.now < end:
            current.last_switch_in_time = self.task.now
            stay, leave_intro = self.visit(current, intro)
            self.task.now += stay
            self.task.con = 1.0 if leave_intro else 0.5
            held = kit_switch.hold(self.task, current, leave_intro)
            self.task.now += held
            target = self.choose(current, leave_intro)
            log.append((self.task.now, current.name, target.name, leave_intro, held, self.task.reason))
            current.switch_out(con_full=leave_intro)
            self.hsin.unison_start = -1
            self.task.now += 0.1
            current, intro = target, leave_intro
        return log

    def test_lily_buff_is_renewed_in_time_and_suoming_buff_reaches_hsin(self):
        log = self.fight()
        gives = [t for t, who, _, intro, *_ in log if who == 'Lily' and intro]
        gaps = [b - a for a, b in zip(gives, gives[1:])]
        self.assertGreater(len(gaps), 5)
        self.assertLessEqual(max(gaps), 36, log)
        self.assertEqual({'Hsin'}, {to for _, who, to, intro, *_ in log if who == 'Suoming' and intro})


class KitTableTest(unittest.TestCase):
    def test_every_builtin_char_is_in_the_table(self):
        names = {info['cls'].__name__ for info in _char_dict_raw.values()} - {'Rover'}
        self.assertEqual(set(), names - set(kits.KITS))
        self.assertEqual(set(), set(kits.ROVER_FORMS.values()) - set(kits.KITS))

    def test_key_names_exist(self):
        for name, kit in kits.KITS.items():
            for key in kit.key:
                self.assertIn(key, {**kit.cds, **kit.inner}, name)

    def test_buff_times_already_in_code_match_the_table(self):
        for name, seconds in (('Lily', 30), ('Suoming', 8), ('Chisa', 20)):
            self.assertEqual(seconds, kits.KITS[name].outro[0].seconds)


if __name__ == '__main__':
    unittest.main()
