import re
import time

import numpy as np

from src.char.BaseChar import BaseChar, SwitchPriority


class Chixia(BaseChar):
    """炽霞(热熔主C)。

    机制: 滑铲(短按 E)和咔咔压制(长按 E)共用两次 E, 各耗一次, 冷却 9 秒; 次数用光了长按没反应, 只会干站。
    长按 E 一发发打热压弹(每 5 帧一发, 0.6 秒后第一发), 每发攻击 +1%、最多 30%, 留 10 秒。
    打掉 30 发以后点普攻接轰轰(330%), 是她最疼的一段。弹匣 70 发, 剩几发写在回路条右边, 直接读。
    攒弹: 滑铲 +25(还给 10 协奏), 变奏入场 +15, 普攻很慢; 共鸣链高的开大再给 60 发、还一次 E。
    循环: 弹够 30 发就长按接轰轰, 不够就滑铲; 打不动了趁攻击加成开大, 补上弹和次数再打; 次数用光就下场。
    """
    FIELD_TIME_OUT = 13.0
    INTRO_TIME = 1.2  # 变奏 73 帧前不响应输入
    SLIDE_TIME = 0.7  # 滑铲打完能接下一个动作
    BURST = 30  # 打掉这么多发才有轰轰
    ATTACK_BUFF = 8.0  # 打完 30 发, 这么久以内开大都吃得到攻击
    HOLD_TIME = 4.5  # 长按 E 最多按这么久(30 发 2.5 秒, 按下去没认出来会重按一次)
    MISSED = 1.0  # 按住这么久弹数还不掉 = 那一下被吞了(在放声骸、在滑铲), 松开重按
    STALLED = 0.6  # 打着打着这么久弹数不掉 = 被怪打倒、压制断了, 松手重来(正常一秒掉 12 发)
    BOOM_TIME = 0.9  # 轰轰 0.72 秒打出伤害
    LIBERATION_TAIL = 1.85  # 大招 212 帧才收完, 画面回来以后这么久按什么都没用

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.last_burst = -1
        self.charge_at = -1  # E 什么时候回来一次, 下场时记

    def get_switch_priority(self, current_char=None, has_intro=False, target_low_con=False):
        if time.time() < self.charge_at - 0.5:
            return SwitchPriority.NO  # E 一次都没有, 上来也只能站着
        return super().get_switch_priority(current_char, has_intro, target_low_con)

    def do_perform(self):
        if self.has_intro:
            self.continues_normal_attack(self.INTRO_TIME)
        self.wait_down()
        while self.field_time() < self.FIELD_TIME_OUT:
            bullets, charged = self.read_bullets(), self.has_charge()
            if charged and bullets >= self.BURST:
                if not self.suppress(bullets):
                    break
                continue
            buffed = self.last_burst > 0 and time.time() - self.last_burst < self.ATTACK_BUFF
            if ((buffed or not charged) and self.liberation_available()
                    and self.click_liberation(wait_if_cd_ready=0)):
                self.sleep(self.LIBERATION_TAIL)
                continue
            if not charged:
                break
            self.slide()
        self.charge_at = -1 if self.has_charge() else time.time() + self.task.get_cd('resonance')
        self.click_echo(time_out=0)  # 放在最后: 变身类声骸要站 1~3 秒, 开头放会把后面的 E、R 全吞掉; 放完切人它自己打完
        self.switch_next_char()

    def read_bullets(self):
        """弹匣里剩几发。读不到(大招演出、闪白)当 0。"""
        box = self.task.box_of_screen_scaled(3840, 2160, 2205, 1965, 2310, 2043, name='bullets', hcenter=True)
        for text in self.task.ocr(box=box, match=re.compile(r'\d')) or ():
            if found := re.search(r'\d+', text.name):
                return int(found[0])
        return 0

    def has_charge(self):
        """E 还有没有次数: 有的话图标是白的, 没有只剩冷却数字是白的。"""
        icon = self.task.get_box_by_name('box_resonance').crop_frame(self.task.frame)
        return float(np.mean(icon[..., :3].min(axis=2) > 215)) > 0.08

    def slide(self):
        """短按 E 滑铲。"""
        self.send_resonance_key()
        self.record_resonance_use()
        self.sleep(self.SLIDE_TIME)

    def suppress(self, bullets):
        """长按 E 打掉 30 发, 点普攻接轰轰。返回打出子弹没有。"""
        key, left = self.get_resonance_key(), bullets
        self.check_combat()
        start = pressed = moved = time.time()
        again = True
        self.task.send_key_down(key)
        try:
            while bullets - left < self.BURST and time.time() - start < self.HOLD_TIME:
                self.task.next_frame()
                if 0 < left - self.read_bullets() <= 20:
                    left, moved = self.read_bullets(), time.time()
                if left < bullets and time.time() - moved > self.STALLED:
                    break
                if left == bullets and time.time() - pressed > self.MISSED:
                    if not again:
                        break  # 两次都没打出来, 别干站着
                    again = False
                    self.task.send_key_up(key)
                    self.sleep(0.1)
                    self.task.send_key_down(key)
                    pressed = time.time()
        finally:
            self.task.send_key_up(key)
        self.logger.info(f'Chixia fired {bullets} -> {left} in {time.time() - start:.1f}s')
        if bullets - left >= self.BURST:
            self.last_burst = time.time()
            self.attack_while(self.BOOM_TIME)
        else:
            self.attack_while(0.3)
        return left < bullets
