"""莉莉要等终章打完再开大招; 釉瑚大招里要按键选古物 (2027-01-01)。

莉莉: 每按一次 E 换一种重击, 以前只认梦之魇影(花), 梦之童话(水晶)按 2 秒就松手去开大招, 终章没出, 斑白眠梦没了。
釉瑚: 大招 ~3 秒后定住等按 WASD, 不按要多等 ~3.5 秒, 贴着「大招打死了怪」的 7 秒上限。
釉瑚: 大招完起身时点的普攻会被吞, 只点一下就空站着, 要点到图案真扔出去。

在 coco-ww 根目录跑:  python\\python.exe -X utf8 tests\\test_lily_youhu_liberation.py
"""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from config import config  # noqa: E402
from ok.feature.FeatureSet import FeatureSet  # noqa: E402
from src.Labels import Labels  # noqa: E402
from src.char.BaseChar import CharType  # noqa: E402
from src.char.Lily import Lily  # noqa: E402
from src.char.Youhu import Youhu  # noqa: E402
from src.task.process_feature import process_feature  # noqa: E402

STEP = 0.03


class LeftCombat(Exception):
    pass


class Game:
    """假的时钟 + 莉莉的重击位。每等一帧走 STEP 秒。"""

    def __init__(self, form='tale', swallow=0, channel=4.0):
        self.now = 1000.0
        self.form, self.swallow, self.channel = form, swallow, channel
        self.full, self.held_at, self.fired_at = True, None, None
        self.log = []
        self.use_liberation = True
        self.in_liberation = False

    def time(self):
        return self.now

    def tick(self):
        self.now += STEP
        if self.held_at and self.full and self.now - self.held_at >= 0.65 and not self.swallow:
            self.full, self.start = False, self.now
        if not self.full and self.fired_at is None and self.now - self.start >= self.channel:
            self.fired_at = self.now
            self.log.append('finisher')

    def mouse_down(self, **_):
        self.held_at = self.now
        self.log.append('down')

    def mouse_up(self, **_):
        self.held_at = None
        self.swallow = max(0, self.swallow - 1)
        self.log.append('up')

    def find_mouse_forte(self):
        return self.full

    def find_one(self, label, **_):
        shown = {'tale': Labels.lily_heavy_tale, 'nightmare': Labels.lily_heavy}.get(self.form)
        return self.fired_at is None and label == shown

    def wait_until(self, condition, time_out=0, pre_action=None, settle_time=0, **_):
        start, settled = self.now, None
        while self.now - start <= time_out:
            self.tick()
            if not condition():
                settled = None
            elif self.now - (settled := settled or self.now) >= settle_time:
                return True
        return None


class LilyHeavyTest(unittest.TestCase):
    def cast(self, **game):
        game = Game(**game)
        lily = Lily(game, 0, char_type=CharType.HEALER)
        lily.check_combat = lambda: None
        lily.sleep = lambda sec, **_: None
        lily.build_forte = lambda: game.full
        with patch('src.char.Lily.time.time', game.time):
            return lily.finish_heavy(), game.log

    def test_both_forms_hold_until_the_finisher(self):
        for form in ('tale', 'nightmare'):
            with self.subTest(form=form):
                self.assertEqual((True, ['down', 'finisher', 'up']), self.cast(form=form))

    def test_unknown_icon_still_holds_until_the_finisher(self):
        self.assertEqual((True, ['down', 'finisher', 'up']), self.cast(form='unknown'))

    def test_liberation_follows_the_nightmare_finisher_before_the_extra_normal(self):
        # 2027-01-01 实机: 花的终章松手后 0.5 秒就冒出一下普攻, 等 0.7 秒才开大招会夹进去
        waits = {}
        for form in ('tale', 'nightmare'):
            game = Game(form=form)
            lily = Lily(game, 0, char_type=CharType.HEALER)
            lily.check_combat = lambda: None
            lily.sleep = lambda sec, _form=form, **_: waits.setdefault(_form, sec)
            with patch('src.char.Lily.time.time', game.time):
                self.assertTrue(lily.perform_heavy())
        self.assertLess(waits['nightmare'], 0.4)
        self.assertEqual(0.7, waits['tale'])

    def test_swallowed_press_is_tried_again(self):
        self.assertEqual((True, ['down', 'up', 'down', 'finisher', 'up']), self.cast(swallow=1))


class IconTest(unittest.TestCase):
    """实机截的重击位图标(1280x720, 只有图标那一小块)。"""

    @classmethod
    def setUpClass(cls):
        opts = config['template_matching']
        cls.features = FeatureSet(False, 'assets/coco_annotations.json', opts['default_horizontal_variance'],
                                  opts['default_vertical_variance'], opts['default_threshold'],
                                  feature_processor=process_feature, hcenter_features=opts['hcenter_features'],
                                  vcenter_features=opts['vcenter_features'], template_folder=opts['template_folder'])

    def frame(self, name):
        frame = np.zeros((720, 1280, 3), np.uint8)
        frame[610:680, 920:990] = cv2.imread(str(ROOT / f'tests/images/{name}_1280x720_920_610.png'))
        return frame

    def test_youhu_empty_hand(self):
        def empty(name):
            return bool(self.features.find_one_feature(self.frame(f'youhu_antique/{name}'), 'youhu_no_antique',
                                                       threshold=0.7))
        self.assertTrue(empty('none'))
        self.assertTrue(empty('none_bright'))
        for name in ('ruyi', 'mask', 'ding', 'bell'):
            with self.subTest(name=name):
                self.assertFalse(empty(name))

    def forms(self, name):
        frame = self.frame(f'lily_heavy/{name}')
        return (bool(self.features.find_one_feature(frame, 'lily_heavy', threshold=0.8)),
                bool(self.features.find_one_feature(frame, 'lily_heavy_tale', threshold=0.7)))

    def test_each_form_has_its_own_icon(self):
        self.assertEqual((True, False), self.forms('nightmare'))
        self.assertEqual((False, True), self.forms('tale'))
        self.assertEqual((False, True), self.forms('tale_white'))  # 引导开头闪白的那一下
        self.assertEqual((False, False), self.forms('after'))


class YouhuGame:
    """大招: 放出 3.2 秒后等按键, 按了 0.6 秒后队伍 HUD 回来, 不按再等 3.5 秒。"""
    use_liberation = True
    in_liberation = False

    def __init__(self):
        self.now, self.cast_at, self.back_at, self.keys = 1000.0, None, None, []

    def time(self):
        return self.now

    def time_elapsed_accounting_for_freeze(self, start, _=False):
        return self.now - start

    def next_frame(self):
        self.now += STEP
        if self.cast_at and self.back_at is None and self.now - self.cast_at >= 6.7:
            self.back_at = self.now + 0.6

    def in_team(self):
        return self.cast_at is None or (self.back_at is not None and self.now >= self.back_at), 0, 3

    def send_key(self, key, **_):
        self.keys.append(key)
        if key == 'r':
            self.cast_at = self.cast_at or self.now
        elif key == 'w' and self.back_at is None and self.now - self.cast_at >= 3.2:
            self.back_at = self.now + 0.6

    def wait_until(self, condition, time_out=0, **_):
        start = self.now
        while self.now - start <= time_out:
            self.next_frame()
            if condition():
                return True

    def stop_after_fight(self):
        pass

    def raise_not_in_combat(self, message):
        raise LeftCombat(message)


class YouhuLiberationTest(unittest.TestCase):
    def cast(self, **kwargs):
        game = YouhuGame()
        youhu = Youhu(game, 0, char_type=CharType.HEALER)
        youhu.liberation_available = lambda: game.cast_at is None
        youhu.get_liberation_key = lambda: 'r'
        youhu.add_freeze_duration = lambda *_: None
        with patch('src.char.BaseChar.time.time', game.time):
            return youhu.click_liberation(**kwargs), game

    def test_picks_an_antique_instead_of_waiting_it_out(self):
        done, game = self.cast(animation_key=Youhu.LIBERATION_PICK_KEY)
        self.assertTrue(done)
        self.assertLess(game.now - game.cast_at, 4.2)

    def test_other_characters_never_get_the_key(self):
        with self.assertRaises(LeftCombat):  # 没人按: 7 秒上限先到, 被当成打完了
            self.cast()

    def test_rotation_passes_the_key(self):
        game = YouhuGame()
        youhu = Youhu(game, 0, char_type=CharType.HEALER)
        seen = []
        for name in ('wait_down', 'throw', 'click_echo', 'switch_next_char', 'hold_mouse', 'sleep', 'heavy_attack'):
            setattr(youhu, name, lambda *_, **__: None)
        youhu.resonance_available = lambda: False
        youhu.is_con_full = lambda: True
        youhu.click_liberation = lambda **kwargs: seen.append(kwargs)
        youhu.do_perform()
        self.assertEqual([{'animation_key': 'w'}], seen)

    def throw(self, appear=0.0, dead=0.0, wait=0.0):
        """图案 appear 秒后到手, dead 秒内点的都被吞, 点中 0.15 秒后扔出去。返回 (扔没扔, 点了几下, 用时)。"""
        game, start, state = YouhuGame(), 1000.0, {'clicks': 0, 'hit': None}
        thrown = lambda: state['hit'] is not None and game.now - state['hit'] >= 0.15
        youhu = Youhu(game, 0, char_type=CharType.HEALER)
        youhu.has_antique = lambda: game.now - start >= appear and not thrown()
        youhu.check_combat = lambda: None

        def click(**_):
            state['clicks'] += 1
            if state['hit'] is None and game.now - start >= max(appear, dead):
                state['hit'] = game.now

        def sleep(sec, **_):
            game.now += sec

        def wait_until(condition, time_out=0, post_action=None, **_):
            begin = game.now
            while game.now - begin <= time_out:
                game.next_frame()
                if condition():
                    return True
                if post_action:
                    post_action()

        youhu.click, youhu.sleep, game.wait_until = click, sleep, wait_until
        youhu.throw(wait=wait)
        return thrown(), state['clicks'], game.now - start

    def test_throw_keeps_clicking_through_the_get_up(self):
        thrown, clicks, used = self.throw(dead=0.5, wait=0.5)
        self.assertTrue(thrown)
        self.assertGreater(clicks, 1)
        self.assertLess(used, 1.1)

    def test_throw_waits_for_the_antique(self):
        self.assertTrue(self.throw(appear=0.4, wait=0.6)[0])

    def test_empty_hand_does_not_click(self):
        self.assertEqual(0, self.throw(appear=99)[1])


if __name__ == '__main__':
    unittest.main()
