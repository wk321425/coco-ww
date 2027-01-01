import time

from src.Labels import Labels
from src.char.BaseChar import BaseChar, SwitchPriority


class Lily(BaseChar):
    """Finish the heavy channel and build Concerto before entering Slumberland."""

    FORTE_TIMEOUT = 10
    HEAVY_START_TIMEOUT = 2
    HEAVY_TIMEOUT = 6
    # 按下 ~0.65 秒进引导, 引导 3.1~4.1 秒(没有幽梦芳香的长)。图标没认出来就从按下起按满这么久。
    HEAVY_BLIND_HOLD = 5.5
    HEAVY_TRIES = 2
    # 终章出手松开后多久去开大招。花(梦之魇影)的终章收得快, 松手 0.5 秒后就会冒出一下普攻(按住没松完的那点),
    # 要赶在它前面连按大招: 心锁莉的轴这么按, 0.53~0.63 秒放出去, 实机 5 次都没夹普攻。水晶(梦之童话)的没这一下。
    FINISHER_TAIL = 0.7
    NIGHTMARE_FINISHER_TAIL = 0.25
    CONCERTO_TIMEOUT = 3
    # 梦乡 (Slumberland) 拦切人, 搬自 ok-ww ef5f68d (#1877)。
    # Slumberland lasts 50s and hides her normal attack, Resonance Skill and
    # Echo, so on a plain switch-in she cannot act.
    SLUMBERLAND_DURATION = 50
    # The same cast grants Cradle Lullaby for 25s. Bringing Lily back in
    # removes it and its Dream Aroma stacks, so even an Intro is refused for
    # that long. Her Intro ends Slumberland, so after that an Intro is the
    # way back in. Set it to 0 to take Intros right after the cast.
    SLUMBERLAND_INTRO_LOCKOUT = 25
    # Finding her asleep does not tell how long she has been that way: it may
    # be the tail end of the state. A sighting therefore holds the selector
    # off only briefly instead of for the whole duration.
    SLUMBERLAND_SIGHTING_BLOCK = 10
    # 切上场 0.1~0.2 秒后「结束梦乡」的按钮才亮, 这之前看不出她在睡。
    SLUMBERLAND_BUTTON_DELAY = 0.6
    # 按 R 叫醒: 隔这么久还在睡才再按, 按快了醒来会把真大招放出去。
    SLUMBERLAND_WAKE_EVERY = 0.6
    SLUMBERLAND_WAKE_TIMEOUT = 2
    # 刚放完大招、还没切走的这几秒不叫醒, 摇篮的安魂语还要留给队友。
    SLUMBERLAND_FRESH = 3
    slumberland_start = 0.0
    slumberland_block = SLUMBERLAND_DURATION

    def skip_combat_check(self):
        # Slumberland cannot lock on normally. Keep the short handoff alive
        # while its visible End control is present; switching restores checks.
        return self.in_slumberland() or self.slumberland_button_pending() or self.just_fell_asleep()

    def just_fell_asleep(self):
        """刚放完大招还没切走。这时满屏白光, 「结束」按钮在也认不出来(2027-01-01 实机约 0.3 秒),
        照常判脱战会按 3 秒中键找怪, 睡着锁不上, 就当成打完了(日志里 32 次大招断了 8 次)。"""
        return (self.slumberland_start > 0 and self.last_switch_in_time <= self.slumberland_start
                and self.time_elapsed_accounting_for_freeze(self.slumberland_start) < self.SLUMBERLAND_FRESH)

    def cannot_lock_on(self):
        return self.in_slumberland()

    def slumberland_button_pending(self):
        """没变奏刚切上场, 可能在睡但按钮还没亮。这时判脱战会一直按中键找怪, 睡着又锁不上, 能卡十几秒。"""
        return (self.slumberland_start > 0 and not self.has_intro
                and self.last_switch_in_time > self.slumberland_start
                and self.time_elapsed_accounting_for_freeze(self.last_switch_in_time)
                < self.SLUMBERLAND_BUTTON_DELAY)

    def wake_up(self):
        """睡着被切上场就按 R 结束梦乡, 不然普攻、E、声骸都没有, 只能干站着。返回醒没醒。

        最好是变奏(永绽)叫醒她, 见 get_switch_priority; 离场 40 秒还没等到变奏, 选人的饿死保护会让她平切上来, 走这里。
        """
        if (self.slumberland_start > 0 and not self.has_intro
                and self.time_elapsed_accounting_for_freeze(self.slumberland_start) < self.SLUMBERLAND_FRESH):
            return False
        while self.slumberland_button_pending() and not self.in_slumberland():
            self.click(interval=0.1)
            self.task.next_frame()
        if not self.in_slumberland():
            return True
        start = time.time()
        while time.time() - start < self.SLUMBERLAND_WAKE_TIMEOUT:
            if self.in_slumberland():
                self.send_liberation_key()
            if self.task.wait_until(lambda: self.task.in_team()[0] and not self.in_slumberland(),
                                    time_out=self.SLUMBERLAND_WAKE_EVERY, settle_time=0.1):
                self.logger.info(f'Lily woken up with liberation key in {time.time() - start:.2f}s')
                return True
        self.logger.warning('Lily still in Slumberland after pressing liberation key')
        return False

    def do_perform(self):
        # Kit: https://ww.nanoka.cc/character/1512/ (E: 13s, Liberation: 25s).
        if self.has_intro:
            self.continues_normal_attack(0.8)
        if self.wake_up():
            if self.slumberland_start > 0:
                # Seen awake on field: the state is over, so stop avoiding her.
                self.slumberland_start = 0.0
                self.logger.info('Lily awake on field, Slumberland block cleared')
            self.click_echo(time_out=0)
            self.finish_heavy()
            # 终章收尾时大招图标会暗一下, 只看一帧会当成没好、去点普攻
            can_liberate = self.task.use_liberation and bool(
                self.liberation_available() or self.task.wait_until(self.liberation_available, time_out=0.45))
            self.fill_concerto(0.8 if can_liberate else 1)
            # Slumberland hides E/echo/normal attacks. Enter it only after the
            # heavy finisher, then pass the healing and Outro buffs to the team.
            liberated = self.click_liberation(wait_if_cd_ready=0, click_f=False)
            if can_liberate and not liberated and self.liberation_available():
                liberated = self.click_liberation(wait_if_cd_ready=0, click_f=False)
            if liberated:
                self.arm_slumberland_block(self.SLUMBERLAND_DURATION)
            if can_liberate and not liberated:
                self.fill_concerto()
        elif not self.slumberland_block_active():
            # Found asleep with no window running: this object never saw the
            # cast. Keep the selector off her briefly, then look again.
            self.arm_slumberland_block(self.SLUMBERLAND_SIGHTING_BLOCK)
        self.switch_next_char()

    def get_switch_priority(self, current_char=None, has_intro=False, target_low_con=False):
        # The selector drops NO targets, so it stops visiting a Lily who
        # cannot act. Her Intro ends Slumberland, so an Intro is let through
        # once Cradle Lullaby has lapsed.
        priority = super().get_switch_priority(current_char, has_intro, target_low_con)
        if not self.slumberland_block_active():
            return priority
        if not has_intro or (self.time_elapsed_accounting_for_freeze(self.slumberland_start)
                             < self.SLUMBERLAND_INTRO_LOCKOUT):
            return SwitchPriority.NO
        # 睡着就等这一下变奏: 永绽叫醒她还送梦香, 这时大招也转好了, 所以排在别人前面。
        # 主C等太久(MAIN_DPS_MAX_WAIT)和别人报的 MUST 还是压得过它。
        return max(priority, SwitchPriority.HIGH)

    def kit_ready_in(self):
        # 安魂语 25 秒里不叫她; 过了就算没变奏, 睡着上来按 R 也叫得醒(wake_up)
        if not self.slumberland_block_active() or self.slumberland_block <= self.SLUMBERLAND_SIGHTING_BLOCK:
            return 0.0
        return max(0.0, self.SLUMBERLAND_INTRO_LOCKOUT
                   - self.time_elapsed_accounting_for_freeze(self.slumberland_start))

    def can_top_up(self):
        return not self.in_slumberland()

    def slumberland_block_active(self):
        return (self.slumberland_start > 0
                and self.time_elapsed_accounting_for_freeze(self.slumberland_start)
                < self.slumberland_block)

    def arm_slumberland_block(self, duration):
        # Time-stops must not use the window up, so it runs on the freeze-
        # adjusted clock.
        self.slumberland_start = time.time()
        self.slumberland_block = duration
        self.logger.info(f'Lily Slumberland: no switch-ins for {duration}s')

    def fill_concerto(self, target=1):
        # Liberation supplies the last 20 Concerto. Without it, finish the ring
        # with E/normals before Sillage's six-second Outro window expires.
        start = time.time()
        while self.time_elapsed_accounting_for_freeze(start) < self.CONCERTO_TIMEOUT:
            self.cycle_start()
            if self.get_current_con() >= target:
                return True
            if not self.click_resonance(send_click=False, time_out=0.8)[0]:
                self.click(interval=0.1)
            self.cycle_sleep()
        self.logger.warning(f'Lily Concerto top-up timed out: target={target}')
        return False

    def build_forte(self):
        start = time.time()
        while self.time_elapsed_accounting_for_freeze(start) < self.FORTE_TIMEOUT:
            self.cycle_start()
            if self.is_mouse_forte_full() or self.is_forte_full():
                return True
            if not self.click_resonance(send_click=False, time_out=0.8)[0]:
                self.click(interval=0.1)
            self.cycle_sleep()
        self.logger.warning('Lily Dream Perfume did not fill before timeout')
        return False

    def finish_heavy(self):
        """攒满梦香 -> 按住重击 -> 终章。终章清空回路条、给香尘, 带着香尘延奏全队才有斑白眠梦;
        没出终章就开大招会打断引导, 这个增益就没了。按下去被吞了(梦香还满着)就再来一次。"""
        if not self.build_forte():
            return False
        for _ in range(self.HEAVY_TRIES):
            if self.perform_heavy():
                return True
            if not self.is_mouse_forte_full():
                return False  # 梦香已经用掉了, 不是被吞, 不从头再攒一遍
        return False

    def heavy_icon_shown(self):
        """重击位的图标在不在: 从梦香满一直亮到终章出手。每按一次 E 换一种重击, 图标也跟着换:
        梦之魇影是花(lily_heavy), 梦之童话是水晶(lily_heavy_tale)。"""
        return bool(self.task.find_one(Labels.lily_heavy, threshold=0.8)
                    or self.task.find_one(Labels.lily_heavy_tale, threshold=0.7))

    def heavy_channeling(self):
        return not self.is_mouse_forte_full() and self.heavy_icon_shown()

    def heavy_in_progress(self):
        # 只认梦之魇影。心锁莉的轴拿它分两种重击, 别改成两种都认; 内置代码用 heavy_channeling。
        # Ready and channeling share the same inner flower. The generic full
        # gauge prompt disappears when Dream Perfume has actually been consumed.
        return (not self.is_mouse_forte_full()
                and bool(self.task.find_one(Labels.lily_heavy, threshold=0.8)))

    def in_slumberland(self):
        return bool(self.task.find_one(Labels.lily_slumberland, threshold=0.8))

    def liberation_available(self, check_color=True):
        # Slumberland's Liberation button ends the state instead of casting it.
        return (not self.in_slumberland()
                and bool(self.task.find_one(Labels.lily_liberation, threshold=0.8))
                and super().liberation_available(check_color=check_color))

    def perform_heavy(self):
        self.check_combat()
        nightmare = False
        pressed = time.time()
        self.task.mouse_down()
        try:
            started = bool(self.task.wait_until(
                self.heavy_channeling, time_out=self.HEAVY_START_TIMEOUT,
                pre_action=self.check_combat))
            if started:
                nightmare = self.heavy_in_progress()
                finished = bool(self.task.wait_until(
                    lambda: not self.heavy_icon_shown(), time_out=self.HEAVY_TIMEOUT,
                    settle_time=0.15, pre_action=self.check_combat))
            elif self.is_mouse_forte_full():
                # 梦香还满着: 按下去那一下被吞了
                self.logger.warning('Lily heavy channel did not start')
                return False
            else:
                # 梦香没了, 图标又没认出来: 当作在引导, 按满时长, 不提前松手去开大招
                self.logger.warning('Lily heavy icon not recognised, holding by time')
                self.task.wait_until(
                    lambda: time.time() - pressed >= self.HEAVY_BLIND_HOLD,
                    time_out=self.HEAVY_BLIND_HOLD, pre_action=self.check_combat)
                finished = not self.is_mouse_forte_full()
        finally:
            self.task.mouse_up()
        if finished:
            # The prompt disappears at the start of the uninterruptible finisher.
            self.sleep(self.NIGHTMARE_FINISHER_TAIL if nightmare else self.FINISHER_TAIL)
            self.logger.info('Lily heavy finisher completed')
        else:
            self.logger.warning('Lily heavy channel did not finish before timeout')
        return finished
