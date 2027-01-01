"""角色机制表: 延奏给谁、多久, 技能冷却, 内置冷却, 给全队的增益, 自己的强化状态。切人判断(src/task/kit_switch.py)按它算。

来源: nanoka.cc 鸣潮数据库的技能原文和数值表(2027-01-01 逐个角色过的, 数据版本 4.0)。单位都是秒。

- outro   延奏技能的增益。to: NEXT 只给下一位登场的人, 他一下场就没; KEEP 给下一位, 他下场了也还在;
          TEAM 给全队(或场上角色周围的怪), 换人不掉。没有增益的(只打一下伤害)不写。
          mode: 双模态角色只在这个模态下才给(模态名同 src/endgame/characters.py 的 DUAL_MODES)。
- cds     技能栏上看得到倒计时的冷却。名字以 E / R 开头的就是那两个键, 其它是重击、回路技能。
- inner   内置冷却: 「每 N 秒只能触发 / 获得一次」, 屏幕上没有倒计时, 要自己记上次是什么时候(BaseChar.mark_inner)。
          只收 8 秒以上、影响什么时候上场的; 每 0.5 秒触发一次那种不收。
- team    延奏以外, 放技能给全队的增益。
- windows 自己的强化状态, 这段时间里不该下场(或者要赶在这段时间里打完)。
- key     回来打爆发前要转好的东西(cds / inner 里的名字; 'R' 按框架记的大招时间算, 其它要角色代码 mark_inner)。
- fill    上场到协奏满要多久(扣掉时停), 实机记录量的; 没量过的不写。
"""
from dataclasses import dataclass, field

from src.char.BaseChar import Elements

NEXT, KEEP, TEAM = 'next', 'keep', 'team'


@dataclass(frozen=True)
class Outro:
    to: str
    seconds: float
    what: str
    mode: str = ''


@dataclass(frozen=True)
class Kit:
    outro: tuple = ()
    cds: dict = field(default_factory=dict)
    inner: dict = field(default_factory=dict)
    team: dict = field(default_factory=dict)
    windows: dict = field(default_factory=dict)
    key: tuple = ()
    fill: float = 0.0


def _next(seconds, what, mode=''):
    return Outro(NEXT, seconds, what, mode)


def _team(seconds, what, mode=''):
    return Outro(TEAM, seconds, what, mode)


KITS = {
    # ---- 冷凝 ----
    'Sanhua': Kit((_next(14, '普攻加深'),), {'E': 10, 'R': 16}, windows={'变奏后共鸣技能增伤': 8, '第5段普攻后冰绽增伤': 8}),
    'Baizhi': Kit((Outro(KEEP, 30, '回血, 受到治疗后 6 秒全伤害加深'),), {'E': 16, 'R': 25}, team={'天籁 攻击': 20}),
    'Lingyang': Kit(cds={'E': 0, 'R': 20}, windows={'狮子奋迅': 14}),
    'Zhezhi': Kit((_next(14, '冷凝、共鸣技能加深'),), {'E': 6, 'R': 25}, team={'墨鹤协同': 30},
                  windows={'鹤影': 15, '极意': 8}),
    'Youhu': Kit((Outro(KEEP, 28, '协同攻击加深'),), {'E': 15, 'R': 25}, windows={'变奏后冷凝增伤': 14}),
    'Carlotta': Kit(cds={'E': 14, 'R': 25, '末路见行(镀色晶)': 22}, windows={'枪花轮舞': 10, '可塑晶质': 10}),
    'Hiyuki': Kit((_team(20, '对有霜渐的怪冷凝加深(不含绯雪)'),),
                  {'E 常世身': 20, 'E 白玉切/落华(共用)': 12, 'R 见心': 25, 'R 归刃': 25}),
    'Lucilla': Kit((_team(30, '霜渐效应加深', '霜渐'), _next(14, '声骸技能加深', '声骸')), {'E': 16, 'R': 25},
                   team={'霜渐 冷凝抗性': 30, '声骸 声骸技能加成': 30}, windows={'胶卷/变焦': 30, 'R 后增伤': 10}),
    'Suisui': Kit((_team(30, '全伤害加深'),), {'E 浣尘/濯雨(共用)': 6, 'E 醒春潮': 15, 'R': 25},
                  inner={'润物': 25, '醒春潮/变奏 额外协奏和暴击': 25}, team={'山河水境': 30}),
    # ---- 热熔 ----
    'Chixia': Kit(cds={'E': 9, 'R': 20}, windows={'咔咔压制 攻击': 10}),
    'Encore': Kit(cds={'E': 10, 'E 黑咩·狂热': 4, 'R': 16}, windows={'黑咩大暴走': 10}),
    'Mortefi': Kit((_next(14, '重击加深'),), {'E': 14, 'R': 20}, team={'协同攻击': 10}),
    'Changli': Kit((_next(10, '热熔、共鸣解放加深'),), {'E(每次, 最多存 2 次)': 12, 'R': 20}, windows={'心眼': 12}),
    'Brant': Kit((_next(14, '热熔、共鸣技能加深'),), {'E': 4, 'R': 24}, windows={'燃焰': 12}),
    'Lupa': Kit((_next(14, '热熔、普攻加深'),), {'E': 12, 'R': 20}, team={'赛点沸腾': 12},
                windows={'攻击提升': 8, '狼魂': 10}),
    'Galbrena': Kit(cds={'E 迫近/掠袭(共用)': 5, 'E 恶翼扬升': 13, 'R': 25}, windows={'炼净后重击倍率': 14}),
    'Mornye': Kit((_team(30, '全伤害加深'),), {'E 期望误差': 5, 'E 分布式阵列': 16, 'R': 25},
                  inner={'变奏回协奏 20': 20, '广域观测第3段回协奏 20': 20}, team={'谐振场': 25}, windows={'广域观测': 30}),
    'Aemeath': Kit((_team(20, '全伤害加深(不含爱弥斯)'),), {'E 构型切换': 1, 'R 过载': 25, 'R 终结': 25},
                   windows={'变奏后流光增幅': 15, '星屑共振': 30, '于此释放': 60}),
    'Denia': Kit((_team(30, '聚爆效应加深', '聚爆'), _next(16, '全伤害加深', '集谐')),
                 {'E 布景': 20, 'E 幻灭(轻唤/放逐共用)': 4, 'R 布景': 25, 'R 幻灭': 25},
                 inner={'进战补黯核': 12}, team={'蚀域': 30}, windows={'熵变强化·幻灭': 12, '熵变强化·布景': 30}),
    'JingRan': Kit(cds={'E 阴蚀骨': 15, 'E 阳焚身': 15, 'R': 25}, windows={'荧惑': 15}),
    'Anna': Kit((_next(16, '全伤害、普攻加深', '恒谐'), _next(16, '全伤害加深', '震谐')),
                {'E 妄欲如玫/荆牢': 12, 'E 月蚀': 25, 'R': 25}, inner={'繁欲烬身回血': 25}, team={'浴血': 16}),
    # ---- 导电 ----
    'Calcharo': Kit(cds={'E': 10, 'R': 20}, windows={'杀戮武装': 11}),
    'Yinlin': Kit((_next(14, '导电、共鸣解放加深'),), {'E': 12, 'R': 16}, team={'惩罚印记': 18}, windows={'磁殛': 10}),
    'Yuanwu': Kit(cds={'E': 3, 'R': 20}, team={'雷之楔': 12, '雷厉风行': 10}),
    'Jinhsi': Kit(cds={'E': 3, 'E 神霓飞芒': 12, 'E 逐天取月': 10, 'R': 24}, inner={'惊龙破空得同奏': 25},
                  windows={'乘岁凌霄': 10}),
    'Xiangliyao': Kit(cds={'E': 5, 'E 一相万殊': 7, 'R': 25}, windows={'洞见': 24}),
    'Augusta': Kit((_next(14, '全伤害加深'),), {'E': 15, 'R 誓锋不殒': 25, 'R 赫日威临': 25, 'R 不朽者之肃': 3},
                   team={'王之界域': 30}),
    'Douling': Kit((_team(30, '全伤害加深'),), {'E': 15, 'R': 24}, inner={'变奏挂电磁': 10}, team={'五雷荡煞阵': 24}),
    'Rebecca': Kit((_next(14, '全伤害、重击加深'),), {'E': 1, 'R': 25}, team={'狂欢时间 攻击': 30, '谐度破坏增幅': 30},
                   windows={'攻击提升': 12}),
    'Rover:导电': Kit((_next(20, '挂异常效应后 14 秒全伤害加深'),), {'E': 10, 'E 超负荷': 25, 'R': 25},
                    team={'超负荷 攻击': 20}),
    'Hsin': Kit((_team(30, '全伤害加深(给得过同奏的人)', '同奏'), _team(20, '导电加深(不含心)', '电磁')),
                {'E 应世相': 12, 'E 照世相': 20, 'E 万阙连衡': 12, 'R 转相': 25, 'R 借相': 1.5},
                inner={'镇红尘(了尘愿)': 24, '镇寰宇(承天则)': 24}, team={'敕令·飞阙': 45, '同奏增益': 30},
                windows={'统御众机': 13, '同奏': 5, '变奏·诸相同奏后攻击': 8}, key=('R 转相', '镇红尘(了尘愿)')),
    'Suoming': Kit((_next(8, '导电、共鸣技能加深'),), {'E': 8, 'R': 25}, inner={'响应同奏多回协奏 10': 25},
                   team={'同奏增益': 30, '雷痕': 8}, windows={'同奏': 5, '协契': 30, '禁锁契主': 12}, key=('R',)),
    # ---- 气动 ----
    'Yangyang': Kit((_next(5, '回能量'),), {'E': 10, 'R': 16}),
    'Aalto': Kit((_next(14, '气动加深'),), {'E': 10, 'R': 20}, inner={'重击必暴': 30}, team={'虚实之门 攻击': 10}),
    'Jiyan': Kit(cds={'E': 7, 'R': 16}, windows={'破阵': 10}),
    'Jianxin': Kit((_next(14, '共鸣解放加深'),), {'E': 12, 'R': 20}),
    'Rover:气动': Kit((_team(30, '风蚀层数上限 +3'),), {'E 苍息破象': 3, 'E 碧霄断行': 12, 'R': 24}, windows={'变奏后攻击': 10}),
    'Ciaccona': Kit((_team(30, '风蚀效应加深'),), {'E': 10, 'R': 20}),
    'Cartethyia': Kit((_team(20, '对有异常效应的怪气动加深(不含卡提希娅)'),),
                      {'E': 14, 'R 听骑士从心祈愿': 25, 'R 看潮怒风哮之刃': 25, 'R 化身': 1.5},
                      windows={'显化': 12, '三把剑之影': 20}),
    'Iuno': Kit((_next(14, '重击加深'),), {'E 原初的律动': 6, 'E 喧响': 8, 'E 越限的弦引': 10, 'R': 25},
                team={'满月领域': 30}, windows={'月相流转': 15}),
    'Qiuyuan': Kit((_next(14, '声骸技能加深'),), {'E': 14, 'R': 25}, inner={'且从容': 22},
                   team={'R 暴击伤害': 30, '竹照 声骸技能加成': 30}, windows={'淋漓醉墨': 8}),
    'Xigelika': Kit(cds={'E 嘭嘭': 10, 'E 我即语义': 25, 'R': 25}, windows={'专注': 20, '回声': 20}),
    'Qingxiao': Kit(cds={'E 行罚': 20, 'E 清绝剑遁': 30, 'R': 25}, windows={'凝识': 30}),
    # ---- 衍射 ----
    'Rover:衍射': Kit(cds={'E': 6, 'R': 20}),
    'Verina': Kit((_team(30, '全伤害加深'),), {'E': 12, 'R': 25}, team={'光合标记': 12, '攻击 20%': 20}),
    'Lumi': Kit((_next(10, '共鸣技能加深'),), {'R': 20}),
    'ShoreKeeper': Kit((_team(30, '全伤害加深'),), {'E': 16, 'R': 25}, team={'星域': 30}),
    'Phoebe': Kit((_team(30, '衍射抗性、光噪加深(告解状态)'),), {'E': 12, 'R': 25}, windows={'镜之环': 30}),
    'Zani': Kit((_team(20, '对有烈阳余烬的怪衍射加深(不含赞妮)'),), {'E': 5, 'R': 25},
                windows={'灼焰形态': 20, '斩棘': 14, '烈阳余烬每层': 6}),
    'Chisa': Kit((_team(20, '异常效应层数上限 +3'),), {'E': 12, 'R': 25}, team={'虚无绞痕': 30}, windows={'万缕·汇终': 15}),
    'Linnai': Kit((_next(14, '全伤害、共鸣解放加深'),), {'E(两种共用)': 6, 'R': 25, '视觉冲击': 25},
                  team={'R 伤害': 30, '谐度破坏增幅': 30}),
    'Luhesi': Kit(cds={'E': 8, 'R': 25}, windows={'攻击': 20}),
    'Lucy': Kit((_next(14, '普攻加深'), _team(25, '挂骇破后全伤害加深(不含露西)')),
                {'E 有效载荷': 15, 'E 死锁': 14, 'R': 25}, team={'协议': 30}, windows={'深潜': 10, '衍射加成': 8}),
    'Lily': Kit((_team(30, '全伤害加深'),), {'E(两种共用)': 13, 'R': 25},
                inner={'斑白眠梦': 20, '永绽多回协奏 10': 20, '终章多回协奏 15': 20, '祈梦之愿': 25},
                team={'斑白眠梦': 30}, windows={'香尘': 6, '幽梦芳香': 8, '安魂语(她不上场才在)': 25, '梦乡': 50}, key=('R',), fill=8.5),
    # ---- 湮灭 ----
    'Taoqi': Kit((_next(14, '共鸣技能加深'),), {'E': 15, 'R': 16}),
    'Danjin': Kit((_next(14, '湮灭加深'),), {'E': 0, 'R': 16}, windows={'朱蚀之刻': 12}),
    'Camellya': Kit(cds={'E': 4, 'E 一日花': 25, 'R': 25}, windows={'含苞': 15}),
    'Rover:湮灭': Kit(cds={'E': 12, 'R': 16, '暗流·破命': 12}),
    'Roccia': Kit((_next(14, '湮灭、普攻加深'),), {'E': 10, 'R': 20}, team={'R 攻击': 30}, windows={'攻击': 12, '珍奇箱': 14}),
    'Cantarella': Kit((_next(14, '湮灭、共鸣技能加深'),), {'E 翩跹': 6, 'E 斑驳幻梦': 12, 'E 感知汲取': 18, 'R': 25},
                      inner={'声骸回协奏': 25}, team={'织梦水母': 30}, windows={'蜃境': 8}),
    'Phrolova': Kit((_next(14, '湮灭、重击加深'),), {'E': 12}, inner={'谱曲': 25}, windows={'指挥': 24}),
    'YangYangSp': Kit((_team(20, '挂虚湮后湮灭加深(不含玄翎)'),), {'R': 25}, inner={'绝息': 25, '流岚': 25},
                      windows={'流岚': 15, '聆风祀声': 12}),
}

ROVER_FORMS = {Elements.ELECTRIC: 'Rover:导电', Elements.WIND: 'Rover:气动', Elements.SPECTRO: 'Rover:衍射',
               Elements.HAVOC: 'Rover:湮灭'}
NO_KIT = Kit()


def kit_of(char):
    """这个角色的机制; 表里没有的(新角色)是空的。漂泊者按元素认形态。"""
    name = _native_name(char)
    return KITS.get(ROVER_FORMS.get(char.ring_index, name) if name == 'Rover' else name, NO_KIT)


def _native_name(char):
    # 自定义队伍代码的类名和内置的一样, 起了别的名字的往父类找
    for cls in type(char).__mro__:
        if cls.__name__ in KITS or cls.__name__ == 'Rover':
            return cls.__name__
    return type(char).__name__


def outro_of(char, mode=None):
    """他的延奏增益, 没有的返回 None。双模态角色要给 mode; 不给或对不上就取写在前面的那种。"""
    outros = kit_of(char).outro
    return next((outro for outro in outros if mode and outro.mode == mode), outros[0] if outros else None)
