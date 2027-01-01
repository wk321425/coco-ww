from src.char.BaseChar import BaseChar


class Yangyang(BaseChar):
    """秧秧(气动副C, 给下一位回能量)。

    机制: 流响满 3 声时重击变风袭、升空, 空中点普攻接释羽(182%, +30 协奏), 打完自己落地。
    攒流响: 变奏入场、E、第 4 段普攻、重击后接普攻(风吟)各 1 声。变奏进场 + E 就有 2 声, 补一次风吟就满。
    升空以后放不出大招, 所以大招放在升空前或者落地后。
    """
    PLUNGE_TIME = 2.4  # 释羽: 空中 0.9 秒 + 落地 + 收刀 0.7 秒

    def do_perform(self):
        if self.has_intro:
            self.continues_normal_attack(0.6)
        self.wait_down()

        if self.click_resonance(send_click=True, time_out=1)[0]:
            self.sleep(0.4)
        self.click_liberation(send_click=True, wait_if_cd_ready=0)
        for _ in range(3):  # 攒满打完释羽再走: 攒一声就切, 协奏每次只涨一点, 主C老等不到变奏
            if self.is_mouse_forte_full():
                break
            self.feather_note()
        if self.is_mouse_forte_full():
            self.feather_release()
        if not self.is_con_full():
            self.continues_normal_attack(0.8, click_resonance_if_ready_and_return=True, until_con_full=True)
        self.click_echo(time_out=0)  # 放在最后: 变身类声骸要站 1~3 秒, 开头放会把后面的 E、R 全吞掉; 放完切人它自己打完
        self.switch_next_char()

    def feather_note(self):
        """重击接普攻(风吟), 攒 1 声流响。"""
        self.heavy_attack(0.5)
        self.attack_while(0.8, stop=self.is_mouse_forte_full)

    def feather_release(self):
        """风袭升空, 空中点普攻接释羽。"""
        self.heavy_attack(0.6)
        self.attack_while(self.PLUNGE_TIME)
