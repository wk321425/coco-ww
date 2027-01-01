import time

from src.Labels import Labels
from src.char.BaseChar import BaseChar, CharType, get_default_buff_time


class Suoming(BaseChar):
    FORTE_TIMEOUT = 15
    RESONANCE_HOLD_TIMEOUT = 6
    RESONANCE_READY_TIMEOUT = 8
    answers_unison = True  # 变奏·同奏: 进念深、+200 妄执

    def is_dps_config(self):
        return bool(self.task and self.task.char_config.get('Suoming DPS', False))

    def get_char_type(self):
        return CharType.MAIN_DPS if self.is_dps_config() else CharType.SUB_DPS

    def get_buff_time(self):
        if self.is_dps_config():
            return get_default_buff_time(CharType.MAIN_DPS)
        return super().get_buff_time()

    def do_perform(self):
        # Kit reference: https://ww.nanoka.cc/character/1312/
        if self.has_intro:
            self.continues_normal_attack(duration=1.6)
        liberated = self.click_liberation(wait_if_cd_ready=1)
        dps = self.is_dps_config()
        # Support passes Unison; DPS consumes it with Rift Cleaver for Seal Master.
        if liberated and not dps:
            self.echo_before_leaving()
            return self.switch_next_char(free_intro=True)

        if liberated or self.has_intro:
            # 声骸不在这里放: 变身会切断旋雷破第 2 段, 妄执差一点就要多打一两段普攻。没放过的等刻心念打完、离场前再放
            if dps:
                self.click_resonance(send_click=False, time_out=1)
            self.perform_forte()
        else:
            self.continues_normal_attack(1.1)
        self.switch_next_char()

    def echo_before_leaving(self):
        """声骸在离场前一刻放, 放出来马上切人。她有两套声骸: 暗鸟会变身(约 1.7 秒, 切断手上的招), 另一套脱手, 都这么放。

        大招收招里只按一下会被吞(2027-01-01 实机 8 次全没出), 所以一直按到声骸进冷却, 最多 1 秒。
        切人时本来就会先处决, 提到变身前面, 免得变了身再去处决。
        """
        self.f_break(check_f_on_switch=True)
        self.click_echo()

    def forte_available(self):
        return bool(self.task.find_one(Labels.suoming_forte_e))

    def perform_forte(self):
        self.continues_click_until(self.forte_available, time_out=self.FORTE_TIMEOUT)
        self.hold_forte_resonance()

    def hold_forte_resonance(self):
        key = self.get_resonance_key()
        start = time.time()
        down = False
        try:
            self.check_combat()
            while (self.time_elapsed_accounting_for_freeze(start) < self.RESONANCE_HOLD_TIMEOUT
                   and self.forte_available()):
                if down:
                    self.task.send_key_up(key)
                    self.sleep(0.1)
                self.task.send_key_down(key)
                down = True
                self.sleep(2)
            self.sleep(3)
            self.task.wait_until(self.resonance_available, time_out=self.RESONANCE_READY_TIMEOUT,
                                 pre_action=self.check_combat)
        finally:
            self.task.send_key_up(key)
        self.click_echo()
        self.sleep(0.01)
