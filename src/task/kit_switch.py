"""按角色机制(src/char/kits.py)选下一个上场的人: 看增益还剩多久、关键技能的冷却转好没有, 不按固定时间轮。

规则, 从上往下第一条成立的算:
1. 有同奏(心转相后 5 秒): 切给能响应的人。
2. 只给下一位的延奏: 交给主C, 不给辅助(他一下场增益就没)。
3. 全队增益快断了: 叫给增益的人回来。要提前叫, 他上场攒满协奏还要一阵(Kit.fill)。
4. 辅助、副C 下场: 副C 的关键技能好了先上副C, 没好就主C。
5. 主C 下场: 上副C。
离场前先看要不要多打一会儿(hold): 协奏只差一点就补满; 该叫的辅助还差几秒才能上场就等他。

上面这套先只给 KIT_TEAMS 里的队用, 而且三个人都得是内置代码。

SIMPLE_TEAMS 里的队选人还是 BaseCombatTask 原来那套, 只多两条(pick_simple): 只给下一位的延奏交给主C;
主C 下场以后两个辅助各上一次就轮到主C, 不再来回互切。离场前协奏差一点也补满(top_up_seconds)。
"""
from src.char.kits import KEEP, NEXT, TEAM, kit_of, outro_of

KIT_TEAMS = (frozenset({'Hsin', 'Lily', 'Suoming'}),)
# 2027-01-01 矩阵里 8 队新旧对打(开场怪血量一样的局), 只有这队涨: 各 4 局 2642 -> 3000; 别的队 -15%~+2%, 不套
SIMPLE_TEAMS = (frozenset({'Augusta', 'Iuno', 'ShoreKeeper'}),)

MAIN_ROUND = 15.0  # 主C 走了到下次再走(副C + 主C 一轮)大约这么久, 扣时停: 心锁莉的轴实机 15~21 秒
MAIN_VISIT = 6.0  # 主C 上一次场大约这么久, 扣时停
HOLD_MAX = 5.0  # 最多多打这么久
CON_HOLD = 3.0  # 补协奏最多补这么久
CON_NEAR = 0.7  # 协奏到这么多才值得补
READY_SLACK = 2.5  # 关键技能还差这么久也算好了: 变奏入场那几下普攻正好垫上
# 主C 和没有延奏增益的人也补, 但只补更近的: 协奏满了下一个人有变奏进场。普攻每秒涨 12%~17%(2027-01-01 实机量的), 一秒多就满
NEAR_FULL = 0.85
NEAR_FULL_HOLD = 1.5


def enabled(task):
    chars = [char for char in task.chars if char is not None]
    return (frozenset(type(char).__name__ for char in chars) in KIT_TEAMS
            and sum(char.is_main_dps for char in chars) == 1 and task._starvation_guard_enabled())


def active_outro(task, char):
    from src.endgame.characters import mode_by_team
    return outro_of(char, mode_by_team(char.name, [mate.name for mate in task.chars if mate])[0])


def team_buff(task, char):
    """这个人(不是主C)是靠延奏给全队增益的吗。"""
    outro = active_outro(task, char)
    return outro if outro and outro.to == TEAM and not char.is_main_dps else None


def team_buff_left(task, char):
    outro = team_buff(task, char)
    if not outro or char.last_buff_time <= 0:
        return 0.0
    return max(0.0, outro.seconds - char.time_elapsed_accounting_for_freeze(char.last_buff_time))


def ready_in(char):
    """关键技能(Kit.key)全转好还要多久。内置冷却屏幕上看不到, 按上次放的时间算。"""
    kit = kit_of(char)
    left = 0.0
    for name in kit.key:
        used = char.kit_used.get(name, char.last_liberation if name == 'R' else -1)
        if used > 0:
            left = max(left, {**kit.cds, **kit.inner}[name] - char.time_elapsed_accounting_for_freeze(used))
    return left


def inner_ready(char, name):
    """这个内置冷却转好了没有。"""
    used = char.kit_used.get(name, -1)
    return used <= 0 or char.time_elapsed_accounting_for_freeze(used) >= kit_of(char).inner[name]


def due(task, current, char):
    """现在不叫他, 等下一次机会他的全队增益就断了。"""
    if char is current or not team_buff(task, char):
        return False
    until_next = MAIN_ROUND if current.is_main_dps else MAIN_VISIT
    return team_buff_left(task, char) <= kit_of(char).fill + until_next


def callable_now(task, char, candidates):
    """能不能叫他上来。莉莉睡着时平切的优先级是 NO, 但过了 25 秒按 R 就能叫醒, 所以另外问一下。"""
    return char in candidates or (task.switchable(char) and not char.healer_full_con_switch_locked()
                                  and char.kit_ready_in() <= 0)


def hold(task, current, has_intro):
    """离场前多打一会儿, 返回秒数(0 = 直接走)。一次上场最多一回。"""
    if current.kit_held_for == current.last_switch_in_time or not current.can_top_up():
        return 0.0
    if not enabled(task):
        return 0.0 if has_intro else top_up_seconds(task, current)
    waiting = [char for char in task.chars if char and due(task, current, char) and task.switchable(char)]
    if has_intro:
        outro = active_outro(task, current)
        if not current.is_main_dps and outro and outro.to == NEXT:
            return 0.0
        seconds = min((char.kit_ready_in() for char in waiting), default=0.0)
        return seconds if 0 < seconds <= HOLD_MAX else 0.0
    con = current.get_current_con()
    if con < CON_NEAR:
        return 0.0
    # 主C 只在有辅助等着变奏上场时才补, 辅助、副C 总要补: 协奏不满, 增益就给不出去
    return CON_HOLD if waiting or not current.is_main_dps and active_outro(task, current) else 0.0


def top_up_seconds(task, current):
    """不在 KIT_TEAMS 里的队: 协奏差一点就补满再走, 最多补几秒。有人急着上(MUST)就不补。"""
    if not simple(task):
        return 0.0
    helper = not current.is_main_dps and active_outro(task, current)
    near, seconds = (CON_NEAR, CON_HOLD) if helper else (NEAR_FULL, NEAR_FULL_HOLD)
    return seconds if near <= current.get_current_con() < 1 and not current.need_fast_perform() else 0.0


def simple(task):
    chars = [char for char in task.chars if char is not None]
    return (frozenset(type(char).__name__ for char in chars) in SIMPLE_TEAMS
            and sum(char.is_main_dps for char in chars) == 1 and task._starvation_guard_enabled())


def pick_simple(task, current, candidates, has_intro):
    """不在 KIT_TEAMS 里的队, 辅助、副C 下场时该不该直接轮到主C。-> (主C, 为什么), 不该就 (None, '')。"""
    main = next((char for char in candidates if char.is_main_dps), None)
    if current.is_main_dps or main is None:
        return None, ''
    outro = active_outro(task, current)
    if has_intro and outro and outro.to in (NEXT, KEEP):
        return main, 'outro_to_main'
    others = [char for char in candidates if char is not main]
    if all(max(char.last_switch_in_time, char.last_switch_time) > main.last_switch_time for char in others):
        return main, 'supports_had_their_turn'
    return None, ''


def pick(task, current, candidates, has_intro):
    """-> (上谁, 为什么)。candidates 是优先级大于 NO 的人; 选不出来返回 (None, '')。"""
    mates = [char for char in task.chars if char and char is not current]
    main = next((char for char in candidates if char.is_main_dps), None)
    if has_intro and current.has_unison():
        for char in candidates:
            if char.answers_unison:
                return char, 'kit_unison'
    if has_intro and not current.is_main_dps and main:
        outro = active_outro(task, current)
        if outro and outro.to == NEXT:
            return main, 'kit_next_outro_to_main'
    waiting = [char for char in mates if due(task, current, char) and callable_now(task, char, candidates)]
    if waiting:
        target = min(waiting, key=lambda char: team_buff_left(task, char))
        return target, f'kit_team_buff_due_{team_buff_left(task, target):.0f}s_left'
    subs = sorted((char for char in candidates if char.is_sub_dps), key=ready_in)
    if current.is_main_dps:
        return (subs[0], f'kit_sub_ready_in_{ready_in(subs[0]):.0f}s') if subs else (None, '')
    if subs and (not main or ready_in(subs[0]) <= max(READY_SLACK, ready_in(main))):
        return subs[0], f'kit_sub_ready_in_{ready_in(subs[0]):.0f}s'
    return (main, 'kit_main') if main else (None, '')
