"""自动战斗: 出招途中按过暂停, 剩下的半截丢掉、接着打循环不重跑启动轴; 每个键各算各的间隔。

在 coco-ww 根目录跑:  python\\python.exe -X utf8 tests\\test_auto_combat_pause.py
"""
import os
import sys
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np

from ok.task.TaskExecutor import TaskExecutor
from src.char.BaseChar import BaseChar, CharPerformTimeout
from src.task.AutoCombatTask import AutoCombatTask


class Char(BaseChar):
    steps = ()
    finished = 0

    def do_perform(self):
        self.steps(self)
        self.finished += 1


def make_task():
    task = object.__new__(AutoCombatTask)
    executor = SimpleNamespace(paused=False, pause_start=100, debug=False, interaction=Mock(), reset_scene=Mock(),
                               nullable_frame=Mock(), next_frame=Mock(), sleep=Mock(),
                               method=SimpleNamespace(width=1920, height=1080))
    executor.blocked_by_pause = lambda: executor.paused
    task.__dict__.update(_executor=executor, scene=Mock(), config={'Use Liberation': True}, cds={}, freeze_durations=[],
                         _in_combat=True, _in_liberation=False, _result_seen=False, skip_combat_check=True,
                         last_click_time=0, perform_watch=None, _reset_combat_on_run=False, _ww_task_restarted_at=7,
                         next_monthly_card_start=0)
    for name in ('warm_up_char_features', 'check_team_changed', 'switch_healer', 'combat_end', 'stop_after_fight'):
        setattr(task, name, Mock())
    task.in_team = lambda: (True, 0, 3)
    return task, executor


@patch('src.task.AutoCombatTask.timer_precision', Mock())
@patch('ok.task.task.communicate', Mock())
class PauseTest(unittest.TestCase):
    def setUp(self):
        self.task, self.executor = make_task()
        self.keys = self.executor.interaction
        self.char = Char(self.task, 0)
        self.task.chars = [self.char, None, None]
        self.task.get_current_char = lambda: self.char

    def pause_and_resume(self, *_, **__):
        """框架的按键、等待在里面原地等, 回来时暂停已经解除, 只有 pause_start 变了。"""
        self.executor.pause_start += 10

    def fight(self, *performs):
        """每次 perform 做一段, 打完脱战。"""
        performs = list(performs)
        self.task.in_combat = lambda: bool(performs)
        self.char.steps = lambda char: performs.pop(0)(char)
        return self.task.run()

    def test_key_waiting_out_a_pause_is_dropped_and_the_loop_goes_on(self):
        def old(char):
            self.executor.reset_scene.side_effect = self.pause_and_resume
            self.task.send_key('r')

        def again(char):
            self.executor.reset_scene.side_effect = None
            self.task.send_key('1')

        self.assertTrue(self.fight(old, again))
        self.keys.send_key.assert_called_once_with('1', 0.02)
        self.assertEqual(self.char.finished, 1)
        # 还是同一个人、没记成重开过: 持宏队伍靠这两样决定要不要重跑启动轴
        self.assertIs(self.task.chars[0], self.char)
        self.assertEqual(self.task._ww_task_restarted_at, 7)

    def test_every_input_and_wait_stops(self):
        for action in (lambda t: t.click(10, 10), lambda t: t.send_key('e'), lambda t: t.send_key_down('e'),
                       lambda t: t.mouse_down(10, 10), lambda t: t.sleep(1), lambda t: t.next_frame()):
            self.setUp()

            def old(char):
                self.pause_and_resume()
                action(self.task)

            self.fight(old, lambda char: None)
            self.assertEqual(self.char.finished, 1)
            for name in ('click', 'send_key', 'send_key_down', 'mouse_down'):
                getattr(self.keys, name).assert_not_called()

    def test_wait_that_spans_a_pause_stops_afterwards(self):
        for name in ('sleep', 'next_frame'):
            self.setUp()

            def old(char):
                getattr(self.executor, name).side_effect = self.pause_and_resume
                self.task.sleep(1) if name == 'sleep' else self.task.next_frame()

            self.fight(old, lambda char: None)
            self.assertEqual(self.char.finished, 1)

    def test_only_keys_really_pressed_are_released(self):
        def old(char):
            self.task.send_key_down('W')
            self.task.mouse_down(10, 10)
            self.executor.reset_scene.side_effect = self.pause_and_resume
            self.task.send_key_down('e')  # 等暂停时取消的: 玩家自己可能正按着 E

        self.fight(old)
        self.keys.send_key_up.assert_called_once_with('w')
        self.keys.mouse_up.assert_called_once_with(key='left')
        self.assertFalse(self.task._held_inputs)

    def test_team_code_except_exception_cannot_swallow_it(self):
        def old(char):
            self.pause_and_resume()
            try:
                self.task.send_key('r')
            except Exception:
                self.task.send_key('2')

        self.fight(old)
        self.keys.send_key.assert_not_called()

    def test_animation_plays_out_before_the_action_is_dropped(self):
        hud = [False, False, True]
        self.task.in_team = lambda: (hud.pop(0) if len(hud) > 1 else hud[0], 0, 3)
        frames = []

        def old(char):
            self.task.in_liberation = True
            self.pause_and_resume()
            while True:
                self.task.next_frame()
                frames.append(1)

        self.fight(old)
        self.assertEqual(len(frames), 1)
        self.assertFalse(self.task.in_liberation)

    def test_inputs_outside_a_perform_or_from_other_threads_are_left_alone(self):
        self.pause_and_resume()
        self.task.send_key('1')

        def perform(char):
            self.pause_and_resume()
            other = threading.Thread(target=self.task.send_key, args=('2',))
            other.start()
            other.join()

        self.fight(perform)
        self.assertEqual([call.args[0] for call in self.keys.send_key.call_args_list], ['1', '2'])

    def test_pause_while_a_timed_out_perform_switches_away_is_just_waited_out(self):
        """上场超时后切人那几下不在出招里了, 没人接得住「暂停」: 照旧原地等恢复, 不抛。"""
        def switch():
            self.pause_and_resume()
            self.task.send_key('2')

        def old(char):
            raise CharPerformTimeout('too long')

        self.char.switch_next_char = switch
        self.fight(old, lambda char: None)
        self.keys.send_key.assert_called_once_with('2', 0.02)


@patch('src.task.AutoCombatTask.timer_precision', Mock())
@patch('ok.task.task.communicate', Mock())
@patch('ok.task.TaskExecutor.communicate', Mock())
class RealExecutorPauseTest(unittest.TestCase):
    """真的执行器、真的等。2027-01-01 实机: 一按 F9 当场停手, 原地等恢复时框架又查一遍战斗, 再抛一次没人接,
    执行线程死掉, 恢复以后人站着不动。"""

    def test_goes_on_after_resume(self):
        for name, action in (('当场停手', lambda task: task.next_frame()), ('按键里等完再停手', lambda task: task.send_key('r')),
                             ('等待里', lambda task: task.sleep(0.3))):
            with self.subTest(name):
                self.pause_during(action)

    def pause_during(self, action):
        task, _ = make_task()
        executor = object.__new__(TaskExecutor)
        frame = np.zeros((1080, 1920, 3), np.uint8)
        device = SimpleNamespace(
            interaction=Mock(), get_preferred_device=Mock(),
            capture_method=SimpleNamespace(get_frame=lambda busy_wait=0: frame, connected=lambda: True,
                                           width=1920, height=1080))
        executor.__dict__.update(
            device_manager=device, exit_event=threading.Event(), paused=False, pause_start=100, pause_end_time=0, debug_mode=False,
            current_job=None, current_task=task, _exclusive_owner=None, scene=None, _frame=frame, lock=threading.RLock(),
            _wake_condition=threading.Condition(), _wake_version=0, blur_overlay_processor=None, config={},
            thread=None)
        task.__dict__.update(_executor=executor, _enabled=True, _paused=False, skip_combat_check=False,
                             sleep_check_interval=0.05, last_sleep_check_time=0, in_sleep_check=False)
        task.load_chars = Mock()
        char = Char(task, 0)
        task.chars = [char, None, None]
        task.get_current_char = lambda *_, **__: char
        started, went_on, died = threading.Event(), threading.Event(), []

        def steps(char):
            if started.is_set():
                went_on.set()
                return
            started.set()
            while not executor.paused:  # 宏自己计时, 没在框架的等待里: 按下暂停以后才走到下一步
                time.sleep(0.005)
            action(task)

        char.steps = steps
        task.in_combat = lambda: not went_on.is_set()

        def run():
            try:
                task.run()
            except BaseException as error:
                died.append(error)

        executor.thread = threading.Thread(target=run, daemon=True)
        executor.thread.start()
        try:
            self.assertTrue(started.wait(2))
            time.sleep(0.1)
            executor.pause()
            time.sleep(0.4)
            self.assertFalse(went_on.is_set())
            executor.start()
            went_on.wait(3)
            executor.thread.join(2)
            self.assertEqual(died, [])
            self.assertTrue(went_on.is_set())
            device.interaction.send_key.assert_not_called()
        finally:
            executor.exit_event.set()


@patch('ok.task.task.communicate', Mock())
class KeyIntervalTest(unittest.TestCase):
    def setUp(self):
        self.task, self.executor = make_task()

    def test_each_key_and_the_mouse_have_their_own_interval(self):
        self.assertTrue(self.task.click(10, 10, interval=1))
        self.assertTrue(self.task.send_key('r', interval=1))
        self.assertFalse(self.task.send_key('R', interval=1))
        self.assertTrue(self.task.send_key(2, interval=1))
        self.assertFalse(self.task.click(10, 10, interval=1))

    def test_liberation_is_pressed_while_attacking_and_the_icon_lights_up(self):
        from tests.test_support_liberation import Clock
        clock = Clock()
        char = BaseChar(self.task, 0)
        start = clock.time()
        char.native_perform = lambda: True
        char.field_time = lambda: clock.time() - start
        char.liberation_available = char.has_cd = lambda *_: False
        char.liberation_charged = lambda: True
        char.get_liberation_key = lambda: 'r'
        self.executor.next_frame.side_effect = lambda: clock.sleep(0.03)
        with patch('src.char.BaseChar.time', clock), patch('src.task.AutoCombatTask.time', clock), \
                patch('ok.task.task.time', clock):
            char.cast_while_lighting_up(send_click=True)
        self.assertGreater(self.executor.interaction.send_key.call_count, 10)
        self.assertGreater(self.executor.interaction.click.call_count, 10)


if __name__ == '__main__':
    unittest.main()
