"""BaseChar.precise_wait: 宏用的精确等待, 不插框架的战斗判定, 停止马上生效, 暂停时松键原地等, 恢复后接着打。

在 coco-ww 根目录跑:  python\\python.exe -X utf8 tests\\test_precise_wait.py
"""
import os
import sys
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ok import FinishedException, TaskDisabledException
from src.char.BaseChar import BaseChar


class FakeInteraction:
    def __init__(self):
        self.capturable = True

    def should_capture(self):
        return self.capturable


class FakeExecutor:
    def __init__(self):
        self.exit_event = threading.Event()
        self.debug_mode = False
        self.paused = False
        self.current_task = None
        self.interaction = FakeInteraction()
        self.disabled = False
        self.next_frames = 0
        self.framework_sleeps = 0

    def blocked_by_pause(self):
        return self.paused and not self.debug_mode

    def check_enabled(self, check_pause=True):
        if check_pause:
            raise AssertionError('精确等待里不能原地等暂停')
        if self.disabled:
            raise TaskDisabledException()

    def sleep(self, timeout):
        self.framework_sleeps += 1

    def next_frame(self):
        self.next_frames += 1

    def pause(self):
        self.paused = True

    def resume(self):
        self.paused = False


class FakeTask:
    def __init__(self):
        self.executor = FakeExecutor()
        self.executor.current_task = self
        self.paused = False
        self.in_liberation = True
        self.perform_watch = None
        self.released = 0
        self.release_waits = []
        self.resumed = []

    def release_held_inputs(self, wait_pause=True):
        self.released += 1
        self.release_waits.append(wait_pause)
        return [('mouse', 'left')]

    def resume_held_inputs(self, held, seconds):
        self.resumed.append((held, seconds))


class MacroChar(BaseChar):
    """do_perform 依次跑 steps 里的每一步, 每步拿到自己。"""

    def __init__(self, task, steps=()):
        super().__init__(task, 0, char_name='macro')
        self.steps = list(steps)
        self.finished = False

    def do_perform(self):
        for step in self.steps:
            step(self)
        self.finished = True


def later(seconds, action):
    timer = threading.Timer(seconds, action)
    timer.daemon = True
    timer.start()
    return timer


class PreciseWaitTest(unittest.TestCase):
    def setUp(self):
        self.task = FakeTask()
        self.executor = self.task.executor
        self.char = MacroChar(self.task)

    def test_waits_without_framework_sleep(self):
        start = time.perf_counter()
        self.char.precise_wait(0.03)
        elapsed = time.perf_counter() - start
        self.assertGreaterEqual(elapsed, 0.03)
        self.assertLess(elapsed, 0.03 + 0.1)
        self.assertEqual(self.executor.framework_sleeps, 0, '不能走框架的 sleep (会插战斗判定)')

    def test_zero_or_negative_still_checks_stop(self):
        self.char.precise_wait(-1)
        self.executor.disabled = True
        with self.assertRaises(TaskDisabledException):
            self.char.precise_wait(0)

    def test_stop_takes_effect_within_a_slice(self):
        later(0.02, lambda: setattr(self.executor, 'disabled', True))
        start = time.perf_counter()
        with self.assertRaises(TaskDisabledException):
            self.char.precise_wait(2)
        self.assertLess(time.perf_counter() - start, 0.5)

    def test_team_codes_can_release_without_waiting_for_the_pause(self):
        """工坊里的月琳莫、秧千穗被打断时调 release_inputs(wait_pause=False), 参数去掉过一次, 一调就报错。"""
        self.char.release_inputs()
        self.char.release_inputs(wait_pause=False)
        self.assertEqual(self.task.release_waits, [True, False])
        self.assertFalse(self.task.in_liberation)

    def test_app_exit_raises_finished(self):
        self.executor.exit_event.set()
        with self.assertRaises(FinishedException):
            self.char.precise_wait(1)

    def run_paused(self, pause, resume, sec=0.1, stopped=0.2):
        """宏等 sec 秒, 等到一半停 stopped 秒再恢复。返回一共花了多久。"""
        reached = []
        begun = []

        def wait(char):
            later(sec / 2, lambda: (pause(), later(stopped, resume)))
            begun.append(time.perf_counter())
            char.precise_wait(sec)

        self.char.steps = [lambda c: reached.append('前'), wait, lambda c: reached.append('后')]
        self.char.perform()
        self.assertEqual(reached, ['前', '后'], '要从断开的地方接着, 不从头来')
        self.assertTrue(self.char.finished)
        return time.perf_counter() - begun[0]

    def check_resumed(self, elapsed, sec=0.1, stopped=0.2):
        self.assertGreaterEqual(elapsed, sec + stopped - 0.03, '停掉的时间不算, 剩下的还要等完')
        self.assertLess(elapsed, sec + stopped + 0.3)
        self.assertEqual(self.task.release_waits, [False], '暂停中要马上松键, 不能等到解除暂停')
        (held, seconds), = self.task.resumed
        self.assertEqual(held, [('mouse', 'left')], '松开的键恢复后要按回去')
        self.assertAlmostEqual(seconds, stopped, delta=0.1)
        self.assertTrue(self.task.in_liberation, '大招演出中暂停: 演出的标记不能动')

    def test_pause_goes_on_from_where_it_stopped(self):
        self.check_resumed(self.run_paused(self.executor.pause, self.executor.resume))

    def test_game_not_in_foreground_counts_as_pause(self):
        show = lambda on: lambda: setattr(self.executor.interaction, 'capturable', on)
        self.check_resumed(self.run_paused(show(False), show(True)))

    def test_task_level_pause_counts(self):
        flag = lambda on: lambda: setattr(self.task, 'paused', on)
        self.check_resumed(self.run_paused(flag(True), flag(False)))

    def test_stop_while_paused(self):
        self.executor.paused = True
        later(0.05, lambda: setattr(self.executor, 'disabled', True))
        self.char.steps = [lambda c: c.precise_wait(1)]
        with self.assertRaises(TaskDisabledException):
            self.char.perform()
        self.assertEqual(self.task.resumed, [], '停了就别再把键按回去')

    def test_debug_mode_ignores_pause(self):
        self.executor.debug_mode = True
        self.executor.paused = True
        self.char.steps = [lambda c: c.precise_wait(0.02)]
        self.char.perform()
        self.assertTrue(self.char.finished)

    def test_stop_inside_perform_still_propagates(self):
        self.char.steps = [lambda c: c.precise_wait(2)]
        later(0.02, lambda: setattr(self.executor, 'disabled', True))
        with self.assertRaises(TaskDisabledException):
            self.char.perform()
        self.assertGreaterEqual(self.task.released, 1)

    def test_normal_perform_runs_to_the_end(self):
        self.char.steps = [lambda c: c.precise_wait(0.01), lambda c: c.precise_wait(0)]
        self.char.perform()
        self.assertTrue(self.char.finished)
        self.assertEqual(self.task.released, 0)
        self.assertEqual(self.executor.next_frames, 0)


class ReleaseHeldInputsTest(unittest.TestCase):
    """BaseCombatTask.release_held_inputs(wait_pause=False): 暂停中直接发松键, 不走会等暂停的框架函数。"""

    def make_task(self):
        from src.task.BaseCombatTask import BaseCombatTask

        class Interaction:
            def __init__(self):
                self.sent = []

            def send_key_up(self, key):
                self.sent.append(('key', key))

            def mouse_up(self, key='left'):
                self.sent.append(('mouse', key))

            def send_key_down(self, key):
                self.sent.append(('key down', key))

            def mouse_down(self, key='left'):
                self.sent.append(('mouse down', key))

        class Task:
            chars = perform_watch = None
            _paused_seen = 0.0
            _held = BaseCombatTask._held
            _sendinput_holders = BaseCombatTask._sendinput_holders
            release_held_inputs = BaseCombatTask.release_held_inputs
            resume_held_inputs = BaseCombatTask.resume_held_inputs
            catch_up_pause = BaseCombatTask.catch_up_pause
            skip_paused_time = BaseCombatTask.skip_paused_time
            validate_key = BaseCombatTask.validate_key

            def __init__(self):
                self.executor = type('Executor', (), {})()
                self.executor.interaction = Interaction()
                self.framework = []

            def send_key_up(self, key, after_sleep=0):
                self.framework.append(('key', key))

            def mouse_up(self, name=None, key='left'):
                self.framework.append(('mouse', key))

        return Task()

    def test_release_now_goes_straight_to_the_interaction(self):
        task = self.make_task()
        task._held().update({('key', 'w'), ('mouse', 'left')})
        released = task.release_held_inputs(wait_pause=False)
        self.assertEqual(sorted(task.executor.interaction.sent), [('key', 'w'), ('mouse', 'left')])
        self.assertEqual(task.framework, [])
        self.assertEqual(task._held(), set())
        self.assertEqual(len(released), 2)

    def test_released_keys_are_pressed_again_on_resume(self):
        task = self.make_task()
        task._held().update({('key', 'w'), ('mouse', 'left')})
        held = task.release_held_inputs(wait_pause=False)
        task.executor.interaction.sent.clear()
        task.resume_held_inputs(held, 3)
        self.assertEqual(sorted(task.executor.interaction.sent), [('key down', 'w'), ('mouse down', 'left')])
        self.assertEqual(task._held(), {('key', 'w'), ('mouse', 'left')}, '按回去的也要记着, 脱战时才松得掉')

    def test_sendinput_hold_is_released_and_pressed_again(self):
        for foreground in (True, False):
            task = self.make_task()
            char = SimpleNamespace(si_holding=True, game_foreground=lambda: foreground)
            task.chars = [char, None, None]
            with patch('src.task.BaseCombatTask.send_input_left', return_value=True) as send:
                held = task.release_held_inputs(wait_pause=False)
                self.assertFalse(char.si_holding)
                task.resume_held_inputs(held, 3)
            if foreground:
                self.assertEqual([call.args for call in send.call_args_list], [(True,), (False,)])
                self.assertTrue(char.si_holding)
                self.assertEqual(task.executor.interaction.sent, [])
            else:  # 人切到别的窗口了: 系统级左键会按到那个窗口上, 改成只发给游戏
                self.assertEqual([call.args for call in send.call_args_list], [(True,)])
                self.assertFalse(char.si_holding)
                self.assertEqual(task.executor.interaction.sent, [('mouse down', 'left')])

    def test_paused_time_does_not_count_for_the_watchdogs(self):
        task = self.make_task()
        char = SimpleNamespace(last_perform=100.0, hud_seen_at=110.0)
        never_looked = SimpleNamespace(hud_seen_at=0.0)
        task.chars, task.perform_watch = [char, never_looked, None], (char, 100.0, 30)
        task.executor.paused_seconds = 40.0
        task.catch_up_pause()
        task.catch_up_pause()  # 扣过的不再扣
        self.assertEqual(task.perform_watch, (char, 140.0, 30))
        self.assertEqual((char.last_perform, char.hud_seen_at, never_looked.hud_seen_at), (140.0, 150.0, 0.0))

    def test_default_still_uses_the_framework_functions(self):
        task = self.make_task()
        task._held().add(('key', 'e'))
        task.release_held_inputs()
        self.assertEqual(task.framework, [('key', 'e')])
        self.assertEqual(task.executor.interaction.sent, [])


if __name__ == '__main__':
    unittest.main()
