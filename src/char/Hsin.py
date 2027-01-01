import time

from src.Labels import Labels
from src.char.BaseChar import BaseChar
from src.task import kit_switch


class Hsin(BaseChar):
    # 变奏·应世相之后的那次转相给心 5 秒同奏: 这时切锁暝, 锁暝放同奏变奏(进念深、+200 妄执), 打完协奏满了变奏回来,
    # 心直接进统御众机、照世心 300 点满, 不用自己攒。心锁莉的轴就是这么接的。只在按机制切人的队里用(kit_switch.KIT_TEAMS)。
    UNISON = 5.0
    # 回来时还在心相心生里(45 秒)才算接上, 过了就当重新开始
    RELAY_TIMEOUT = 45.0

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.lib2_cast_this_turn: bool = False
        self.finisher_start: float | None = None
        self.finisher_e_sent: bool = False
        self.h2_completed: bool = False
        self.h2_guard_until: float = 0.0
        self.unison_armed: bool = False
        self.unison_start: float = -1
        self.relay_start: float = -1

    def skip_combat_check(self):
        if self.h2_guard_until and time.time() >= self.h2_guard_until:
            self.logger.info('Hsin H2 protection expired; resume combat checks')
            self.h2_guard_until = 0.0
        return self.h2_guard_until > 0

    def do_perform(self):
        self.lib2_cast_this_turn = False
        self.finisher_start = None
        self.finisher_e_sent = False
        self.h2_completed = False
        self.h2_guard_until = 0.0
        self.unison_start = -1
        if self.relay_back():
            # 转相已经放过, 人在照世相: 接着打临寰宇 -> 万阙垂天
            self.finisher_start = time.time()
            self.unison_armed = False
            self.logger.info(f'Hsin back from unison relay, has_intro={self.has_intro}')
        elif self.has_intro:
            self.unison_armed = True
        self.relay_start = -1
        self.logger.debug(f'Hsin perform start: has_intro={self.has_intro}')
        try:
            self.perform_everything()
        finally:
            self.h2_guard_until = 0.0
        self.logger.debug(f'Hsin switch_next_char start: lib2_cast={self.lib2_cast_this_turn}')
        relay = self.has_unison()
        if relay:
            self.relay_start = time.time()
        self.switch_next_char(free_intro=relay)
        self.logger.debug('Hsin switch_next_char end')

    def relay_back(self) -> bool:
        return (self.relay_start > 0
                and self.time_elapsed_accounting_for_freeze(self.relay_start) < self.RELAY_TIMEOUT)

    def has_unison(self) -> bool:
        return (self.unison_start > 0
                and self.time_elapsed_accounting_for_freeze(self.unison_start) < self.UNISON)

    def unison_partner(self):
        """能响应同奏的队友。不是按机制切人的队、他倒了切不上, 都算没有。"""
        if not kit_switch.enabled(self.task):
            return None
        return next((char for char in self.task.chars
                     if char and char is not self and char.answers_unison and self.task.switchable(char)), None)

    def start_relay(self) -> bool:
        """刚放完转相: 有同奏、有人能响应就先切给他。"""
        armed, self.unison_armed = self.unison_armed, False
        if not armed or self.unison_partner() is None:
            return False
        self.unison_start = time.time()
        self.logger.info('Hsin unison: hand over after R1')
        # 照世相 E 按出去就走, 动作不用等
        self.click_resonance(send_click=False, has_animation=False, time_out=0.8)
        return True

    def perform_everything(self):
        start = time.time()
        duration = 12 if self.has_intro else 6
        last_e_ready = None
        self.logger.debug(f'Hsin rotation start: duration={duration}')
        while True:
            phase_start = self.finisher_start if self.finisher_start is not None else start
            phase_duration = 18 if self.finisher_start is not None else duration
            if self.time_elapsed_accounting_for_freeze(phase_start) >= phase_duration:
                self.logger.debug(f'Hsin rotation timeout: finisher={self.finisher_start is not None}, '
                                  f'enhanced_e={self.finisher_e_sent}, h2={self.h2_completed}')
                if not self.h2_completed:
                    self.logger.debug('Hsin heavy end: duration reached')
                self.logger.debug('Hsin rotation end: duration reached')
                self.logger.info(f'Hsin rotation end: timeout, finisher={self.finisher_start is not None}, '
                                 f'enhanced_e={self.finisher_e_sent}, h2={self.h2_completed}')
                return
            self.cycle_start()
            self.logger.debug(
                f'Hsin cycle: elapsed={self.time_elapsed_accounting_for_freeze(phase_start):.2f}, '
                f'wall_elapsed={time.time() - start:.2f}, finisher={self.finisher_start is not None}, '
                f'duration={phase_duration}')
            # H2 completion survives a temporarily unavailable R2; do not resume E/Q.
            if self.h2_completed:
                if self.lib(after_heavy=True):
                    self.logger.debug('Hsin rotation end: lib2 cast')
                    return
                self.logger.debug('Hsin cycle_sleep start')
                self.cycle_sleep()
                self.logger.debug('Hsin cycle_sleep end')
                continue
            if self.task.find_one(Labels.hsin_lib2, threshold=0.7):
                self.lib()
                if self.lib2_cast_this_turn:
                    self.logger.debug('Hsin rotation end: lib2 cast')
                    return
            heavy_type = self.heavy_available()
            if heavy_type == 2:
                remaining = phase_duration - self.time_elapsed_accounting_for_freeze(phase_start)
                confirmed = self.handle_heavy(heavy_type)
                self.logger.debug(f'Hsin heavy end: remaining_before_hold={remaining:.2f}')
                if confirmed and self.wait_for_lib2(after_heavy=True):
                    self.logger.debug('Hsin rotation end: lib2 cast')
                    return
                self.logger.debug('Hsin cycle_sleep start')
                self.cycle_sleep()
                self.logger.debug('Hsin cycle_sleep end')
                continue
            # The live prompt controls E; a transient disappearance must not lock out retries.
            if self.finisher_start is not None:
                ready = self.enhanced_e_ready()
                if ready != last_e_ready:
                    self.logger.info(f'Hsin enhanced E prompt: ready={ready}, '
                                     f'previously_confirmed={self.finisher_e_sent}')
                    last_e_ready = ready
                if ready:
                    if self.finisher_e_sent:
                        self.logger.info('Hsin enhanced E prompt returned; retry E')
                    self.finisher_e_sent = False
                    self.cast_enhanced_e()
                else:
                    self.logger.debug(f'Hsin enhanced E skipped: consumed={self.finisher_e_sent}')
                    self.logger.debug('Hsin normal attack start')
                    self.click()
                    self.logger.debug('Hsin normal attack end')
                self.logger.debug('Hsin cycle_sleep start')
                self.cycle_sleep()
                self.logger.debug('Hsin cycle_sleep end')
                continue
            self.logger.debug('Hsin resonance start')
            resonance_start = time.time()
            if self.resonance_available():
                resonance = self.click_resonance(has_animation=False, send_click=True, time_out=0)
            else:
                resonance = (False, 0, False)
                self.logger.debug('Hsin resonance skipped: unavailable')
            self.logger.debug(f'Hsin resonance check/cast duration={time.time() - resonance_start:.3f}s')
            self.logger.debug(f'Hsin resonance end: result={resonance}')
            if resonance[0]:
                pass
            elif self.lib():
                if self.lib2_cast_this_turn:
                    self.logger.debug('Hsin rotation end: lib2 cast')
                    return
                if self.start_relay():
                    return
            elif heavy_type:
                remaining = phase_duration - self.time_elapsed_accounting_for_freeze(phase_start)
                self.handle_heavy(heavy_type)
                self.logger.debug(f'Hsin heavy end: remaining_before_hold={remaining:.2f}')
            elif self.finisher_start is not None:
                self.logger.debug('Hsin normal attack start')
                self.click()
                self.logger.debug('Hsin normal attack end')
            else:
                self.logger.debug('Hsin echo start')
                echoed = self.click_echo(time_out=0)
                self.logger.debug(f'Hsin echo end: cast={echoed}')
                if not echoed:
                    self.logger.debug('Hsin normal attack start')
                    self.click()
                    self.logger.debug('Hsin normal attack end')
            self.logger.debug('Hsin cycle_sleep start')
            self.cycle_sleep()
            self.logger.debug('Hsin cycle_sleep end')

    def enhanced_e_ready(self) -> bool:
        return bool(self.is_e_forte_full())

    def cast_enhanced_e(self) -> bool:
        self.logger.debug('Hsin enhanced E start')
        self.logger.info('Hsin enhanced E start: generic prompt ready')
        start = time.time()
        last_send = -1.0
        sends = 0
        gone_since = None
        while time.time() - start < 1.5:
            self.check_combat()
            now = time.time()
            if self.enhanced_e_ready():
                gone_since = None
                if now - last_send >= 0.25:
                    self.send_resonance_key()
                    last_send = now
                    sends += 1
                    self.logger.info(f'Hsin enhanced E key: send={sends}, elapsed={now - start:.3f}s')
            elif last_send >= 0:
                if gone_since is None:
                    gone_since = now
                elif now - gone_since >= 0.25:
                    self.finisher_e_sent = True
                    self.record_resonance_use()
                    self.logger.debug('Hsin enhanced E consumed; continue normal attacks')
                    self.logger.info(f'Hsin enhanced E result: confirmed=True, sends={sends}, '
                                     f'elapsed={time.time() - start:.3f}s')
                    return True
            self.task.next_frame()
        self.logger.debug('Hsin enhanced E not confirmed; retry when ready')
        self.logger.info(f'Hsin enhanced E result: confirmed=False, sends={sends}, '
                         f'elapsed={time.time() - start:.3f}s')
        return False

    def lib(self, after_heavy: bool = False) -> bool:
        self.logger.debug('Hsin liberation start')
        if not self.task.in_team()[0]:
            # 镇寰宇的演出把界面整个遮住约 2 秒, 亮光会被当成大招图标; 这时按 R 没用, 等界面回来却会当成放过了
            # (2027-01-01 06:31:20 实机: 万阙垂天没放就切给了莉莉)
            self.logger.debug('Hsin liberation end: HUD hidden')
            return False
        # A confirmed H2 allows the generic R icon; the helper still must confirm animation.
        is_lib2 = after_heavy or bool(self.task.find_one(Labels.hsin_lib2, threshold=0.7))
        has_feature = is_lib2 or bool(self.task.find_one(Labels.hsin_lib1, threshold=0.7))
        available = self.liberation_available() if has_feature else None
        self.logger.debug(f'Hsin liberation indicator: feature={has_feature}, lib2={is_lib2}, available={available}')
        if not has_feature or not available:
            self.logger.debug('Hsin liberation end: feature missing or unavailable')
            return False
        liberated = bool(self.click_liberation(wait_if_cd_ready=0))
        self.logger.debug(f'Hsin liberation: lib2={is_lib2}, cast={liberated}')
        if liberated:
            if is_lib2:
                self.lib2_cast_this_turn = True
                self.h2_guard_until = 0.0
            elif self.finisher_start is None:
                # Start the finishing budget after R1 animation, accounting for subsequent freezes.
                self.finisher_start = time.time()
                self.mark_inner('R 转相')
                self.logger.debug('Hsin finisher start: duration=18')
                self.logger.info('Hsin finisher start: R1 confirmed, duration=18')
        self.logger.debug(f'Hsin liberation end: cast={liberated}, lib2={is_lib2}')
        return liberated

    def heavy_available(self) -> int:
        if self.task.find_one(Labels.hsin_h2, threshold=0.7):
            return 2
        if self.task.find_one(Labels.hsin_h1, threshold=0.7):
            return 1
        return 0

    def heavy_wait_highlight_down(self, time_out: float, protect_animation: bool = False) -> bool:
        self.logger.debug(f'Hsin heavy hold start: timeout={time_out:.2f}')
        self.check_combat()
        self.task.mouse_down()
        if protect_animation:
            # H2 hides the HUD; let R2 take over before retargeting interrupts the animation.
            self.h2_guard_until = time.time() + 4
            self.logger.info('Hsin H2 protection start: at most 4s through R2 transition')
        try:
            confirmed = bool(self.task.wait_until(
                lambda: not self.heavy_available(), time_out=time_out,
                settle_time=0.25, pre_action=self.check_combat))
        except BaseException:
            self.h2_guard_until = 0.0
            raise
        finally:
            self.task.mouse_up()
            self.logger.debug('Hsin heavy hold: mouse released')
        if not confirmed:
            self.h2_guard_until = 0.0
        self.sleep(0.01)
        self.logger.debug(f'Hsin heavy hold end: indicator_disappeared={confirmed}')
        return confirmed

    def handle_heavy(self, heavy_type: int = 0) -> bool:
        self.logger.debug('Hsin heavy check start')
        heavy_type = heavy_type or self.heavy_available()
        if not heavy_type:
            self.logger.debug('Hsin heavy end: unavailable')
            return False
        # An already-started hold gets its full window, even near the rotation deadline.
        confirmed = self.heavy_wait_highlight_down(1.2, protect_animation=heavy_type == 2)
        self.logger.debug(f'Hsin heavy: type={heavy_type}, confirmed={confirmed}')
        if confirmed and heavy_type == 2:
            self.h2_completed = True
        # 每 24 秒才有一次高倍率的那种, 没转好时放出去的是普通的, 不重新计时
        name = '镇寰宇(承天则)' if heavy_type == 2 else '镇红尘(了尘愿)'
        if confirmed and kit_switch.inner_ready(self, name):
            self.mark_inner(name)
        return confirmed

    def wait_for_lib2(self, after_heavy: bool = False) -> bool:
        self.logger.debug(f'Hsin lib2 wait start: after_heavy={after_heavy}')
        confirmed = bool(self.task.wait_until(
            lambda: (after_heavy or bool(self.task.find_one(Labels.hsin_lib2, threshold=0.7)))
                    and self.lib(after_heavy=after_heavy) and self.lib2_cast_this_turn,
            time_out=1.5, pre_action=self.check_combat))
        self.logger.debug(f'Hsin lib2 wait end: cast={confirmed}, pending={self.h2_completed and not confirmed}')
        return confirmed
