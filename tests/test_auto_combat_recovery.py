"""Offline regression tests. No window capture, real keys, or task scheduler."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ok import TaskDisabledException
from src.char.BaseChar import BaseChar
from src.combat.CombatCheck import CombatCheck
from src.task.AutoCombatTask import AutoCombatTask
from tests.test_support_liberation import Clock, FakeTask, LIT, NOISE


def automatic():
    task = object.__new__(AutoCombatTask)
    task.__dict__.update(
        _executor=SimpleNamespace(paused=False, pause_start=100, interaction=Mock(),
                                  reset_scene=Mock(), nullable_frame=Mock(), debug=False),
        scene=Mock(), chars=[object()] * 3, cds={'old': 1}, freeze_durations=[1],
        _f_consumed=90, _f_grace_since=99, _in_combat=True, _in_liberation=True,
        _team_change_streak=1, last_click_time=0, perform_watch=None,
        _held_inputs=set(), config={}, skip_combat_check=False, _relock_at=0.0,
    )
    return task


@patch('ok.task.task.communicate')
class RestartTest(unittest.TestCase):
    def test_fast_pause_during_reset_drops_queued_key_and_releases_holds(self, _):
        task = automatic()
        task._held_inputs.update([('key', 'e'), ('mouse', 'left')])

        def old_axis():
            # reset_scene can block until resume, by which time paused is False again.
            task.executor.reset_scene.side_effect = lambda **kw: setattr(task.executor, 'pause_start', 110)
            try:
                task.send_key('r')
            except Exception:
                task.send_key('2')
            self.fail('old axis continued')

        task.run_auto_combat = old_axis
        self.assertFalse(task.run())
        interaction = task.executor.interaction
        interaction.send_key.assert_not_called()
        interaction.send_key_up.assert_called_once_with('e')
        interaction.mouse_up.assert_called_once_with(key='left')
        self.assertFalse(task._held_inputs)
        self.assertFalse(task._in_combat or task.in_liberation or task.cds or task.freeze_durations)
        self.assertEqual(task.chars, [None] * 3)
        self.assertEqual(task._f_consumed, 110)
        self.assertEqual(task._team_change_streak, 0)
        self.assertGreaterEqual(task._ww_task_restarted_at, 110)
        task.run_auto_combat = lambda: task.send_key('1')
        self.assertTrue(task.run())
        interaction.send_key.assert_called_once_with('1', 0.02)

    def test_pending_click_and_holds_cannot_cross_pause(self, _):
        for action in (lambda t: t.click(10, 10), lambda t: t.send_key_down('e'),
                       lambda t: t.mouse_down(10, 10)):
            with self.subTest(action=action):
                task = automatic()

                def axis():
                    task.executor.paused = True
                    action(task)
                    self.fail('input on paused executor')

                task.run_auto_combat = axis
                self.assertFalse(task.run())
                for method in ('click', 'send_key_down', 'mouse_down'):
                    getattr(task.executor.interaction, method).assert_not_called()
                task.executor.interaction.send_key_up.assert_not_called()
                task.executor.interaction.mouse_up.assert_not_called()
                task.executor.pause_start = 120
                task.executor.paused = False
                task.run_auto_combat = lambda: True
                self.assertTrue(task.run())
                self.assertEqual(task._f_consumed, 120)

    def test_only_dispatched_holds_are_released(self, _):
        task = automatic()
        def axis():
            task.send_key_down('W')
            task.mouse_down(10, 10)
            task.executor.reset_scene.side_effect = lambda **kw: setattr(task.executor, 'pause_start', 110)
            task.send_key_down('e')

        task.run_auto_combat = axis
        self.assertFalse(task.run())
        interaction = task.executor.interaction
        interaction.send_key_down.assert_called_once_with('W')
        interaction.mouse_down.assert_called_once()
        interaction.send_key_up.assert_called_once_with('w')
        interaction.mouse_up.assert_called_once_with(key='left')
        self.assertFalse(task._held_inputs)

    def test_pause_between_runs_preserves_f_after_resume_and_only_resets_once(self, _):
        task = automatic()
        task.run_auto_combat = lambda: True
        task.run()
        task.executor.pause_start = 200
        task._f_pressed_at = 200.05
        task.run()
        self.assertLess(task._f_consumed, task._f_pressed_at)
        self.assertEqual(task._f_consumed, 200)
        self.assertEqual(task.chars, [None] * 3)
        task.chars[0] = 'fresh'
        task.run()
        self.assertEqual(task.chars[0], 'fresh')

    def test_disable_still_propagates(self, _):
        task = automatic()
        task.run_auto_combat = Mock(side_effect=TaskDisabledException())
        with self.assertRaises(TaskDisabledException):
            task.run()
        self.assertEqual(task.chars, [None] * 3)

    def test_rate_limits_apply_per_key(self, _):
        task = automatic()
        self.assertTrue(task.click(10, 10, interval=1))
        self.assertTrue(task.send_key('r', interval=1))
        self.assertFalse(task.send_key('R', interval=1))
        self.assertTrue(task.send_key('e', interval=1))
        self.assertFalse(task.click(10, 10, interval=1))

    def test_pause_inside_native_wait_cancels_before_teardown(self, _):
        task = automatic()
        task.scene.in_team.return_value = True
        task.config = {'Use Liberation': True}
        task.warm_up_char_features = task.check_team_changed = Mock()
        task.switch_healer, task.combat_end = Mock(), Mock()
        task.in_combat = Mock(side_effect=[True, False])
        char = BaseChar(task, 0)
        task.get_current_char = lambda: char
        char.do_perform = lambda: char.precise_wait(.03)
        task.executor.current_task = None
        task.executor.exit_event = Mock()
        task.executor.exit_event.is_set.return_value = False
        task.executor.blocked_by_pause = lambda: False
        task.executor.check_enabled = lambda **kw: setattr(task.executor, 'pause_start', 101)
        task.executor.next_frame = Mock()
        with patch('src.task.AutoCombatTask.timer_precision.report_async'):
            self.assertFalse(task.run())
        task.combat_end.assert_not_called()
        task.switch_healer.assert_called_once()
        self.assertEqual(task.chars, [None] * 3)

    def test_validated_f_start_rearms_opener(self, _):
        task = automatic()
        task.config['Auto Target'] = False
        task.find_one = task.log_info = Mock()
        task._ww_task_restarted_at = 95
        task.start_combat_by_key()
        self.assertEqual(task._ww_task_restarted_at, task._f_grace_since)


class RetargetTest(unittest.TestCase):
    @patch.object(CombatCheck, 'target_enemy', return_value=False)
    def test_live_boss_with_hud_relocks_without_blocking(self, slow):
        task = automatic()
        task.in_liberation = False
        task.get_current_char = lambda: None
        task.has_target = lambda: False
        task.in_team = lambda: (True, 0, 3)
        task.boss_still_alive = lambda: True
        task.middle_click = Mock()
        with patch('src.task.BaseCombatTask.time.monotonic', return_value=100):
            for _ in range(2):
                self.assertTrue(task.target_enemy(time_out=30, check_health=True))
        task.middle_click.assert_called_once()
        slow.assert_not_called()
        task.config['Auto Target'] = False
        task._relock_at = 0
        self.assertTrue(task.target_enemy(time_out=30, check_health=True))
        task.middle_click.assert_called_once()

    @patch.object(CombatCheck, 'target_enemy', return_value=False)
    def test_no_boss_or_unreadable_party_keeps_combat_end_detection(self, slow):
        task = automatic()
        for combat, health, boss, visible in [(True, True, False, True), (True, True, True, False),
                                               (False, True, True, True), (True, False, True, True)]:
            task._in_combat = combat
            task.boss_still_alive = lambda: boss
            task.in_team = lambda: (visible, 0, 3)
            self.assertFalse(task.target_enemy(time_out=3, check_health=health))
        self.assertEqual(slow.call_count, 4)


class SwitchTest(unittest.TestCase):
    def setUp(self):
        self.task = t = automatic()
        self.clock = Clock()
        self.enterContext(patch('src.task.BaseCombatTask.time', self.clock))
        self.enterContext(patch('src.char.BaseChar.time', self.clock))
        self.a, self.b = BaseChar(t, 0), BaseChar(t, 1)
        self.a.is_current_char = True
        self.a.f_break = Mock()
        self.a.get_current_con = lambda: 1
        t.chars = [self.a, self.b, None]
        t._choose_switch_target = Mock(return_value=self.b)
        t.update_lib_portrait_icon = t.check_combat = t.check_team_changed = t.log_debug = Mock()
        t.switch_char_time_out = 5
        t.next_frame = lambda: self.advance(.04)
        t.sleep = self.advance
        t.click, t.send_key, t.add_freeze_duration = Mock(), Mock(), Mock()
        t.in_team = lambda: (True, 0, 2)
        self.post = Mock()

    def advance(self, seconds):
        self.clock.sleep(seconds)
        if self.clock.t > 1005.25:
            self.fail('switch exceeded deadline')

    def test_wait_switch_has_a_deadline_and_no_phantom_intro(self):
        self.b.wait_switch = lambda: True
        self.task.switch_next_char(self.a, self.post)
        self.assertTrue(self.a.is_current_char)
        self.assertFalse(self.b.is_current_char or self.b.has_intro)
        self.post.assert_not_called()

    def test_already_switched_does_not_send_extra_key_or_attack(self):
        self.task.in_team = lambda: (True, 1, 2)
        self.task.switch_next_char(self.a, self.post)
        self.task.click.assert_not_called()
        self.task.send_key.assert_not_called()
        self.post.assert_called_once_with(self.b, True)
        self.assertTrue(self.b.is_current_char)

    def test_lost_hud_during_intro_does_not_spam_switch(self):
        self.task.in_team = lambda: (False, -1, 0) if self.clock.t < 1000.5 else (True, 1, 2)
        self.task.switch_next_char(self.a, self.post)
        self.task.send_key.assert_not_called()
        self.task.click.assert_not_called()
        self.post.assert_called_once_with(self.b, True)

    def test_switch_confirmed_after_first_key_does_not_insert_basic_attack(self):
        self.task.in_team = lambda: (True, int(self.task.send_key.called), 2)
        self.task.switch_next_char(self.a, self.post)
        self.task.send_key.assert_called_once_with(2)
        self.task.click.assert_not_called()
        self.post.assert_called_once_with(self.b, True)

    def test_visible_failed_switch_returns_to_current_char(self):
        self.task.switch_next_char(self.a, self.post)
        self.assertFalse(self.b.has_intro or self.b.is_current_char)
        self.assertTrue(self.a.is_current_char)
        self.post.assert_not_called()


class SkillTest(unittest.TestCase):
    def make(self, lib, hud=lambda t: True, cd=lambda t: 0):
        self.clock = Clock()
        self.enterContext(patch('src.char.BaseChar.time', self.clock))
        t = FakeTask(self.clock, lib, hud, cd)
        t.send_key = Mock()
        t.check_combat = Mock()
        t.sleep = self.clock.sleep
        t._in_combat = True
        t.guard_skill_inputs = True
        char = BaseChar(t, 0)
        char.is_current_char = True
        char.current_liberation = lambda: lib(t.now())
        self.presses = []
        def press(after_sleep=0, **kw):
            self.presses.append(t.now())
            self.clock.sleep(after_sleep)
        char.send_liberation_key = press
        char.add_freeze_duration = Mock()
        return char, t

    def test_e_waits_for_party_hud_before_first_key(self):
        char, t = self.make(lambda s: 0, lambda s: s > .12)
        char.resonance_available = lambda: not self.presses
        char.send_resonance_key = lambda: self.presses.append(t.now())
        self.assertTrue(char.click_resonance(send_click=False)[0])
        self.assertGreaterEqual(self.presses[0], .12)
        self.assertLess(self.presses[0], .3)

    def test_e_skips_wrong_or_missing_slot(self):
        for hud in [(True, 1, 3), (False, -1, 0)]:
            char, t = self.make(lambda s: 0)
            t.in_team = lambda: hud
            char.resonance_available = lambda: True
            char.send_resonance_key = Mock()
            self.assertFalse(char.click_resonance(send_click=False)[0])
            char.send_resonance_key.assert_not_called()
            self.assertLess(t.now(), .3)

    def test_no_spurious_success_when_hud_blinks_after_speculative_key(self):
        char, t = self.make(lambda s: 0, lambda s: not .045 < s < .055)
        self.assertFalse(char.click_liberation())
        self.assertEqual(char.last_liberation, -1)
        t.send_key.assert_not_called()

    def test_echo_lockout_allows_one_confirmed_retry(self):
        char, t = self.make(lambda s: LIT if s < .25 or s >= 1.51 else 0,
                            lambda s: not 1.65 <= s < 2.1)
        char.last_echo = self.clock.time() - .07
        self.assertTrue(char.click_liberation())
        self.assertEqual(len([p for p in self.presses if p >= .25]), 1)
        self.assertGreater(char.last_liberation, 0)

    def test_normal_cast_has_no_retry(self):
        char, t = self.make(lambda s: LIT if s < .02 else 0, lambda s: not .08 < s < .9)
        self.assertTrue(char.click_liberation())
        self.assertEqual(self.presses, [0])
        self.assertGreater(char.last_liberation, 0)
        self.assertFalse(t.in_liberation)

    def test_no_retry_on_noise_cooldown_or_wrong_slot(self):
        for case in ('noise', 'cd', 'slot', 'combat_end', 'disabled'):
            with self.subTest(case=case):
                char, t = self.make(lambda s: LIT if s < .02 or s > .6 else 0,
                                    cd=lambda s: 9 if case == 'cd' and s > .02 else 0)
                if case == 'noise':
                    char.current_liberation = lambda: NOISE
                if case == 'slot':
                    t.in_team = lambda: (True, int(t.now() > .2), 3)
                if case == 'combat_end':
                    t._in_combat = False
                if case == 'disabled':
                    t.guard_skill_inputs = False
                self.assertFalse(char.click_liberation())
                self.assertEqual(self.presses, [0])
                self.assertEqual(char.last_liberation, -1)
                self.assertLess(t.now(), 2)

    def test_retry_has_a_hard_limit_and_needs_animation(self):
        char, t = self.make(lambda s: LIT if s < .02 or s > .6 else 0)
        self.assertFalse(char.click_liberation())
        self.assertEqual(len(self.presses), 2)
        self.assertEqual(char.last_liberation, -1)
        self.assertLess(t.now(), 2)

    def test_no_speculative_key_during_hidden_hud(self):
        char, t = self.make(lambda s: 0, lambda s: s > .3)
        self.assertFalse(char.click_liberation())
        self.assertFalse(self.presses)

    def test_one_bad_hud_frame_is_not_a_liberation(self):
        char, t = self.make(lambda s: LIT if s < .02 else 0, lambda s: not .03 < s < .04)
        self.assertFalse(char.click_liberation())
        self.assertEqual(char.last_liberation, -1)
        t.send_key.assert_not_called()

    def test_cooldown_was_seen_before_icon_relit(self):
        char, t = self.make(lambda s: LIT if s < .02 or s > .6 else 0,
                            cd=lambda s: 10 if .1 < s < .2 else 0)
        self.assertFalse(char.click_liberation())
        self.assertEqual(self.presses, [0])


if __name__ == '__main__':
    unittest.main()
