from src.Labels import Labels
from src.char.BaseChar import BaseChar


class Youhu(BaseChar):
    """釉瑚(治疗)。

    机制: 每次「问祯」(变奏入场 / E / 大招 / 霜色满时长按松手的前滚 / 极限闪避反击)摇出一个图案,
    之后点普攻「奇珍赏」把图案扔出去变成一个吉兆, 攒满 4 个吉兆再长按普攻「诗中物」结算回血。
    霜色: 一套 4 段普攻或长按普攻都能攒满。
    循环: 变奏 → 普攻 → E → 普攻 → 大招 → 普攻 → 长按攒满松手前滚 → 普攻 → 长按结算 → 切人。
    大招(如意卜): 放出 ~3 秒后画面定住, 等玩家按 WASD 选古物: W 如意(单体倍率最高) / A 鼎 / S 编钟 / D 面具。
    不按要干等 ~3.5 秒才随机给一个, 整段大招 ~7 秒, 贴着 click_liberation 判「大招打死了怪」的 7 秒上限。
    """
    FIELD_TIME_OUT = 9.0
    LIBERATION_PICK_KEY = 'w'
    THROW_TIMEOUT = 1.2

    def do_perform(self):
        self.wait_down()
        self.throw()
        self.click_echo(time_out=0)
        if self.resonance_available() and self.click_resonance(send_click=False, time_out=1)[0]:
            self.throw(wait=0.5)
        if self.click_liberation(animation_key=self.LIBERATION_PICK_KEY):
            self.throw(wait=0.5)
        if not self.is_con_full() and self.field_time() < self.FIELD_TIME_OUT - 3:
            # 长按攒满霜色, 松手前滚问祯, 再扔
            self.hold_mouse(1.5, until=self.is_mouse_forte_full, min_time=0.5)
            self.throw(wait=0.6)
        if not self.is_con_full() and self.field_time() < self.FIELD_TIME_OUT - 1.5:
            # 4 个吉兆时长按是诗中物结算; 不够 4 个就只是又摇一次
            self.heavy_attack(0.8)
            self.sleep(0.3)
        self.switch_next_char()

    def has_antique(self):
        """手里有没有摇出来还没扔的图案: 没有时重击位是拳头, 有就换成那个图案。"""
        return not self.task.find_one(Labels.youhu_no_antique, threshold=0.7)

    def throw(self, wait=0):
        """一直点普攻, 点到图案真扔出去为止; 手里没有就不点。wait: 刚问祯完, 最多等这么久让图案出来。

        变奏落地、E 收招、大招完从地上爬起来的时候, 点的普攻会被吞。以前只点一下, 被吞了就空站着,
        图案也没扔, 又被下一次问祯顶掉。
        """
        if wait:
            self.task.wait_until(self.has_antique, time_out=wait, pre_action=self.check_combat)
        if self.has_antique():
            self.continues_click_until(lambda: not self.has_antique(), self.THROW_TIMEOUT)
            self.sleep(0.25)
