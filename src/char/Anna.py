import time
from statistics import median

from src.Labels import Labels
from src.char.BaseChar import BaseChar, CharType, get_default_buff_time


class Anna(BaseChar):
    """安娜: 变奏入场补满欲壑 → 解放 → 繁欲烬身进赤月魅影 → 荆牢接普攻攒满血狂 → 月蚀 → 协奏满切人。

    两种打法只差在普攻那一段:
    - 辅助(队里有别的主C): 按住普攻打出第 4 段, 把嗜血换成延奏给主C的浴血。
    - 主C(队里没有别的主C, 比如三火露帕莫宁、散华守岸人): 第 3 段后停手, 等身上冒白光再点一下出终幕,
      嗜血全留给月蚀自己吃。
    """

    # Kit: https://ww.nanoka.cc/character/1213/  秒数都是 2026-12-22 试用关按游戏日志量的
    DESIRE_TIMEOUT = 9  # 欲壑从 0 用普攻补满约 5.2 秒, 变奏入场放一个 E 就满
    FORM_TIMEOUT = 3.5  # 繁欲烬身 1.8 秒
    CAGE_CD = 12
    CAGE_SOON = 1.0  # 荆牢冷却只剩这么点就等它好, 不跳过
    CAGE_TO_A3 = 1.87  # 荆牢出手到第 3 段出手(荆牢后普攻从第 2 段接)
    A1_TO_A3 = 1.51  # 从第 1 段打起时, 到第 3 段出手
    A3_RELEASE = 0.3  # 第 3 段出手后多久松手, 再按着会接成第 4 段
    FINALE_AT = 1.15  # 第 3 段出手后 1.0~2.0 秒点普攻是终幕, 0.8 秒左右点会接成第 4 段
    FINALE_HIT = 1.7  # 终幕最后一下 1.5 秒出去, 血狂满不满这时就定了
    FINALE_TIME = 2.2  # 终幕打完, 之后普攻才从第 1 段打起
    A4_SPENT = 1.5  # 第 3 段出手到第 4 段把嗜血换成浴血
    MOON_FREEZE = 2.8  # 月蚀演出, HUD 还在, 全场时停
    FREEZE_MAX = 4  # 一串里最多认这么久的全场时停, 实测见过 2.4 秒
    MOON_TIMEOUT = 5  # 月蚀出手后等能切人

    finale_end = 0

    def is_dps_team(self):
        """队里没有别的主C, 输出就得安娜自己打。锁暝默认登记成副C, 和安娜一队时他是主C。"""
        teammates = [c for c in getattr(self.task, 'chars', None) or [] if c is not None and c is not self]
        return bool(teammates) and not any(c.is_main_dps or c.char_name == Labels.char_suoming for c in teammates)

    def get_char_type(self):
        return CharType.MAIN_DPS if self.is_dps_team() else super().get_char_type()

    def get_buff_time(self):
        return get_default_buff_time(CharType.MAIN_DPS) if self.is_dps_team() else super().get_buff_time()

    # ---------------- 读屏 ----------------

    def in_form(self):
        """赤月魅影: 普攻图标是镰刀。"""
        return bool(self.task.find_one(Labels.anna_scythe, threshold=0.6))

    def ember_ready(self):
        """欲壑满, E 换成了繁欲烬身。"""
        return bool(self.task.find_one(Labels.anna_ember, threshold=0.6))

    def moon_ready(self):
        """血狂满, E 换成了月蚀(冷却中是永夜, 图案一样)。"""
        return bool(self.task.find_one(Labels.anna_moon, threshold=0.7))

    # ---------------- 流程 ----------------

    def do_perform(self):
        dps = self.is_dps_team()
        self.logger.info(f'Anna perform dps={dps} has_intro={self.has_intro}')
        if self.has_intro:
            # 变奏会退出赤月魅影, 图标要等演出过去才换回来
            self.wait_intro_form()
        elif self.is_first_engage() and self.support_waiting():
            # 开局就站在场上: 先让队友起手攒协奏, 等变奏入场再打整套, 延奏才接得到主C
            self.click_resonance(send_click=False)
            self.continues_normal_attack(0.6)
            return self.leave()
        if self.in_form():
            # 没协奏切回来(协奏读错、以为有变奏的也算), 人还在赤月魅影: 欲壑是空的, 打到协奏满就走
            self.perform_in_form(dps, 10 if dps else 5, until_con_full=True)
            return self.leave()
        if self.fill_desire():
            self.click_echo(time_out=0)
            if dps:
                self.f_break()
            self.click_liberation()
            if self.enter_form():
                self.perform_in_form(dps, 12)
        elif self.in_form():
            self.perform_in_form(dps, 10 if dps else 5, until_con_full=True)
        self.leave()

    def leave(self):
        # 变奏进场时声骸常常还差几秒冷却, 开大前那一下放不出来: 赤月魅影里每串开头、下场前再看一眼
        self.click_echo(time_out=0)
        self.switch_next_char()

    def support_waiting(self):
        return any(c is not None and c is not self and not c.is_main_dps and c.buff_time > 0 and not c.has_buff()
                   for c in self.task.chars)

    def wait_intro_form(self):
        self.tap_until(self.task.click, lambda: not self.in_form() and self.down(), 2)

    def fill_desire(self):
        """瑰染银棘: 妄欲如玫 + 普攻, 直到欲壑满。"""
        start = time.time()
        last_e = 0
        while time.time() - start < self.DESIRE_TIMEOUT:
            if self.ember_ready():
                return True
            if self.in_form():
                # 平切上来镰刀图标晚一点才画出来, 进来之前那一眼没看到。变着身攒不了欲壑, 别把 9 秒耗完
                self.logger.info('Anna is already in the crimson moon form')
                return False
            now = time.time()
            if now - last_e > 0.4 and self.resonance_available():
                self.send_resonance_key()
                self.record_resonance_use()
                last_e = now
            else:
                self.task.click(interval=0.1)
            self.check_combat()
            self.task.next_frame()
        self.logger.warning('Anna desire did not fill before timeout')
        return False

    def enter_form(self):
        entered = self.tap_until(self.send_resonance_key, self.in_form, self.FORM_TIMEOUT)
        if not entered:
            self.logger.warning('Anna did not enter the crimson moon form')
        return entered

    def cast_cage(self):
        """放荆牢, 返回这一串普攻第 3 段的出手时刻。"""
        start = time.time()

        def cast():
            return self.task.get_cd('resonance') > self.CAGE_SOON

        # 进赤月魅影时上一个 E 的冷却常常还剩零点几秒, 当成放过了的话这一串就没荆牢, 出手时刻也全错
        if not cast() and not self.tap_until(self.send_resonance_key, cast, self.CAGE_SOON + 1.5):
            return time.time() + self.A1_TO_A3
        since = self.CAGE_CD - self.task.get_cd('resonance')
        if time.time() - since < start - 0.5:
            # 上一次放的, 还在冷却: 从第 1 段打起, 要等终幕收完
            self.sleep(max(0, self.finale_end - time.time()))
            return time.time() + self.A1_TO_A3
        self.record_resonance_use()
        return time.time() - since + self.CAGE_TO_A3

    def perform_in_form(self, dps, time_out, until_con_full=False):
        start = time.time()
        while not self.moon_ready() and time.time() - start < time_out:
            self.click_echo(time_out=0)
            a3_at = self.cast_cage()
            if dps:
                self.finale_string(a3_at)
            else:
                self.bath_string(a3_at, start + time_out)
            if until_con_full and self.is_con_full():
                break
        if self.moon_ready():
            self.cast_moon()

    def finale_string(self, a3_at):
        """主C: 第 2、3 段 → 松手等白光 → 点一下出终幕, 不碰第 4 段。"""
        frozen = self.freeze_meter()

        def past(offset):
            return lambda: time.time() >= a3_at + offset + frozen()

        if not past(self.A3_RELEASE)():
            self.hold_mouse(a3_at + self.A3_RELEASE - time.time() + self.FREEZE_MAX, until=past(self.A3_RELEASE))
        self.task.wait_until(past(self.FINALE_AT), time_out=self.FINALE_AT + self.FREEZE_MAX,
                             pre_action=self.check_combat)
        self.hold_mouse(0.06)
        self.finale_end = time.time() + self.FINALE_TIME
        self.task.wait_until(self.moon_ready, time_out=self.FINALE_HIT, pre_action=self.check_combat)

    def freeze_meter(self):
        """返回一个函数: 从现在起全场时停了多久。这一串中间插进时停的话, 第 3 段会跟着往后挪, 按表点终幕就点空了,
        人站着白等 2 秒。时停里荆牢的冷却不走, 拿它跟表对。

        冷却数字偶尔会读错, 同一个数字错的话能连错 0.1 秒: 起点取开头几次的中位数, 之后连着 0.2 秒以上都这么说才认。
        """
        start, reads, confirmed = time.time(), [], 0.0

        def frozen():
            nonlocal confirmed
            elapsed, cd = time.time() - start, self.task.get_cd('resonance')
            if 0.3 < cd <= self.CAGE_CD:  # 冷却转完或者没读到就不算
                reads.append((elapsed, cd + elapsed))  # 不时停的话后一个数一直不变
            opening = [end for at, end in reads if at <= 0.4]
            recent = [(at, end) for at, end in reads if at >= elapsed - 0.35]
            if opening and elapsed > 0.8 and len(recent) > 1 and recent[-1][0] - recent[0][0] >= 0.2:
                stopped = min(end for _, end in recent) - median(opening)
                if 0.3 < stopped <= min(elapsed, self.FREEZE_MAX):
                    confirmed = max(confirmed, stopped)
            return confirmed

        return frozen

    def bath_string(self, a3_at, end):
        """辅助: 按住普攻, 第 4 段出去、血狂满了才松手。"""
        spent = a3_at + self.A4_SPENT
        self.hold_mouse(max(spent, end) - time.time(), until=lambda: time.time() >= spent and self.moon_ready())

    def cast_moon(self):
        start = time.time()
        if not self.tap_until(self.send_resonance_key, lambda: not self.moon_ready(), 2):
            self.logger.warning('Anna moon did not cast')
            return False
        cast = time.time()
        self.add_freeze_duration(start, self.MOON_FREEZE)
        self.sleep(self.MOON_FREEZE)
        self.logger.info(f'Anna moon cast after {cast - start:.2f}s, con={self.task.get_current_con():.2f}')
        return True
