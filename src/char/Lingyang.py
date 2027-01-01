import time

from src.char.BaseChar import BaseChar


class Lingyang(BaseChar):
    """凌阳(冷凝主C)。

    机制: 狮魂满 100 后重击进行狮(5 秒, 空中打, 伤害约是地面的两倍), 狮魂耗到底点普攻接腿打连环收尾。
    攒狮魂只有三种: 变奏 40, 大招 60, 惊跃 20。惊跃 = 第 3、4、5 段普攻打中后按的 E; 早按是冲掌, 不给狮魂。
    E 不打断普攻段数, 第 5 段后接 E 又回到第 3 段, 所以从第 3 段起一下普攻一下 E。
    行狮里也是一下普攻一下 E: 普攻后 3 秒内的 E 多打一次 150%。
    大招另给狮子奋迅 14 秒: 冷凝伤害 +50%, 行狮延长到 10 秒。行狮没打完不下场。
    """

    FIELD_TIME_OUT = 8.0
    RAGE_TIME = 14.0  # 狮子奋迅
    LION_TIME, RAGE_LION_TIME = 5.0, 10.0  # 行狮, 狮子奋迅里的行狮
    LION_FINISH = 1.8  # 腿打连环
    INTRO_TIME = 1.4  # 变奏 1.43 秒前不响应输入
    FIRST_HITS = 1.35  # 普攻 1~3 段, 第 3 段打中
    E_PRESS = 0.3
    GROUND_HIT, LION_HIT = 1.15, 1.4  # E 收招 + 一下普攻打完, 能接下一个 E
    MAX_FIELD_TIME = 20.0

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.lion_start = -1  # 什么时候进的行狮
        self.lion_time = 0.0

    def reset_state(self):
        super().reset_state()
        self.lion_start = -1

    def do_perform(self):
        self.lion_start = -1
        if self.has_intro:
            self.continues_normal_attack(self.INTRO_TIME)
        self.wait_down()

        self.click_liberation(send_click=True)
        self.fight()
        self.click_echo(time_out=0)  # 放在最后: 变身类声骸要站 1~3 秒, 开头放会把后面的 E、R 全吞掉; 放完切人它自己打完
        self.switch_next_char()

    def rage_left(self):
        """狮子奋迅还剩几秒。"""
        if self.last_liberation <= 0:
            return 0.0
        return max(0.0, self.RAGE_TIME - self.time_elapsed_accounting_for_freeze(self.last_liberation))

    def lion_left(self):
        """行狮连收尾还要打几秒, 0 = 不在行狮。"""
        if self.lion_start <= 0:
            return 0.0
        return max(0.0, self.lion_time - self.time_elapsed_accounting_for_freeze(self.lion_start))

    def fight(self):
        start = time.time()
        chained = False  # 普攻打到第 3 段没有
        while (field_time := self.time_elapsed_accounting_for_freeze(start)) < self.MAX_FIELD_TIME:
            if (left := self.lion_left()) > 0:
                chained = False
                if left > self.LION_FINISH:
                    self.hit_and_skill(min(self.LION_HIT, max(0.3, left - self.LION_FINISH)))
                else:
                    self.attack_while(left)  # 狮魂耗到底了: 只点普攻接腿打连环, 再按 E 就多站几秒
                continue
            if self.rage_left() <= 0 and self.liberation_available():
                # 先开大再进行狮: 大招给 60 狮魂, 还让行狮多打 5 秒
                self.click_liberation(send_click=True, wait_if_cd_ready=0)
                continue
            if self.is_mouse_forte_full() and self.enter_lion():
                continue
            if field_time > self.FIELD_TIME_OUT or field_time > 2 and self.is_con_full():
                break
            if not chained:
                self.attack_while(self.FIRST_HITS, stop=self.is_mouse_forte_full)
                chained = True
                continue
            self.hit_and_skill(self.GROUND_HIT, stop=self.is_mouse_forte_full)

    def hit_and_skill(self, seconds, stop=None):
        """按 E, 再点普攻到下一个 E 能按。"""
        start = time.time()
        while time.time() - start < self.E_PRESS:
            self.send_resonance_key(interval=0.1)
            self.check_combat()
            self.task.next_frame()
        self.record_resonance_use()
        self.attack_while(seconds, stop=stop)

    def enter_lion(self):
        """狮魂满了, 重击升空进行狮。返回进去了没有。"""
        start = time.time()
        if not self.heavy_click_forte(self.is_mouse_forte_full) or time.time() - start < 0.12:
            return False  # 满屏白光时回路标记会误亮一下, 真按出来要 0.3 秒以上
        self.lion_start = time.time()
        self.lion_time = self.LION_FINISH + (self.RAGE_LION_TIME if self.rage_left() > 3 else self.LION_TIME)
        self.logger.info(f'Lingyang lion for {self.lion_time:.1f}s, rage left {self.rage_left():.1f}s')
        self.attack_while(1.0)
        return True
