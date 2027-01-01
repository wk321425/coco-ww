"""跑轴记录几处线程先后的毛病: 收上一局时别把下一局的画面收走; 手打录屏的开录线程别等自己这局的收尾,
这局打完了别再按开始录制(按了没人停); 暂停收掉的那局, 恢复时马上另开一局接着记。"""
import os
import sys
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.recorder import recorder as recorder_module  # noqa: E402
from src.recorder import screenrec  # noqa: E402
from src.recorder.recorder import Recorder, Run  # noqa: E402
from src.recorder.screenrec import ScreenRec  # noqa: E402

PLAN = {'tool': 'NVIDIA', 'mode': 'toggle', 'keys': 'alt+f9', 'folder': 'videos'}


class SinkHandoverTest(unittest.TestCase):
    def test_ending_a_run_keeps_the_next_runs_frames(self):
        """收尾正好碰上另一个线程开下一局: 收走的是这局的画面, 下一局的留着。"""
        recorder = Recorder(out_dir='unused')
        recorder._new_sink = lambda run: SimpleNamespace(run=run, ended=False, ring=None)
        first = Run(None, reads=False, logs=False, manual=True)
        second = Run(None, reads=False, logs=False, manual=True)
        recorder._begin(first, {})
        first_sink = recorder.sink
        # 手打收尾(manual.end)在锁外跑, 这时候别的线程开了下一局
        recorder.manual = SimpleNamespace(end=lambda run, t, reason: recorder._begin(second, {}))
        recorder.end_run('test')
        self.assertTrue(first_sink.ended)
        self.assertIs(recorder.run, second)
        self.assertIs(recorder.sink.run, second)
        self.assertFalse(recorder.sink.ended)


class PauseResumeTest(unittest.TestCase):
    """F9 暂停再恢复: 暂停时收掉这局, 恢复那一刻(执行器动起来之前)另开一局。"""

    def setUp(self):
        self.recorder = recorder = Recorder(out_dir='unused')
        recorder._ensure_writer = lambda: None
        recorder._auto_combat = SimpleNamespace
        recorder.owner = SimpleNamespace(enabled=True, config={})
        self.executor = SimpleNamespace(paused=False)
        self.task = SimpleNamespace(executor=self.executor, enabled=True, running=True, _in_combat=True)
        self.runs_at_start = []

        def start(executor):
            self.runs_at_start.append(recorder.run)
            executor.paused = False

        self.start = recorder._executor_start_wrapper(start)
        recorder.start_run(self.task)
        self.first = recorder.run

    def pause(self):
        self.executor.paused = True
        with patch.object(recorder_module, 'TASK_PAUSED_END', 0):
            self.recorder._end_stopped_run()
            self.recorder._end_stopped_run()
        self.assertIsNone(self.recorder.run)

    def resume(self):
        """在别的线程恢复 (F9、界面按钮都不在执行器线程)。返回恢复后正在记的那局。"""
        thread = threading.Thread(target=self.start, args=(self.executor,))
        thread.start()
        thread.join(5)
        self.assertFalse(self.executor.paused)
        return self.recorder.run

    def test_resume_records_before_the_executor_moves(self):
        self.pause()
        second = self.resume()
        self.assertIsNotNone(second)
        self.assertIsNot(second, self.first)
        self.assertIs(second.task, self.task)
        self.assertEqual(self.runs_at_start, [second], '要在解除暂停之前开好, 不然漏第一下按键')
        self.assertEqual(second.thread, self.first.thread, '按键算执行器线程发的, 不算恢复那个线程')

    def test_short_pause_keeps_the_same_run(self):
        self.executor.paused = True
        self.recorder._end_stopped_run()
        self.assertIs(self.resume(), self.first)

    def test_nothing_to_go_on_with(self):
        for change in ({'_in_combat': False}, {'enabled': False}, {'running': False}):
            with self.subTest(change):
                self.setUp()
                self.pause()
                self.task.__dict__.update(change)
                self.assertIsNone(self.resume())

    def test_a_run_started_meanwhile_is_left_alone(self):
        """暂停着手打了一局: 恢复时不抢它的, 打完再恢复也不拿旧的那局出来。"""
        self.pause()
        manual = Run(None, reads=False, logs=False, manual=True)
        self.recorder._begin(manual, {})
        self.assertIs(self.resume(), manual)
        self.recorder.manual = SimpleNamespace(end=lambda *args: None)
        self.recorder.end_run('test')
        self.assertIsNone(self.resume())

    def test_error_does_not_block_resuming(self):
        self.pause()
        self.recorder.start_run = lambda *args, **kwargs: 1 / 0
        self.recorder._log_error = lambda *args: None
        self.assertIsNone(self.resume())


class ToggleStartTest(unittest.TestCase):
    def setUp(self):
        self.marks, self.pressed = [], []
        self.rec = ScreenRec(mute=lambda seconds: None, mark=lambda *args: self.marks.append(args[2:]),
                             busy=lambda: False)
        self.rec.press = lambda keys: self.pressed.append(keys) or time.perf_counter()
        self.gate = threading.Event()
        real = self.rec._press_start

        def delayed(current, previous=()):
            self.gate.wait(5)  # 开录线程晚一点才跑到: 测试先把这局收了
            real(current, previous)

        self.rec._press_start = delayed

    def start(self, recording=None, end_first=True):
        with patch.object(screenrec, 'game_foreground', return_value=True), \
                patch.object(screenrec, 'growing_video', return_value=recording), \
                patch.object(screenrec, 'watch_toggle', return_value='started'):
            run = object()
            self.rec.begin(run, dict(PLAN))
            current = self.rec.current
            if end_first:
                # 像 end(): 清掉 current, 这局的收尾登记进 jobs(它要等开录线程, 还没按完)
                self.rec.current = None
                self.rec.jobs.append(SimpleNamespace(pressed=threading.Event(), pressed_at=None,
                                                     handover=threading.Event()))
            self.gate.set()
            current['starter'].join(5)
            self.assertFalse(current['starter'].is_alive(), '开录线程在等自己这局的收尾')
            return current

    def test_ended_run_does_not_start_recording(self):
        current = self.start()
        self.assertEqual(self.pressed, [])
        self.assertIsNone(current['start'])

    def test_ended_run_still_takes_over_the_running_recording(self):
        """上一局交接过来还在录的那段照样认下, 这局收尾才会按停。"""
        current = self.start(recording='videos/rec.mp4')
        self.assertEqual(current['adopted'], 'videos/rec.mp4')
        self.assertEqual(self.pressed, [])

    def test_running_run_starts_recording(self):
        current = self.start(end_first=False)
        self.assertEqual(self.pressed, ['alt+f9'])
        self.assertIsNotNone(current['start'])
        self.assertTrue(current['seen'])

    def test_waits_for_the_previous_stop(self):
        previous = SimpleNamespace(pressed=threading.Event(), pressed_at=None, handover=threading.Event())
        self.rec.jobs.append(previous)
        threading.Timer(0.2, previous.pressed.set).start()
        began = time.monotonic()
        self.start(end_first=False)
        self.assertTrue(previous.handover.is_set())
        self.assertGreaterEqual(time.monotonic() - began, 0.15)
        self.assertEqual(self.pressed, ['alt+f9'])


if __name__ == '__main__':
    unittest.main()
