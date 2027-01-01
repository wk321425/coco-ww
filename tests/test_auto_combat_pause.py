"""自动战斗: 出招途中按 F9 暂停, 恢复后从断开的地方接着打, 不从头来; 每个键各算各的间隔。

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
from src.char.BaseChar import BaseChar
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
@patch('ok.task.TaskExecutor.communicate', Mock())
class PauseTest(unittest.TestCase):
    """真的执行器、真的等。宏: 按 1, 做一步 (途中暂停), 按 2。"""

    def setUp(self):
        self.task, _ = make_task()
        self.executor = executor = object.__new__(TaskExecutor)
        frame = np.zeros((1080, 1920, 3), np.uint8)
        self.keys = Mock()
        device = SimpleNamespace(
            interaction=self.keys, get_preferred_device=Mock(), supported_ratio=None,
            capture_method=SimpleNamespace(get_frame=lambda busy_wait=0: frame, connected=lambda: True,
                                           width=1920, height=1080))
        executor.__dict__.update(
            device_manager=device, exit_event=threading.Event(), paused=False, pause_start=100, pause_end_time=0,
            paused_seconds=0.0, debug_mode=False, current_job=None, current_task=self.task, _exclusive_owner=None,
            scene=None, _frame=frame, lock=threading.RLock(), _wake_condition=threading.Condition(), _wake_version=0,
            blur_overlay_processor=None, config={}, thread=None)
        self.task.__dict__.update(_executor=executor, _enabled=True, _paused=False, skip_combat_check=False,
                                  sleep_check_interval=0.05, last_sleep_check_time=0, in_sleep_check=False)
        self.char = Char(self.task, 0)
        self.task.chars = [self.char, None, None]
        self.task.get_current_char = lambda *_, **__: self.char
        self.task.in_combat = lambda: not self.char.finished

    def pressed(self):
        return [call.args[0] for call in self.keys.send_key.call_args_list]

    def pause_during(self, action, before_pause=None, stopped=0.3):
        """宏走到 action 前 (或进去 before_pause 秒后) 暂停 stopped 秒。"""
        ready, died, performs = threading.Event(), [], []

        def steps(char):
            performs.append(1)
            self.task.send_key('1')
            ready.set()
            if before_pause is None:
                while not self.executor.paused:  # 宏自己计时, 按下暂停以后才走到下一步
                    time.sleep(0.002)
            action(char)
            self.task.send_key('2')

        self.char.steps = steps

        def run():
            try:
                self.task.run()
            except BaseException as error:
                died.append(error)

        self.executor.thread = threading.Thread(target=run, daemon=True)
        self.executor.thread.start()
        try:
            self.assertTrue(ready.wait(2))
            time.sleep(before_pause or 0)
            self.executor.pause()
            time.sleep(stopped)
            during = self.pressed()
            self.executor.start()
            self.executor.thread.join(3)
            self.assertFalse(self.executor.thread.is_alive(), '恢复以后没接着打')
        finally:
            self.executor.exit_event.set()
        self.assertEqual(died, [])
        self.assertEqual(during, ['1'], '暂停期间不能按键')
        self.assertEqual(len(performs), 1, '不从头来')
        self.assertEqual(self.char.finished, 1)
        # 没记成重开过: 持宏队伍靠它决定要不要重跑启动轴
        self.assertEqual(self.task._ww_task_restarted_at, 7)

    def test_goes_on_from_where_it_stopped(self):
        for name, action, keys in (('按键', lambda char: self.task.send_key('r'), ['1', 'r', '2']),
                                   ('换帧', lambda char: self.task.next_frame(), ['1', '2']),
                                   ('框架的等待', lambda char: self.task.sleep(0.2), ['1', '2']),
                                   ('宏的等待', lambda char: char.precise_wait(0.1), ['1', '2'])):
            for before_pause in (None, 0.03) if name.endswith('等待') else (None,):
                with self.subTest(name, before_pause=before_pause):
                    self.setUp()
                    self.pause_during(action, before_pause)
                    self.assertEqual(self.pressed(), keys)

    def test_hold_is_let_go_while_paused_and_pressed_again(self):
        def hold(char):
            self.task.mouse_down(10, 10)
            char.precise_wait(0.1)
            self.task.mouse_up()

        self.pause_during(hold, before_pause=0.03)
        calls = [name for name, _, _ in self.keys.mock_calls if name.startswith('mouse')]
        self.assertEqual(calls, ['mouse_down', 'mouse_up', 'mouse_down', 'mouse_up'])
        self.assertFalse(self.task._held_inputs)

    def test_long_pause_is_not_a_hard_timeout(self):
        self.char.native_perform = lambda: True
        self.char.perform_hard_timeout = lambda: 1.5
        self.pause_during(lambda char: self.task.sleep(0.06), stopped=1.6)
        self.assertEqual(self.pressed(), ['1', '2'])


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
