import time

import cv2
import numpy as np

from src.char.BaseChar import BaseChar


class Lumi(BaseChar):
    """灯灯(导电副C, 给下一位共鸣技能加深)。

    机制: E 在黄灯(远程)和红灯(近战)之间换, 没有冷却, 每次耗 30 耐力。
    当前那盏灯的光能攒满时(E 图标外圈亮紫光), E 变强化前扑 / 强化后撤: 伤害更高, 换过去以后有几发聚光(倍率和攒光能都更高)。
    - 红灯(平切上来自动扑进去): 普攻攒光能。满了强化后撤, 给 12 协奏、6 发强光。
    - 黄灯: 普攻攒得很慢。有强光就按住疾跑键(右键只闪一步, 不会疾奔), 约 0.4 秒一发、每发 15 点, 正好攒满; 没有强光就按 E 回红灯。
    - 变奏进场直接是满光能的黄灯。
    """
    FIELD_TIME_OUT = 9.0
    INTRO_TIME = 1.1  # 变奏 1.05 秒前不响应输入
    SWAP_TIME = 0.6  # 换灯动作打完能接下一下
    RETREAT_END = 0.35  # 强化后撤再等这么久才收完, 早按疾奔会被吞
    DASH_TIME = 2.7  # 按住疾奔放 6 发强光
    HALO = 0.2  # 外圈紫光占比: 满了 0.45 以上, 没满是 0

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.red, self.beams = True, False  # 现在是不是红灯, 黄灯有没有强光

    def do_perform(self):
        self.red, self.beams = not self.has_intro, False
        if self.has_intro:
            self.continues_normal_attack(self.INTRO_TIME)
        self.wait_down()

        swaps = 0
        while self.field_time() < self.FIELD_TIME_OUT:
            if self.liberation_available() and self.click_liberation(send_click=True, wait_if_cd_ready=0):
                continue  # 每圈都看: 刚切上来那一下图标还没显示全, 只在开头看会漏掉一整次
            if self.lamp_full():
                self.swap_lamp()
                swaps += 1
                self.beams = not self.red
                if self.is_con_full():
                    break
            elif self.red:
                self.attack_while(0.5, stop=self.lamp_full)
            elif self.beams:
                self.dash()
            else:
                self.swap_lamp()
        self.logger.info(f'Lumi swapped full lamps {swaps} times')
        self.click_echo(time_out=0)  # 放在最后: 变身类声骸要站 1~3 秒, 开头放会把后面的 E、R 全吞掉; 放完切人它自己打完
        self.switch_next_char()

    def lamp_full(self):
        """当前这盏灯满了没有: E 图标外圈有没有紫光。回路条右边的 E 标记不准, 过半就会亮。"""
        box, frame = self.task.get_box_by_name('box_resonance'), self.task.frame
        x, y, r = box.x + box.width / 2, box.y + box.height / 2, box.width * 0.6
        area = frame[max(0, int(y - r)):int(y + r) + 1, max(0, int(x - r)):int(x + r) + 1, :3]
        rows, cols = np.mgrid[0:area.shape[0], 0:area.shape[1]]
        distance = np.hypot(rows - area.shape[0] / 2, cols - area.shape[1] / 2)
        hue, saturation, value = cv2.split(cv2.cvtColor(area, cv2.COLOR_BGR2HSV))
        purple = (hue > 125) & (hue < 155) & (saturation > 70) & (value > 150)
        return float(np.mean(purple[(distance > r * 0.7) & (distance < r)])) > self.HALO

    def swap_lamp(self):
        """按 E 换灯。满了的话一直按到紫光灭。"""
        if self.lamp_full():
            self.tap_until(self.send_resonance_key, lambda: not self.lamp_full(), 1.5, interval=0.3)
        else:
            self.send_resonance_key()
        self.record_resonance_use()
        self.red = not self.red
        self.sleep(self.SWAP_TIME)

    def dash(self):
        """按住疾跑键放强光, 满了就松开。"""
        self.beams = False
        self.sleep(self.RETREAT_END)
        self.check_combat()
        key = self.task.key_config.get('Dodge Key', 'lshift')
        start = time.time()
        self.task.send_key_down(key)
        try:
            while time.time() - start < self.DASH_TIME and not self.lamp_full():
                self.task.next_frame()
        finally:
            self.task.send_key_up(key)
        self.logger.info(f'Lumi dashed {time.time() - start:.1f}s, full {self.lamp_full()}')
        self.sleep(0.1)
