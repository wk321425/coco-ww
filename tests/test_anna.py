"""安娜(src/char/Anna.py): 按队友定打主C还是辅助, 两种打法普攻那一段的按法, 共鸣模态和头像模板。

时间都是 2026-12-22 试用关按游戏日志量的: 荆牢出手后 1.87 秒出第 3 段; 第 3 段出手后 0.8 秒左右点普攻接第 4 段,
1.0~2.0 秒点是终幕。

在 coco-ww 根目录跑:  python\\python.exe -X utf8 tests\\test_anna.py
"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.char import Anna as anna_module  # noqa: E402
from src.char import BaseChar as base_module  # noqa: E402
from src.char.Anna import Anna  # noqa: E402
from src.char.BaseChar import CharType  # noqa: E402
from src.char.CharFactory import char_dict  # noqa: E402
from src.endgame.characters import team_modes  # noqa: E402

FRAME = 1 / 60
A3 = 1.87  # 荆牢出手到第 3 段出手


class Clock:
    def __init__(self):
        self.t = 1000.0

    def time(self):
        return self.t


class FakeTask:
    """假游戏: 荆牢在 0 秒出手, 记左键按下/松开的时刻; moon_at 秒后血狂满。"""

    def __init__(self, clock, moon_at=99.0):
        self.clock, self.t0, self.moon_at = clock, clock.t, moon_at
        self.chars = []
        self.mouse = []
        self.moon_cast = False
        self.char_config = {}

    def now(self):
        return self.clock.t - self.t0

    def next_frame(self):
        self.clock.t += FRAME

    def sleep(self, seconds):
        self.clock.t += max(0.0, seconds)

    def check_combat(self):
        pass

    def mouse_down(self):
        self.mouse.append(('down', self.now()))

    def mouse_up(self):
        self.mouse.append(('up', self.now()))

    def find_one(self, name, threshold=0):
        return name == 'anna_moon' and self.now() >= self.moon_at and not self.moon_cast

    def has_cd(self, box, index=None):
        return True

    def get_cd(self, box, index=None):
        return 12 - self.now()

    def send_key(self, key, **kwargs):
        if self.now() >= self.moon_at:
            self.moon_cast = True

    def get_resonance_key(self):
        return 'e'

    def get_current_con(self):
        return 1

    def add_freeze_duration(self, *args):
        pass

    def wait_until(self, condition, time_out=0, pre_action=None, **kwargs):
        end = self.clock.t + time_out
        while self.clock.t < end:
            if condition():
                return True
            self.next_frame()
        return False


def team(*names):
    """按框架登记的定位建一队, 返回里面的安娜。"""
    task = SimpleNamespace(chars=[], char_config={})
    infos = {info['cls'].__name__: info for info in char_dict.values()}
    for index, name in enumerate(names):
        info = infos[name]
        task.chars.append(info['cls'](task, index, char_name=info['canonical_name'], char_type=info['char_type'],
                                      buff_time=info['buff_time']))
    return next(char for char in task.chars if isinstance(char, Anna))


class AnnaRoleTest(unittest.TestCase):
    def test_support_when_someone_else_is_the_main_dps(self):
        for names in (('Aemeath', 'Anna', 'Mornye'), ('Suoming', 'Anna', 'Mornye'), ('Camellya', 'Anna', 'ShoreKeeper')):
            with self.subTest(names=names):
                anna = team(*names)
                self.assertFalse(anna.is_dps_team())
                self.assertEqual(CharType.SUB_DPS, anna.char_type)

    def test_main_dps_when_nobody_else_is(self):
        for names in (('Anna', 'Lupa', 'Mornye'), ('Anna', 'Sanhua', 'ShoreKeeper')):
            with self.subTest(names=names):
                anna = team(*names)
                self.assertTrue(anna.is_dps_team())
                self.assertEqual(CharType.MAIN_DPS, anna.char_type)

    def test_support_until_the_team_is_known(self):
        self.assertEqual(CharType.SUB_DPS, Anna(None, 0, char_type=CharType.SUB_DPS).char_type)

    def test_resonance_mode_follows_the_team(self):
        for names, mode in ((('Suoming', 'Anna', 'Mornye'), '恒谐'), (('Camellya', 'Anna', 'ShoreKeeper'), '恒谐'),
                            (('Aemeath', 'Anna', 'Mornye'), '震谐'), (('Anna', 'Lupa', 'Mornye'), '震谐'),
                            (('Anna', 'Sanhua', 'ShoreKeeper'), None)):
            with self.subTest(names=names):
                self.assertEqual(mode, team_modes(names).get('Anna'))


class AnnaStringTest(unittest.TestCase):
    def fight(self, dps, moon_at):
        clock = Clock()
        task = FakeTask(clock, moon_at)
        with patch.object(anna_module, 'time', clock), patch.object(base_module, 'time', clock):
            anna = Anna(task, 0, char_type=CharType.SUB_DPS)
            anna.click_echo = lambda **kwargs: self.assertEqual({'time_out': 0}, kwargs)  # 不许原地等
            anna.perform_in_form(dps, 12)
        self.assertTrue(task.moon_cast)
        self.assertEqual('up', task.mouse[-1][0])
        return task.mouse

    def test_main_dps_lets_go_in_the_third_hit_and_taps_the_finale(self):
        (_, down), (_, up), (_, tap), (_, tap_up) = self.fight(True, moon_at=4.7)
        self.assertLess(down, 0.5)
        self.assertTrue(A3 < up < A3 + 0.55, up)  # 太晚松会接成第 4 段
        self.assertTrue(A3 + 1.0 < tap < tap_up < A3 + 2.0, tap)

    def test_support_holds_until_the_fourth_hit_spent_the_thirst(self):
        # 血狂早就满了也要等第 4 段把嗜血换出去
        (_, down), (_, up) = self.fight(False, moon_at=2.0)
        self.assertLess(down, 0.5)
        self.assertGreater(up, A3 + 1.46)
        # 第 4 段打完血狂还没满, 接着打到满
        self.assertGreater(self.fight(False, moon_at=5.0)[-1][1], 5.0)


class CageTask(FakeTask):
    """按了 E 才出荆牢: 上一个冷却还剩 left 秒; 荆牢出手 0.3 秒后全场时停 stop 秒, 冷却跟着停。"""

    def __init__(self, clock, left=0.0, stop=0.0, moon_at=99.0):
        super().__init__(clock, moon_at)
        self.left, self.stop, self.cages = left, stop, []

    def stopped(self):
        return min(max(0.0, self.now() - self.cages[-1] - 0.3), self.stop) if self.cages else 0.0

    def get_cd(self, box, index=None):
        if self.cages:
            return max(0.0, 12 - (self.now() - self.cages[-1] - self.stopped()))
        return max(0.0, self.left - self.now())

    def send_key(self, key, **kwargs):
        if self.now() >= self.moon_at:
            self.moon_cast = True
        elif self.get_cd('resonance') <= 0:
            self.cages.append(self.now())


class AnnaIdleTest(unittest.TestCase):
    """2027-01-01 实机: 荆牢冷却剩 0.38 秒被当成放过了; 荆牢后撞上 2.4 秒时停, 终幕点空站了 2 秒; 终幕打完又多等 0.5 秒。"""

    def run_string(self, **state):
        clock = Clock()
        task = CageTask(clock, **state)
        with patch.object(anna_module, 'time', clock), patch.object(base_module, 'time', clock):
            anna = Anna(task, 0, char_type=CharType.SUB_DPS)
            anna.finale_string(anna.cast_cage())
        (_, down), (_, up), (_, tap), (_, tap_up) = task.mouse
        return task, up - task.cages[0], tap - task.cages[0], task.now() - tap_up

    def test_cage_that_is_almost_ready_is_waited_for(self):
        task, up, tap, _ = self.run_string(left=0.38)
        self.assertLess(task.cages[0], 0.6)
        self.assertTrue(A3 < up < A3 + 0.55, up)
        self.assertTrue(A3 + 1.0 < tap < A3 + 2.0, tap)

    def test_time_stop_pushes_the_finale_back(self):
        _, up, tap, _ = self.run_string(stop=2.4)
        self.assertTrue(A3 + 2.4 < up < A3 + 2.4 + 0.55, up)
        self.assertTrue(A3 + 2.4 + 1.0 < tap < A3 + 2.4 + 2.0, tap)

    def test_does_not_stand_around_after_the_finale(self):
        self.assertLess(self.run_string()[3], 1.8)

    def test_one_misread_cooldown_is_not_a_time_stop(self):
        clock = Clock()
        task = CageTask(clock)
        task.cages.append(0.0)
        with patch.object(anna_module, 'time', clock):
            anna = Anna(task, 0, char_type=CharType.SUB_DPS)
            true_cd, frozen = task.get_cd, anna.freeze_meter()
            task.get_cd = lambda box: 11.9 if 1.5 < task.now() < 1.6 else true_cd(box)
            while task.now() < 3:
                task.next_frame()
                self.assertEqual(0.0, frozen())


class AnnaEchoTest(unittest.TestCase):
    def perform(self, **state):
        anna = Anna(SimpleNamespace(chars=[], char_config={}), 0, char_type=CharType.SUB_DPS)
        calls = []
        stubs = {'wait_intro_form': None, 'fill_desire': True, 'enter_form': True, 'click_liberation': True,
                 'click_resonance': None, 'continues_normal_attack': None, 'perform_in_form': None, 'f_break': None,
                 'is_first_engage': False, 'support_waiting': False, 'in_form': False, 'is_dps_team': False, **state}
        for name, value in stubs.items():
            setattr(anna, name, lambda *args, _name=name, _value=value, **kwargs: (calls.append(_name), _value)[1])
        anna.click_echo = lambda **kwargs: calls.append('echo')
        anna.switch_next_char = lambda *args, **kwargs: calls.append('switch')
        return anna, calls

    def test_echo_is_tried_right_before_every_switch(self):
        # 变奏整套 / 开局短手 / 没协奏切回来还在赤月魅影 / 欲壑没攒满
        for intro, state in ((True, {}), (False, {'is_first_engage': True, 'support_waiting': True}),
                             (False, {'in_form': True}), (True, {'fill_desire': False})):
            with self.subTest(intro=intro, state=state):
                anna, calls = self.perform(**state)
                anna.has_intro = intro
                anna.do_perform()
                self.assertEqual(['echo', 'switch'], calls[-2:])
                self.assertEqual(1, calls.count('switch'))

    def test_intro_that_never_happened_does_not_refill_desire(self):
        # 2026-12-22 实机: 以为有变奏、其实是平切, 人还在赤月魅影, 攒欲壑白按 11 秒
        anna, calls = self.perform(in_form=True)
        anna.has_intro = True
        anna.do_perform()
        self.assertIn('perform_in_form', calls)
        self.assertNotIn('fill_desire', calls)

    def test_form_icon_drawn_late_after_a_plain_switch(self):
        # 2027-01-01 实机: 平切上来第一眼镰刀图标还没画出来, 变着身攒欲壑白打了 9 秒
        anna, calls = self.perform()
        del anna.fill_desire
        looks = iter([False, False])
        anna.in_form = lambda: next(looks, True)
        anna.ember_ready = lambda: False
        anna.resonance_available = lambda: False
        anna.check_combat = lambda: None
        anna.task.click = lambda **kwargs: None
        frames = []
        anna.task.next_frame = lambda: frames.append(1)
        anna.do_perform()
        self.assertLess(len(frames), 3)
        self.assertIn('perform_in_form', calls)
        self.assertNotIn('click_liberation', calls)
        self.assertEqual(['echo', 'switch'], calls[-2:])

    def test_echo_goes_out_before_liberation_when_it_is_ready(self):
        anna, calls = self.perform()
        anna.has_intro = True
        anna.do_perform()
        self.assertLess(calls.index('echo'), calls.index('click_liberation'))


class AnnaTemplateTest(unittest.TestCase):
    def test_templates_are_shipped_and_named(self):
        from src.Labels import Labels
        shipped = {path.stem.rsplit('_', 3)[0] for path in (ROOT / 'assets' / 'templates').glob('*anna_*.png')}
        self.assertEqual({'char_anna', 'anna_ember', 'anna_moon', 'anna_scythe'}, shipped)
        for name in shipped:
            self.assertEqual(name, Labels[name].value)


if __name__ == '__main__':
    unittest.main()
