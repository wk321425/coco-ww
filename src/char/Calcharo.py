import time

from src.char.BaseChar import BaseChar


class Calcharo(BaseChar):
    """卡卡罗(导电主C)。

    平时: E 三段攒「残忍」, 满了重击「慈悲」。大招约 11 秒强化态: 普攻变成猎犬突袭攒「杀意」,
    满了重击「死告」(大伤害), 大招时间有限, 闪避多了死告就打不满。
    重击「慈悲」(也叫仁慈)给大招伤害 +10%、15 秒: 大招好了也先打 E×3 → 慈悲, 再开大(2027-01-01 用户定的)。
    这里没有攻略视频, 按技能描述做最基础的: 大招里普攻到回路满就重击, 平时 E×3 → 慈悲 → 补协奏。
    """
    LIB_DURATION = 11.0
    LIB_FIELD_TIME_OUT = 12.0  # 连开大前的慈悲一起算: 试过让大招打满再走(多站 3 秒), 没涨分还更容易被打倒
    FIELD_TIME_OUT = 5.0
    MERCY_TIME_OUT = 5.0  # 开大前最多花这么久打慈悲: 三段 E 约 2 秒, 开头放了变身类声骸还要先等它 1.3 秒
    E_STAGE_GAP = 1.5  # 三段 E 之间图标上也有 0.5~1 秒的小冷却, 比这长才是真冷却

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.liberation_time = -1

    def reset_state(self):
        super().reset_state()
        self.liberation_time = -1

    def still_in_liberation(self):
        return self.time_elapsed_accounting_for_freeze(self.liberation_time) < self.LIB_DURATION

    def do_perform(self):
        if self.has_intro:
            self.logger.debug('Calcharo wait intro animation')
            self.sleep(1)
            self.task.wait_in_team_and_world(time_out=3, raise_if_not_found=False)
            self.check_combat()
        else:
            self.wait_down()
        self.click_echo(time_out=0)
        if not self.still_in_liberation() and not self.has_cd('liberation') and (
                self.liberation_available() or self.liberation_charged()):
            self.mercy()
        if not self.still_in_liberation() and self.click_liberation(send_click=True):
            self.liberation_time = time.time()
        if self.still_in_liberation():
            self.liberation_combo()
        else:
            self.normal_combo()
        self.switch_next_char()

    def mercy(self):
        """E 打到回路满, 再重击「慈悲」。看回路满没满, 不数按了几次: 被声骸动作吞掉的那下也会算进去。"""
        start = time.time()
        while not self.is_mouse_forte_full() and time.time() - start < self.MERCY_TIME_OUT:
            if self.resonance_available():
                self.click_resonance(send_click=False, time_out=1)
            elif self.task.get_cd('resonance') > self.E_STAGE_GAP:
                break  # E 真的在冷却, 攒不满了: 直接开大
            self.attack_while(0.3, stop=self.is_mouse_forte_full)
        done = bool(self.is_mouse_forte_full())
        if done:
            self.heavy_click_forte(self.is_mouse_forte_full)
        self.logger.info(f'Calcharo mercy before liberation {done}, {time.time() - start:.1f}s')

    def liberation_combo(self):
        while self.still_in_liberation() and self.field_time() < self.LIB_FIELD_TIME_OUT:
            if self.is_mouse_forte_full():
                self.heavy_click_forte(self.is_mouse_forte_full)
                self.sleep(0.3)
                continue
            self.attack_while(1.0, stop=self.is_mouse_forte_full)

    def normal_combo(self):
        for _ in range(3):
            if not self.resonance_available():
                break
            self.click_resonance(send_click=False, time_out=1)
            self.attack_while(0.3)
        if self.is_mouse_forte_full():
            self.heavy_click_forte(self.is_mouse_forte_full)
        if not self.is_con_full():
            self.attack_while(max(0.3, self.FIELD_TIME_OUT - self.field_time()), stop=self.is_con_full)
