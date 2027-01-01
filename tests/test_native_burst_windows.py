"""内置安可、凌阳、炽霞、灯灯: 关键动作在该打的时候打 (2027-01-01 按 nanoka 技能原文和帧表改的)。

- 安可: 失序满的长按赶在大招结束前按下去, 大招外放只有一半不到的伤害
- 凌阳: 行狮没打完不因为协奏满就走
- 炽霞: 长按 E 打满 30 发; E 次数用光了长按没反应, 直接下场
- 灯灯: 回路满了才按 E 换灯
- 所有内置角色: 刚切上来、放声骸的时候按 R 会被吞, 图标还亮就接着按(自定义轴自己管重按, 不掺和)

在 coco-ww 根目录跑:  python\\python.exe -X utf8 tests\\test_native_burst_windows.py
"""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.char.BaseChar import CharType, SwitchPriority  # noqa: E402
from src.char.Chixia import Chixia  # noqa: E402
from src.char.Calcharo import Calcharo  # noqa: E402
from src.char.Danjin import Danjin  # noqa: E402
from src.char.Encore import Encore  # noqa: E402
from src.char.Lingyang import Lingyang  # noqa: E402
from src.char.Lumi import Lumi  # noqa: E402


class FakeTask:
    """时间只在取下一帧时往前走。"""
    now = 1000.0
    in_liberation = False

    def __init__(self):
        self.log = []

    def time(self):
        return self.now

    def next_frame(self):
        self.now += 0.03

    def click(self, *_, **__):
        return True

    def time_elapsed_accounting_for_freeze(self, start, intro_motion_freeze=False):
        return self.now - start if start > 0 else 10000


class Case(unittest.TestCase):
    def make(self, cls, **attrs):
        self.task = FakeTask()
        char = cls(self.task, 0, char_type=CharType.MAIN_DPS)
        nothing = lambda *_, **__: False
        for name in ('check_combat', 'wait_down', 'click_echo', 'click_liberation', 'liberation_available',
                     'is_con_full', 'is_mouse_forte_full', 'is_e_forte_full', 'send_resonance_key',
                     'resonance_available'):
            setattr(char, name, nothing)
        char.sleep = self.sleep
        char.continues_normal_attack = lambda seconds, **_: self.sleep(seconds)
        char.switch_next_char = lambda **_: self.task.log.append(('leave', self.task.now))
        for name, value in attrs.items():
            setattr(char, name, value)
        patcher = patch('time.time', self.task.time)
        patcher.start()
        self.addCleanup(patcher.stop)
        char.last_perform = char.last_switch_in_time = self.task.now
        return char

    def sleep(self, seconds, *_, **__):
        self.task.now += max(seconds, 0)

    def at(self, name):
        return [round(when - 1000, 1) for what, when in self.task.log if what == name]


class SwallowedLiberationTest(unittest.TestCase):
    """locked 秒内按 R 没用; dark 秒内图标是灭的(变身类声骸)。"""

    class Game(FakeTask):
        use_liberation = True

        def __init__(self, locked, dark=0.0):
            super().__init__()
            self.start, self.locked, self.dark, self.cast_at, self.pressed = self.now, locked, dark, None, False

        def in_team(self):
            return not (self.cast_at and self.now - self.cast_at < 2), 0, 3

        def lit(self):
            flicker = self.pressed and self.now - self.pressed < 0.1  # 按下去图标会灭一下
            return not self.cast_at and not flicker and not 0 < self.now - self.start < self.dark

        def send_key(self, key, **_):
            if key != 'r':
                return
            self.log.append(self.now - self.start)
            self.pressed = self.now
            if self.now - self.start >= self.locked:
                self.cast_at = self.cast_at or self.now

        def wait_until(self, condition, time_out=0, **_):
            start = self.now
            while self.now - start <= time_out:
                self.next_frame()
                if condition():
                    return True

        def stop_after_fight(self):
            pass

    def cast(self, char_class=Encore, echo=False, **game):
        game = self.Game(**game)
        char = char_class(game, 0, char_type=CharType.MAIN_DPS)
        char.liberation_available = game.lit
        char.has_cd = lambda _: False
        char.get_liberation_key = lambda: 'r'
        char.add_freeze_duration = lambda *_: None
        char.last_echo = game.now if echo else -1
        with patch('time.time', game.time):
            return char.click_liberation(), game

    def test_pressed_again_after_a_swallowed_press(self):
        done, game = self.cast(locked=0.6)
        self.assertTrue(done)
        self.assertGreater(len(game.log), 1)

    def test_waits_out_the_echo_animation(self):
        done, _ = self.cast(locked=2.5, dark=2.4, echo=True)
        self.assertTrue(done)

    def test_glare_on_a_burst_still_cooling_down_is_not_a_cast(self):
        # 大招在冷却, 图标被闪光晃亮一下: 不能当成放出来了(会白等收招, 还误以为增益开着)
        game = self.Game(locked=99)
        encore = Encore(game, 0, char_type=CharType.MAIN_DPS)
        encore.liberation_available = lambda: not game.log
        encore.has_cd = lambda _: True
        encore.get_liberation_key = lambda: 'r'
        with patch('time.time', game.time):
            self.assertFalse(encore.click_liberation())
        self.assertEqual(-1, encore.last_liberation)
        self.assertLess(game.now - game.start, 0.7)

    def lighting_up(self, white_at, ring=lambda _: True, cd=lambda _: False, char_class=Encore):
        """切上来 white_at 秒后图标才变白, 0.6 秒后按 R 就能放。"""
        game = self.Game(locked=0.6)
        char = char_class(game, 0, char_type=CharType.MAIN_DPS)
        since = lambda: game.now - game.start
        char.field_time = since
        char.liberation_available = lambda: since() > white_at and game.lit()
        char.liberation_charged = lambda: ring(since())
        char.has_cd = lambda _: cd(since())
        char.get_liberation_key = lambda: 'r'
        char.add_freeze_duration = lambda *_: None
        with patch('time.time', game.time):
            return char.click_liberation(), game

    def test_ready_burst_whose_icon_is_still_flashing(self):
        # 场下攒满能量的大招, 切上来 1 秒多图标才变白
        self.assertTrue(self.lighting_up(1.3)[0])

    def test_skill_bar_still_shows_the_last_character(self):
        # 头 0.3 秒是上一个人的技能栏: 圈没满、在冷却都不能信
        late = dict(ring=lambda t: t > 0.25, cd=lambda t: t < 0.25)
        self.assertTrue(self.lighting_up(1.3, **late)[0])

    def test_does_not_wait_for_a_burst_that_is_not_ready(self):
        for state in (dict(ring=lambda _: False), dict(cd=lambda _: True)):
            done, game = self.lighting_up(99, **state)
            self.assertFalse(done)
            self.assertLess(game.now - game.start, 0.8)

    def test_gives_up_when_it_never_comes_out(self):
        done, game = self.cast(locked=99)
        self.assertFalse(done)
        self.assertLess(game.now - game.start, 2.5)

    def test_team_axes_keep_their_own_retry(self):
        class TeamEncore(Encore):
            def do_perform(self):
                pass

        done, game = self.cast(TeamEncore, locked=0.6)
        self.assertFalse(done)
        self.assertEqual(1, len(game.log))


class DanjinEchoTest(Case):
    def test_echo_comes_after_the_skills_it_would_swallow(self):
        # 实机 3 局 3 次: 开头放声骸, 0.03 秒后按的 E 连段和大招全没出来
        danjin = self.make(Danjin, resonance_available=lambda: True, is_forte_full=lambda: False)
        log = self.task.log
        danjin.send_resonance_key = lambda *_, **__: log.append(('e', self.task.now))
        danjin.click_liberation = lambda **_: log.append(('r', self.task.now))
        danjin.click_echo = lambda **_: log.append(('q', self.task.now))
        danjin.do_perform()
        self.assertEqual(['e', 'e', 'e', 'e', 'r', 'q', 'leave'], [name for name, _ in log])


class CalcharoMercyTest(Case):
    def fight(self, swallowed=0.0, e_cd=0.0):
        """开打后 swallowed 秒里 E 按了没用(变身类声骸); 放出三段 E 回路才满。"""
        start, stages = 1000.0, []
        calcharo = self.make(Calcharo, liberation_available=lambda: True, has_cd=lambda _: False,
                             resonance_available=lambda: not e_cd,
                             is_mouse_forte_full=lambda: len(stages) >= 3 and not self.at('mercy'))
        self.task.get_cd = lambda _: e_cd

        def e(time_out=0, **_):
            if self.task.now - start < swallowed:
                self.sleep(time_out)
                return
            self.sleep(0.4)
            stages.append(self.task.now)

        def burst(**_):
            self.task.log.append(('r', self.task.now))
            return True

        calcharo.click_resonance = e
        calcharo.heavy_click_forte = lambda _: self.task.log.append(('mercy', self.task.now))
        calcharo.click_liberation = burst
        calcharo.do_perform()
        return [name for name, _ in self.task.log]

    def test_mercy_before_the_burst(self):
        self.assertEqual(['mercy', 'r', 'leave'], self.fight())

    def test_a_swallowed_press_does_not_count_as_a_stage(self):
        self.assertEqual(['mercy', 'r', 'leave'], self.fight(swallowed=1.3))

    def test_bursts_right_away_when_e_is_cooling_down(self):
        self.assertEqual(['r', 'leave'], self.fight(e_cd=8))
        self.assertLess(self.at('r')[0], 0.5)


class LingyangLionTest(Case):
    def fight(self, rage):
        soul = {'full': True}
        lingyang = self.make(Lingyang, is_con_full=lambda: True, is_mouse_forte_full=lambda: soul['full'])

        def heavy(_):
            soul['full'] = False
            self.sleep(0.5)
            return True

        lingyang.heavy_click_forte = heavy
        if rage:
            lingyang.last_liberation = self.task.now
        lingyang.do_perform()
        return self.at('leave')[0]

    def test_full_concerto_does_not_cut_the_lion_short(self):
        self.assertGreater(self.fight(rage=False), Lingyang.LION_TIME)
        self.assertGreater(self.fight(rage=True), Lingyang.RAGE_LION_TIME)

    def test_leaves_on_full_concerto_without_soul(self):
        lingyang = self.make(Lingyang, is_con_full=lambda: True)
        lingyang.do_perform()
        self.assertLess(self.at('leave')[0], 4)


class ChixiaMagazineTest(Case):
    def shoot(self, bullets, swallowed=0):
        """按住 E 0.6 秒后每 5 帧掉一发; swallowed: 前几次按下去没反应。返回 (按了几次, 剩几发)。"""
        state = {'down': None, 'left': bullets, 'presses': 0, 'from': bullets}
        chixia = self.make(Chixia, get_resonance_key=lambda: 'e')

        def down(_):
            state.update(down=self.task.now, presses=state['presses'] + 1)
            state['from'] = state['left']

        def read():
            if state['down'] and state['presses'] > swallowed:
                state['left'] = max(0, state['from'] - max(0, int((self.task.now - state['down'] - 0.6) * 12)))
            return state['left']

        self.task.send_key_down, self.task.send_key_up = down, lambda _: None
        chixia.read_bullets = read
        chixia.suppress(bullets)
        return state['presses'], state['left'], chixia

    def test_holds_until_thirty_bullets_are_gone(self):
        presses, left, chixia = self.shoot(70)
        self.assertEqual(1, presses)
        self.assertLessEqual(38, left)
        self.assertLessEqual(left, 40)
        self.assertGreater(chixia.last_burst, 0)

    def test_leaves_when_e_has_no_charges(self):
        # 滑铲和长按共用两次 E, 用光了按住也打不出来, 只会干站
        chixia = self.make(Chixia, read_bullets=lambda: 50, has_charge=lambda: False)
        self.task.get_cd = lambda _: 6.0
        held = []
        chixia.suppress = lambda bullets: held.append(bullets)
        chixia.do_perform()
        self.assertEqual([], held)
        self.assertLess(self.at('leave')[0], 0.5)
        self.assertEqual(SwitchPriority.NO, chixia.get_switch_priority(has_intro=True))  # 没转好别切她上来
        self.sleep(6)
        self.assertNotEqual(SwitchPriority.NO, chixia.get_switch_priority(has_intro=True))

    def test_lets_go_when_knocked_down(self):
        # 被怪打倒压制就断了, 弹数不再掉: 死按着只会干站
        state = {'left': 42}

        def read():
            state['left'] = max(30, 42 - max(0, int((self.task.now - 1000.6) * 12)))
            return state['left']

        chixia = self.make(Chixia, get_resonance_key=lambda: 'e', read_bullets=read)
        self.task.send_key_down = self.task.send_key_up = lambda _: None
        chixia.suppress(42)
        self.assertLess(self.task.now - 1000, 2.8)

    def test_presses_again_when_the_first_press_was_swallowed(self):
        presses, left, _ = self.shoot(70, swallowed=1)
        self.assertEqual(2, presses)
        self.assertLessEqual(left, 40)


class LumiLampTest(Case):
    def test_e_waits_for_a_full_red_lamp(self):
        # 红灯没攒满按 E 只是跳回黄灯, 光能白攒; 满了才按, 换到黄灯按住疾奔放强光
        lamp = {'full_at': 1003.0}

        def press(**_):
            self.task.log.append(('e', self.task.now))
            lamp['full_at'] = self.task.now + 2.5

        lumi = self.make(Lumi, lamp_full=lambda: self.task.now >= lamp['full_at'], send_resonance_key=press)
        self.task.key_config = {'Dodge Key': 'lshift'}
        self.task.send_key_down = lambda key: self.task.log.append((key, self.task.now))
        self.task.send_key_up = lambda _: None
        lumi.do_perform()
        presses = self.at('e')
        self.assertGreaterEqual(presses[0], 3)
        self.assertGreater(self.at('lshift')[0], presses[0])  # 疾跑键; 右键只闪一步
        self.assertGreaterEqual(presses[1] - presses[0], 2.5)

    def test_burst_that_lights_up_late_is_still_cast(self):
        # 刚切上来那一下大招图标还没显示全, 只在开头看一眼就会整次漏掉
        state = {'cast': False}

        def cast(**_):
            state['cast'] = True
            self.sleep(2)
            return True

        lumi = self.make(Lumi, lamp_full=lambda: False, click_liberation=cast,
                         liberation_available=lambda: self.task.now > 1000.5 and not state['cast'])
        lumi.do_perform()
        self.assertTrue(state['cast'])


if __name__ == '__main__':
    unittest.main()
