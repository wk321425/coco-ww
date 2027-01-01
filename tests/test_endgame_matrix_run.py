"""自动矩阵的纯逻辑(src/endgame/matrix_run.py)和任务里不碰游戏的部分: 认页面、读编队页 / 结算页的字、
按剩余疲劳和怪的抗性挑队、周期挑战页找对的「前往」、确认框写着重置/清空的一律取消、增幅回路按位置选、
编队时有人疲劳用光就换队、没练的人从「模板角色」页签选(或不上)、切不上的队友那一局不再切、主流程什么时候停。
页面的字都是 12-09 用户截图 OCR 出来的。

在 coco-ww 根目录跑:  python\\python.exe -X utf8 -m unittest tests.test_endgame_matrix_run
"""
import itertools
import os
import sys
import tempfile
import threading
import time
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest import mock

import numpy as np

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ok import TaskDisabledException  # noqa: E402
from src.char.BaseChar import Elements, SwitchPriority  # noqa: E402
from src.endgame.axis_catalog import (  # noqa: E402
    KIND_ADVANCED, KIND_FILL, KIND_GENERIC, KIND_NATIVE, KIND_NORMAL, KIND_WHEELCHAIR, MODE_MATRIX,
    SOURCE_WORKSHOP, AxisEntry,
)
from src.endgame.characters import ROVER  # noqa: E402
from src.endgame.matrix_buffs import (  # noqa: E402
    clean_title, find_title, load_titles, resolve, save_titles, stored_choice, team_key, with_choice,
)
from src.endgame.matrix_run import (  # noqa: E402
    LOW_SKIP, LOW_TEMPLATE, PAGE_BOOSTS, PAGE_BUFF, PAGE_DIALOG, PAGE_HUB, PAGE_LIST, PAGE_MAIN, PAGE_MATRIX,
    PAGE_OVERWRITE, PAGE_PERIODIC, PAGE_RESULT, PAGE_TEAM, PAGE_UNKNOWN, PAGE_WORLD, RETRY_COCO, RETRY_FLOOR,
    RETRY_MIDDLE, RETRY_SAME, RETRY_SWAP, Attempt, MatrixJob, MatrixResult, Overwrite, Page, TeamInfo, any_team_left, can_field,
    check_team_score, choose_team, coco_of, coco_step, fill_result, find_team_row, middle_of, next_try,
    parse_current_score, parse_members, parse_overwrite, parse_page, parse_result, parse_team_info, parse_total_score, portrait_x, refund,
    retry_gain, settle_unseen, skipped_low, spend, template_members, total_settled, underperformed, worth_trying,
)
from src.endgame.matrix_cards import AID_TITLE  # noqa: E402
from src.endgame.matrix_model import Boost, Enemy, FightRecord, MatrixStore, Progress, Season  # noqa: E402
from src.endgame.roster import Roster  # noqa: E402
from src.endgame.team_code import OPENER_POLL  # noqa: E402
from src.endgame.planner import (  # noqa: E402
    MATRIX_SINGULARITY, MATRIX_STABLE, MISSING_PICK, NATIVE_PICK, Candidate, PlanOptions, Pools, slot_id,
)
from src.endgame.formation import (  # noqa: E402
    BUFF_TAB_NORMAL, BUFF_TAB_SPECIAL, LIST_TAB_CENTERS, MATRIX_MODE_BUTTON, SCROLLBAR_SPAN, SCROLLBAR_X, TAB_OWN, TAB_TEMPLATE,
)
from src.task.BaseCombatTask import BaseCombatTask, CharDeadException, NotInCombatException  # noqa: E402
from src.task.BaseWWTask import BaseWWTask  # noqa: E402
from src.task.MatrixTask import (  # noqa: E402
    AFFIX_CLOSE_POINT, ARENA_MARKER, ARENA_RUNNING, BACK_TRIES, BUFF_CARD_XS, BUFF_NORMAL_TAB_POINT, BUFF_TABBED_TITLE_BOX,
    BUFF_TITLE_BOX, CLOSE_REF, DIALOG_CANCEL_POINT, FAILED_SWITCH, FILL_RESTART_LIMIT,
    LIST_CONFIRM_POINT, MAIN_ROW_CLICK_X, OVERWRITE_CANCEL_POINT, OVERWRITE_CONFIRM_POINT, PRE_FIGHT_WAIT,
    RESTART_LIMIT, RESULT_READ_INTERVAL, RESULT_SETTLE_TIME, SKIPPED_NEXT, SKIPPED_POPUP, START_CHECK_TIME,
    SAME_TEAM, START_PRESSES, MatrixTask, SlotRun,
)
from src.task.TowerTask import TowerTask  # noqa: E402
from src.task.WastesTask import WastesTask  # noqa: E402


def bind(task, *names):
    """把 MatrixTask 的方法挂到假的 task 上(SimpleNamespace)。"""
    for name in names:
        setattr(task, name, getattr(MatrixTask, name).__get__(task))
    return task


def level_config(level=90, low=LOW_TEMPLATE, **extra):
    return {MatrixTask.CONFIG_LEVEL: level, MatrixTask.CONFIG_LOW: low, **extra}


LEVEL_METHODS = ('level_line', 'low_policy', 'excluded', 'templates_for')
LEVEL_ATTRS = dict(CONFIG_LEVEL=MatrixTask.CONFIG_LEVEL, CONFIG_LOW=MatrixTask.CONFIG_LOW)


def team(*members, score=50.0, rover_form=None):
    entry = AxisEntry(members=tuple(sorted(members, key=str.casefold)), source=SOURCE_WORKSHOP, kind=KIND_WHEELCHAIR,
                      rover_form=rover_form)
    return Candidate(entry=entry, score=score, order=tuple(members))


def coco(*members, score=60.0, rover_form=None, char_modes=None, name='椰果'):
    """同一队的椰果(进阶)轴。"""
    entry = AxisEntry(members=tuple(sorted(members, key=str.casefold)), source=SOURCE_WORKSHOP, kind=KIND_ADVANCED,
                      rover_form=rover_form, char_modes=dict(char_modes or {}), name=name)
    return Candidate(entry=entry, score=score, order=tuple(members))


FIRE = team('Changli', 'Mortefi', 'Verina', score=90)  # 主C热熔
FIRE_COCO = coco('Changli', 'Mortefi', 'Verina')  # 同一队的椰果轴
FIRE_MIDDLE = replace(FIRE, entry=replace(FIRE.entry, kind=KIND_NORMAL, style='advanced', name='进阶'))  # 同一队的进阶轴
ICE = team('Carlotta', 'Zhezhi', 'ShoreKeeper', score=80)  # 主C冷凝
ICE_COCO = coco('Carlotta', 'Zhezhi', 'ShoreKeeper')
ELEC = team('Calcharo', 'Yinlin', 'Baizhi', score=70)  # 主C导电
HAVOC = team('Camellya', 'Danjin', 'Taoqi', score=40)  # 内置代码的队


def pools(manual=None, natives=(HAVOC,), notes=None):
    return Pools(ranked=[FIRE, ICE, ELEC, HAVOC], natives=list(natives), manual=dict(manual or {}),
                 notes=dict(notes or {}))


def sing(number):
    return slot_id((MODE_MATRIX, MATRIX_SINGULARITY, number))


class ParsePageTest(unittest.TestCase):
    def test_pages_from_screenshots(self):
        cases = [
            # (标题, 下面一排, 中间, 期望)
            ('周期挑战', '', '', Page(PAGE_PERIODIC)),
            ('终焉矩阵奇点扩张SS', '伍及之后的挑战记录重置全部重新挑战敌方图鉴', '', Page(PAGE_MAIN, MATRIX_SINGULARITY)),
            ('', '', '提示重新挑战并保存挑战结果后将重置当前队伍和当前队伍之后的所有记录，是否继续取消确认',
             Page(PAGE_DIALOG)),
            ('终焉矩阵阿奇点扩张SS', '11前往敌方图鉴', '', Page(PAGE_TEAM, MATRIX_SINGULARITY)),
            ('角色编队角色选择预设编队模板角色', '', '', Page(PAGE_LIST)),
            ('增幅回路', '', '', Page(PAGE_BUFF)),
            ('终焉矩阵奇点扩张', '重新挑战返回下一队伍', '', Page(PAGE_RESULT, MATRIX_SINGULARITY)),
            ('终焉矩阵奇点扩张', '重新挑战返回', '', Page(PAGE_RESULT, MATRIX_SINGULARITY)),  # 打满了没有下一队伍
            ('终焉矩阵稳态协议', '⚡1 前往', '', Page(PAGE_TEAM, MATRIX_STABLE)),
            ('终焉矩阵', '', '', Page(PAGE_MATRIX)),
            # 12-14 实机: 矩阵刚重置(一队都没打)时主页下面只有「敌方图鉴」「开始挑战」, 没有重置全部、重新挑战
            ('终焉矩阵奇点扩张', '敌方图鉴开始挑战', '', Page(PAGE_MAIN, MATRIX_SINGULARITY)),
            ('索拉指南', '', '', Page(PAGE_UNKNOWN)),
            # 12-14 实机 OCR 原样: 险境强袭页标题读成「险境强垄」, 共鸣者强化的「强」读成繁体
            ('险境强垄', '', '', Page(PAGE_HUB)),
            ('共鸣者強化', '', '', Page(PAGE_BOOSTS)),
            ('险境强垄', '', '提示是否确认返回大世界取消确认', Page(PAGE_DIALOG)),
            # 12-14 实机: 重打过的位置点下一队伍弹的覆盖框, 左上「成绩确认」(后面暗着的标题也可能读出来)
            ('成绩确认', '', '', Page(PAGE_OVERWRITE)),
            ('终焉矩阵成绩确认', '取消确认', '原记录新记录!', Page(PAGE_OVERWRITE)),
        ]
        for title, bottom, center, want in cases:
            with self.subTest(title=title, bottom=bottom):
                self.assertEqual(parse_page(title, bottom, center), want)


class ParseTextTest(unittest.TestCase):
    def test_team_page(self):
        self.assertEqual(parse_team_info('01', 'Lv.100 达妮娅热熔抗性', '第1轮得分倍率：1.00'),
                         TeamInfo(1, (Elements.FIRE,), 1, 1.0))
        self.assertEqual(parse_team_info('[13]', 'Lv.120 飞廉之猩气动抗性', '第4轮得分倍率：1.25'),
                         TeamInfo(13, (Elements.WIND,), 4, 1.25))
        self.assertEqual(parse_team_info('O1', '', '').number, 1)
        self.assertEqual(parse_team_info('', '达妮娅', ''), TeamInfo())

    def test_result_page(self):
        result = parse_result('队伍得分6264当前总积分182814挑战进度第4轮（1/5）')
        self.assertEqual(result, MatrixResult(6264, 182814, 4, 1, 5))
        self.assertEqual(result.summary(), '得分 6264, 总积分 182814, 第 4 轮 1/5')
        self.assertEqual(parse_result(''), MatrixResult())
        self.assertEqual(parse_result('').summary(), '')


class ChooseTeamTest(unittest.TestCase):
    def choose(self, number=1, sub=MATRIX_SINGULARITY, manual=None, fatigue=None, **extra):
        return choose_team(sub, number, pools(manual, **{key: extra.pop(key) for key in ('natives', 'notes')
                                                         if key in extra}),
                           dict(fatigue or {}), **extra)

    def test_strongest_team_everyone_can_still_field(self):
        self.assertIs(self.choose()[0].candidate, FIRE)
        self.assertIs(self.choose(fatigue={'Changli': 0})[0].candidate, ICE)  # 没读到的人当还有 1 点
        self.assertIs(self.choose(fatigue={'Changli': 0}, banned={'Carlotta'})[0].candidate, ELEC)
        job, notes = self.choose(fatigue={'Changli': 0, 'Zhezhi': 0, 'Yinlin': 0, 'Taoqi': 0})
        self.assertIsNone(job)
        self.assertEqual(notes, ('剩下的人凑不出队',))

    def test_resistance(self):
        job, notes = self.choose(resisted=(Elements.FIRE,))
        self.assertIs(job.candidate, ICE)
        self.assertEqual(notes, ('怪抗热熔, 换成不被抗的队',))
        self.assertIs(self.choose(resisted=(Elements.FIRE,), avoid_resist=False)[0].candidate, FIRE)
        # 能上的只剩热熔队: 照上, 写一句
        job, notes = self.choose(resisted=(Elements.FIRE,), fatigue={'Zhezhi': 0, 'Yinlin': 0, 'Taoqi': 0})
        self.assertIs(job.candidate, FIRE)
        self.assertEqual(notes, ('能上的队主C都是热熔属性, 照上',))

    def test_manual_pick(self):
        job, notes = self.choose(number=2, manual={sing(2): ELEC}, resisted=(Elements.ELECTRIC,))
        self.assertIs(job.candidate, ELEC)  # 指定的不管抗性
        self.assertTrue(job.manual)
        self.assertEqual(notes, ())
        self.assertIs(self.choose(number=1, manual={sing(2): ELEC})[0].candidate, FIRE)  # 指定的是别的队号
        job, notes = self.choose(number=2, manual={sing(2): ELEC}, fatigue={'Calcharo': 0})
        self.assertIs(job.candidate, FIRE)
        self.assertFalse(job.manual)
        self.assertIn('改成自动挑', notes[0])
        job, notes = self.choose(number=2, manual={sing(2): None})  # 指定的轴现在用不了
        self.assertIs(job.candidate, FIRE)
        self.assertEqual(notes, (MISSING_PICK,))
        # 挑了人的格子: 指定的轴没了改用这队分最高的 / 挑的人用不了, 配队时的提示带到日志里
        job, notes = self.choose(number=2, manual={sing(2): ELEC}, notes={sing(2): ('轴没了',)})
        self.assertIs(job.candidate, ELEC)
        self.assertEqual((notes, job.notes), (('轴没了',), ('轴没了',)))
        job, notes = self.choose(number=2, manual={sing(2): None}, notes={sing(2): ('你挑的人现在用不了',)})
        self.assertIs(job.candidate, FIRE)
        self.assertEqual(notes, ('你挑的人现在用不了',))

    def test_more_teams_with_fill(self):
        """有角色库和选项时照配队表同一套排: 现成的队用完了(疲劳用光), 剩下的人凑数接着打; 没开按定位凑不凑。"""
        roster = Roster()
        for name in FIRE.members + ICE.members + ('Jinhsi', 'Zani', 'Phoebe'):
            roster.set_owned(name)
        for form in list(roster.rover_forms):  # Roster() 默认四种漂泊者都有, 这里不要
            roster.set_rover_form(form, False)
        live = Pools(ranked=[FIRE, ICE], natives=[], manual={}, roster=roster, options=PlanOptions())
        # 出场顺序(12-11): 命座低、分低的先上垫分, 凑数的队先打, 最强的放最后
        job, _notes = choose_team(MATRIX_SINGULARITY, 1, live, {})
        self.assertEqual((job.entry.kind, set(job.entry.members)), (KIND_FILL, {'Jinhsi', 'Zani', 'Phoebe'}))
        # 定了还打几队(配队表的队数、「最多打几队」): 只在最强的这么多支里挑, 弱的先上
        self.assertIs(choose_team(MATRIX_SINGULARITY, 2, live, {}, remaining=2)[0].candidate, ICE)
        self.assertIs(choose_team(MATRIX_SINGULARITY, 3, live, {}, remaining=1)[0].candidate, FIRE)
        job, notes = choose_team(MATRIX_SINGULARITY, 3, live, {}, resisted=(Elements.FIRE,), remaining=1)
        self.assertEqual((job.candidate, notes), (ICE, ('怪抗热熔, 换成不被抗的队',)))
        # 稳态协议强的先上(强队一队就能全通)
        self.assertIs(choose_team(MATRIX_STABLE, 1, live, {})[0].candidate, FIRE)
        spent = {name: 0 for name in FIRE.members + ICE.members}
        job, _notes = choose_team(MATRIX_SINGULARITY, 3, live, spent)
        self.assertEqual((job.entry.kind, set(job.entry.members)), (KIND_FILL, {'Jinhsi', 'Zani', 'Phoebe'}))
        self.assertTrue(any_team_left(live, spent))
        # 选了「原代码」的格子和配队表一样只在内置标准队里挑, 不凑数
        live.manual = {sing(3): NATIVE_PICK}
        job, notes = choose_team(MATRIX_SINGULARITY, 3, live, spent)
        self.assertEqual((job, notes), (None, ('剩下的人凑不出内置代码的队',)))
        live.manual = {}
        spent.update(Jinhsi=0)
        self.assertFalse(any_team_left(live, spent))
        live.options = PlanOptions(allow_generic=False)
        spent.update(Jinhsi=1)
        self.assertFalse(any_team_left(live, spent))
        self.assertIsNone(choose_team(MATRIX_SINGULARITY, 3, live, spent)[0])

    def test_native_pick(self):
        job, _notes = self.choose(manual={sing(1): NATIVE_PICK})
        self.assertIs(job.candidate, HAVOC)
        self.assertTrue(job.native)
        job, notes = self.choose(manual={sing(1): NATIVE_PICK}, fatigue={'Taoqi': 0})
        self.assertIsNone(job)
        self.assertEqual(notes, ('剩下的人凑不出内置代码的队',))

    def test_stable_prefers_the_planned_teams(self):
        planned = (ICE, ELEC)
        self.assertIs(self.choose(sub=MATRIX_STABLE, preferred=planned)[0].candidate, ICE)
        self.assertIs(self.choose(sub=MATRIX_STABLE, preferred=planned, resisted=(Elements.ICE,))[0].candidate, ELEC)
        # 排好的都被抗: 别的队里有不被抗的就上那支
        job, notes = self.choose(sub=MATRIX_STABLE, preferred=planned, resisted=(Elements.ICE, Elements.ELECTRIC))
        self.assertIs(job.candidate, FIRE)
        self.assertEqual(notes, ('怪抗冷凝、导电, 换成不被抗的队',))
        # 排好的都上不了: 从全部里挑
        self.assertIs(self.choose(sub=MATRIX_STABLE, preferred=planned, banned={'Zhezhi', 'Baizhi'})[0].candidate,
                      FIRE)

    def test_follows_the_table(self):
        """按配队表打奇点扩张: 自动的格子也照表上那队打(12-30 用户反馈: 表上第 1 队是丹瑾/渊武/炽霞, 上场的是秋水/莫特斐/卡卡罗)。"""
        table = {1: ELEC, 2: ICE, 3: FIRE}
        for number, want in table.items():
            job, notes = self.choose(number, table=table, remaining=4 - number, resisted=(Elements.ELECTRIC,))
            self.assertIs(job.candidate, want)  # 怪抗也照表
            self.assertEqual((job.manual, notes), (False, ()))
        self.assertIs(self.choose(4, table=table)[0].candidate, FIRE)  # 表上没有这一队: 照旧现挑
        job, notes = self.choose(2, table=table, manual={sing(2): None})  # 指定的用不了、表上换成自动的: 照表, 提示带着
        self.assertEqual((job.candidate, notes), (ICE, (MISSING_PICK,)))
        job, _notes = self.choose(1, table={1: HAVOC, 2: FIRE}, manual={sing(1): NATIVE_PICK})
        self.assertEqual((job.candidate, job.native), (HAVOC, True))

    def test_table_team_cannot_field(self):
        """表上这队有人上不了: 现挑一队, 不动后面几队要用的人; 剩下的人凑不出就把后面的队提前。"""
        table = {1: ELEC, 2: FIRE, 3: ICE}
        job, notes = self.choose(1, table=table, fatigue={'Yinlin': 0})
        self.assertIs(job.candidate, HAVOC)  # 长离、珂莱塔的队更强, 但是后面要用
        self.assertEqual(notes, ('配队表上的卡卡罗/吟霖/白芷上不了(吟霖疲劳用光), 现挑一队',))
        self.assertIs(self.choose(1, table=table, fatigue={'Yinlin': 0}, remaining=2)[0].candidate, ICE)  # 第 3 队打不到
        job, notes = self.choose(1, table=table, fatigue={'Yinlin': 0, 'Taoqi': 0})
        self.assertIs(job.candidate, FIRE)
        self.assertEqual(notes[1:], ('后面几队用不着的人凑不出队, 把后面的队提前',))
        job, _notes = self.choose(1, table=table, fatigue={'Yinlin': 0, 'Taoqi': 0}, manual={sing(2): FIRE})
        self.assertIs(job.candidate, ICE)  # 先提自动的
        self.assertIs(self.choose(2, table=table, banned={'Changli'})[0].candidate, ELEC)  # 后面上不了的队不留人

    def test_table_gives_way_to_handpicked(self):
        """手选的队(后面的位置)和表上自动的队抢同一个人、他只剩 1 点: 留给手选的。"""
        shared = team('Jinhsi', 'Yinlin', 'Verina', score=60)
        table = {1: shared, 2: ELEC, 3: FIRE}
        self.assertIs(self.choose(1, table=table)[0].candidate, shared)  # 都是自动的: 照表
        job, notes = self.choose(1, table=table, manual={sing(2): ELEC})
        self.assertIs(job.candidate, ICE)
        self.assertEqual(notes, ('配队表上的今汐/吟霖/维里奈上不了(吟霖要留给后面手选的队), 现挑一队',))
        self.assertIs(self.choose(1, table=table, manual={sing(2): ELEC}, fatigue={'Yinlin': 2})[0].candidate, shared)
        rover = team(ROVER, 'Zhezhi', 'Verina', rover_form=Elements.ELECTRIC)
        job, notes = self.choose(1, table={1: rover}, rover_form=Elements.SPECTRO)
        self.assertIn('漂泊者现在不是导电形态', notes[0])

    def test_rover_form_and_spend(self):
        rover = team(ROVER, 'Zhezhi', 'Verina', rover_form=Elements.SPECTRO)
        self.assertTrue(can_field(rover, {}))
        self.assertTrue(can_field(rover, {}, rover_form=Elements.SPECTRO))
        self.assertFalse(can_field(rover, {}, rover_form=Elements.HAVOC))
        fatigue = {'Changli': 2, 'Mortefi': 1}
        spend(fatigue, FIRE.order)
        self.assertEqual(fatigue, {'Changli': 1, 'Mortefi': 0, 'Verina': 0})
        self.assertTrue(any_team_left(pools(), fatigue))
        self.assertFalse(any_team_left(pools(), {'Changli': 0, 'Zhezhi': 0, 'Yinlin': 0, 'Taoqi': 0}))

    def test_settle_unseen(self):
        """列表翻到底以后, 没看到能上的卡的人记 0(疲劳用光的卡灰着认不出); 有认不出的卡时同元素的人不下结论。"""
        element = {'Changli': Elements.FIRE, 'Zhezhi': Elements.ICE, 'Baizhi': Elements.ICE,
                   'Calcharo': Elements.ELECTRIC, ROVER: None}.get
        members = ['Changli', 'Zhezhi', 'Baizhi', 'Calcharo', ROVER]
        fatigue = {'Changli': 2}
        self.assertEqual(settle_unseen(fatigue, members, (), element), ['Zhezhi', 'Baizhi', 'Calcharo', ROVER])
        self.assertEqual(fatigue['Changli'], 2)
        fatigue = {'Changli': 2}
        # 有一张认不出的冷凝卡: 折枝、白芷可能就是它; 漂泊者现在什么形态不知道, 也不下结论
        self.assertEqual(settle_unseen(fatigue, members, {Elements.ICE}, element), ['Calcharo'])
        self.assertEqual(settle_unseen({}, members, {None}, element), [])  # 认不出的卡连元素都看不出
        # 看到了卡、疲劳数字没读出来的人不记 0(12-09 实机: 莫特斐的牌子沾了红头发的黄点, 读不出)
        fatigue = {'Changli': 2}
        self.assertEqual(settle_unseen(fatigue, members, (), element, seen={'Calcharo'}),
                         ['Zhezhi', 'Baizhi', ROVER])
        self.assertNotIn('Calcharo', fatigue)

    def test_templates_and_low_levels(self):
        levels = {'Lumi': 1, 'Youhu': 70, 'Douling': 90, ROVER: 1}
        order = ('Douling', 'Lumi', 'Xiangliyao')
        self.assertEqual(template_members(order, levels, 90), {'Lumi'})  # 相里要没读到等级: 用自己的
        self.assertEqual(template_members(order, levels, 90, LOW_SKIP), set())
        self.assertEqual(template_members(order, levels, 90, LOW_SKIP, chosen=('Douling',)), {'Douling'})
        self.assertEqual(template_members(('Youhu', 'Lumi'), levels, 60), {'Lumi'})
        self.assertEqual(template_members((ROVER, 'Lumi'), levels, 90, chosen=(ROVER,)), {'Lumi'})  # 漂泊者不换
        self.assertEqual(skipped_low(levels, 90), set())  # 用模板时谁都不划掉
        self.assertEqual(skipped_low(levels, 90, LOW_SKIP), {'Lumi', 'Youhu', ROVER})
        self.assertEqual(skipped_low(levels, 90, LOW_SKIP, chosen=('Youhu',)), {'Lumi', ROVER})
        # 不上场的当列表里没有: 挑队时跳过
        job, _notes = choose_team(MATRIX_SINGULARITY, 1, pools(), {}, banned=skipped_low({'Changli': 50}, 90, LOW_SKIP))
        self.assertIs(job.candidate, ICE)

    def test_parse_members(self):
        members = ['Yangyang', 'Taoqi', 'Mortefi', 'Lumi']
        self.assertEqual(parse_members('秧秧, 桃祈 莫特斐、秧秧', members), (('Yangyang', 'Taoqi', 'Mortefi'), ()))
        self.assertEqual(parse_members('灯灯，谁啊', members), (('Lumi',), ('谁啊',)))
        self.assertEqual(parse_members('', members), ((), ()))
        self.assertEqual(parse_members(None, members), ((), ()))

    def test_job_label(self):
        job = MatrixJob(MATRIX_SINGULARITY, 13, ICE)
        self.assertEqual(job.label, '奇点扩张 第 13 队')
        self.assertEqual(job.order, ('Carlotta', 'Zhezhi', 'ShoreKeeper'))
        self.assertEqual(job.team_label, '珂莱塔/折枝/守岸人')


def text(name, x=0.5, y=0.5, width=0.03, height=0.03, frame=(2560, 1440)):
    return SimpleNamespace(name=name, x=x * frame[0], y=y * frame[1], width=width * frame[0],
                           height=height * frame[1])


class BookAndDialogTest(unittest.TestCase):
    # 周期挑战页右边(1.png): 两块各一个「前往」
    PANEL = [text('稳态协议', 0.378, 0.178), text('稳态协议', 0.467, 0.259), text('当前进度', 0.475, 0.317),
             text('前往', 0.867, 0.318), text('奇点扩张', 0.378, 0.489), text('奇点扩张', 0.468, 0.57),
             text('前往', 0.867, 0.627), text('第3轮(5/5)', 0.635, 0.628)]

    def test_find_sub_go(self):
        for sub, y in ((MATRIX_SINGULARITY, 0.627), (MATRIX_STABLE, 0.318)):
            task = SimpleNamespace(ocr=lambda *args, **kwargs: self.PANEL, sub=sub)
            self.assertAlmostEqual(MatrixTask.find_sub_go(task).y / 1440, y)
        task = SimpleNamespace(ocr=lambda *args, **kwargs: self.PANEL[:4], sub=MATRIX_SINGULARITY)
        self.assertIsNone(MatrixTask.find_sub_go(task))

    def dialog(self, texts, confirm):
        clicks = []
        task = SimpleNamespace(ocr=lambda *args, **kwargs: texts, log_info=lambda message: None,
                               click_box=lambda box, after_sleep=0: clicks.append(box.name),
                               click_relative=lambda x, y, after_sleep=0: clicks.append((x, y)))
        return MatrixTask.handle_dialog(task, confirm), clicks

    def test_dialog_never_confirms_a_reset(self):
        reset = [text('提示', 0.25, 0.3), text('重新挑战并保存挑战结果后将重置当前队伍和当前队伍之后的所有记录，是', 0.25, 0.45),
                 text('取消', 0.32, 0.61), text('确认', 0.64, 0.61)]
        self.assertEqual(self.dialog(reset, confirm=True), (False, ['取消']))
        plain = [text('提示', 0.25, 0.3), text('是否出战', 0.4, 0.45), text('取消', 0.32, 0.61), text('确认', 0.64, 0.61)]
        self.assertEqual(self.dialog(plain, confirm=True), (True, ['确认']))
        self.assertEqual(self.dialog(plain, confirm=False), (False, ['取消']))
        # 认不出取消按钮: 点它的位置
        self.assertEqual(self.dialog([text('重置全部记录?', 0.4, 0.45)], confirm=True), (False, [DIALOG_CANCEL_POINT]))
        self.assertEqual(self.dialog([], confirm=True), (False, []))


class BuffTest(unittest.TestCase):
    def test_equipped_buff(self):
        def equipped(tags):
            task = SimpleNamespace(ocr=lambda *args, **kwargs: tags, width=2560)
            return MatrixTask.equipped_buff(task)

        self.assertEqual(equipped([text('已选择', 0.214, 0.182, width=0.044)]), 1)  # 6.png: 第一张右上角
        self.assertEqual(equipped([text('已选择', 0.214 + 0.2435 * 2, 0.182, width=0.044)]), 3)
        self.assertEqual(equipped([text('已达', 0.214 + 0.2435 * 3, 0.182, width=0.03)]), 4)  # 第 4 张露不全
        self.assertIsNone(equipped([]))

    TITLES = ('通用强化', '异常效应强化', '基础伤害强化', '谐度破坏强化')  # 12-09 这期

    def run_buff(self, choice, selectable, opened=True, filled=True, equipped=None, titles=(), known=(), default=1,
                 job=None, auto=False, cards=None, modes=None, last='', retry=False, aid=None):
        """choice: 配队表里这队单独选的(卡名 / 位置 / None); selectable: 点得上的位置; equipped: 这队本来装着的
        (「已选择」); titles: 这次读到的卡名; known: 上次读到的。点中的看边框(buff_pending)。
        auto: 全自动分析(job 给这队); cards: 这期存过的卡说明 {卡名: 说明}(None = 没有出分模型);
        modes: 切完模态面板上读到的; last: 这个位置上一次带的卡(重打时); retry: 重打这个位置。
        opened: 点几下方块才打得开增幅回路(True = 第一下, False = 打不开);
        aid: 还留着一组献祭的人, 用算力支援的结果(use_aid 的返回)。"""
        state = {'pending': None, 'page': PAGE_TEAM, 'opens': 0}
        clicks = []
        self.logs = []

        def click_relative(x, y, after_sleep=0):
            clicks.append(round(x, 3))
            index = min(range(4), key=lambda i: abs(BUFF_CARD_XS[i] - x)) + 1
            if abs(BUFF_CARD_XS[index - 1] - x) < 0.01 and index in selectable:
                state['pending'] = index

        def click_ref(x, y, after_sleep=0):
            state['opens'] += 1
            if opened is True or (opened and state['opens'] >= opened):
                state['page'] = PAGE_BUFF

        def click_box(box, after_sleep=0):
            clicks.append(box.name)
            state['page'] = PAGE_TEAM

        def send_key(key, after_sleep=0):
            clicks.append(key)
            state['page'] = PAGE_TEAM

        task = SimpleNamespace(
            click_ref=click_ref, click_relative=click_relative, click_box=click_box, send_key=send_key,
            wait_page=lambda predicate, time_out=0: Page(state['page']) if predicate(Page(state['page'])) else None,
            read_page=lambda: Page(state['page']), equipped_buff=lambda: equipped, to_normal_buffs=lambda: None,
            ocr=lambda *args, **kwargs: [text('确认', 0.87, 0.9)], next_frame=lambda: None,
            log_info=self.logs.append, sub=MATRIX_SINGULARITY, buff_choice=lambda job: choice,
            read_buff_titles=lambda: tuple(titles), buff_position=lambda: default,
            auto=auto, learn_cards=lambda titles: None, roster=None, templates_for=lambda order: (),
            modes_now=dict(modes or {}), code_of=lambda entry: '', buff_title=last,
            aid_groups=[] if aid is None else [('Roccia', 'Xiangliyao', 'Rebecca')],
            use_aid=lambda group=(): clicks.append('算力支援') or aid,
            season=None if cards is None else Season(enemies=(Enemy('怪'),), cards=dict(cards)),
            store=None if cards is None else MatrixStore(path='nul'))
        bind(task, 'pick_card', 'modes_in_use', 'keep_aid', 'open_buffs', 'confirm_buff')
        with mock.patch('src.task.MatrixTask.buff_slot_filled', return_value=filled), \
                mock.patch('src.task.MatrixTask.aid_in_slot', return_value=filled), \
                mock.patch('src.task.MatrixTask.buff_tab', return_value=None), \
                mock.patch('src.task.MatrixTask.buff_pending', side_effect=lambda frame: state['pending']), \
                mock.patch('src.task.MatrixTask.load_titles', return_value=tuple(known)):
            result = MatrixTask.set_buff(task, job, retry=retry), clicks
        self.buff_title, self.opens, self.card_ranking = task.buff_title, state['opens'], task.card_ranking
        return result

    def test_set_buff(self):
        x1, x2, x3, x4 = BUFF_CARD_XS
        self.assertEqual(self.run_buff(3, {1, 2, 3, 4}), ((True, ''), [x3, '确认']))
        # 第 3 张点不上: 顺延到第 4 张
        self.assertEqual(self.run_buff(3, {1, 2, 4}), ((True, ''), [x3, x4, '确认']))
        self.assertEqual(self.run_buff(4, {1}), ((True, ''), [x4, x1, '确认']))  # 到头了从第 1 张接着试
        # 要的就是这队装着的: 不点卡, 关掉
        self.assertEqual(self.run_buff(1, {1, 2, 3, 4}, equipped=1), ((True, ''), ['esc']))
        # 第 2 张点不上, 顺延到的第 3 张正好装着
        self.assertEqual(self.run_buff(2, {1, 4}, equipped=3), ((True, ''), [x2, 'esc']))
        self.assertEqual(self.run_buff(3, set()), ((False, '增幅回路一个都选不上'), [x3, x4, x1, x2, 'esc']))
        self.assertEqual(self.run_buff(3, {1, 2, 3, 4}, filled=False)[0], (False, '增幅回路没选上'))
        self.assertEqual(self.run_buff(3, {1, 2, 3, 4}, opened=False, filled=False)[0], (False, '打不开增幅回路'))
        self.assertEqual(self.opens, 2)  # 打不开再点一下

    def test_buff_aid(self):
        """该这队用算力支援: 用上了就不选普通的卡; 没用成照平常选; 不知道成没成停下。没轮到的队、重打都不去献祭。"""
        x1 = BUFF_CARD_XS[0]
        job = MatrixJob(MATRIX_SINGULARITY, 1, FIRE, aid=True)
        self.assertEqual(self.run_buff(None, {1}, job=job, aid=(True, '')), ((True, ''), ['算力支援']))
        self.assertEqual(self.buff_title, AID_TITLE)
        self.assertEqual(self.run_buff(None, {1}, job=job, aid=(False, '次数用完了')),
                         ((True, ''), ['算力支援', x1, '确认']))
        self.assertNotEqual(self.buff_title, AID_TITLE)
        self.assertEqual(self.run_buff(None, {1}, job=job, aid=(None, '不知道成没成')),
                         ((False, '不知道成没成'), ['算力支援']))
        self.assertEqual(self.run_buff(None, {1}, job=replace(job, aid=False), aid=(True, ''))[1], [x1, '确认'])
        self.assertEqual(self.run_buff(None, {1}, job=job)[1], [x1, '确认'])  # 没有留人
        self.assertEqual(self.run_buff(None, {1}, job=job, aid=(True, ''), retry=True)[1], [x1, '确认'])
        # 重打带着算力支援的位置: 不点开, 照用; 空了不拿普通的卡顶
        self.assertEqual(self.run_buff(None, {1}, job=job, last=AID_TITLE, retry=True), ((True, ''), []))
        self.assertEqual(self.buff_title, AID_TITLE)
        self.assertFalse(self.run_buff(None, {1}, job=job, last=AID_TITLE, retry=True, filled=False)[0][0])

    def test_buff_not_opened(self):
        """点了方块打不开增幅回路、方块里已经有卡: 照用; 重打这个位置时记上一次带的那张, 不是重打的不知道是哪张。
        第一下没打开、第二下打开了照常选。"""
        x1, x2, x3, x4 = BUFF_CARD_XS
        hsin = MatrixJob(MATRIX_SINGULARITY, 1, team('Hsin', 'Suoming', 'Lily'))
        self.assertEqual(self.run_buff(None, {1, 2, 3, 4}, opened=False, job=replace(hsin, card='基础伤害强化'),
                                       last='基础伤害强化', retry=True), ((True, ''), []))
        self.assertEqual(self.buff_title, '基础伤害强化')
        self.assertIn('没打开增幅回路, 方块里已经有了, 照用(这个位置上一次带的「基础伤害强化」)', self.logs)
        self.run_buff(None, {1, 2, 3, 4}, opened=False, job=replace(hsin, card='通用强化'), last='基础伤害强化',
                      retry=True)
        self.assertEqual(self.buff_title, '基础伤害强化')  # 装着的还是上一次那张
        self.assertTrue(self.logs[-1].endswith('要换的「通用强化」没换上'), self.logs[-1])
        self.run_buff(None, {1, 2, 3, 4}, opened=False, job=hsin, last='基础伤害强化')
        self.assertEqual(self.buff_title, '')
        self.assertEqual(self.run_buff(3, {1, 2, 3, 4}, opened=2, titles=self.TITLES), ((True, ''), [x3, '确认']))
        self.assertEqual((self.opens, self.buff_title), (2, '基础伤害强化'))

    def test_buff_by_title(self):
        x1, x2, x3, x4 = BUFF_CARD_XS
        # 存的是卡名: 在这次读到的卡里找第几张(换了位置也跟着走)
        self.assertEqual(self.run_buff('谐度破坏强化', {1, 2, 3, 4}, titles=self.TITLES), ((True, ''), [x4, '确认']))
        self.assertIn('增幅回路选了第 4 个「谐度破坏强化」', self.logs)
        moved = ('谐度破坏强化', '通用强化', '异常效应强化', '基础伤害强化')
        self.assertEqual(self.run_buff('谐度破坏强化', {1, 2, 3, 4}, titles=moved)[1], [x1, '确认'])
        # 换期了这期没有: 用默认
        self.assertEqual(self.run_buff('旧的强化', {1, 2, 3, 4}, titles=self.TITLES, default=2)[1], [x2, '确认'])
        self.assertIn('这期增幅回路里没有「旧的强化」, 用默认第 2 个', self.logs)
        # 这次一个卡名都没读出来: 照上次读到的位置
        self.assertEqual(self.run_buff('基础伤害强化', {1, 2, 3, 4}, known=self.TITLES)[1], [x3, '确认'])
        self.assertIn('没读出卡名, 照上次读到的位置选「基础伤害强化」', self.logs)
        # 没单独选: 默认第几个
        self.assertEqual(self.run_buff(None, {1, 2, 3, 4}, titles=self.TITLES, default=2)[1], [x2, '确认'])
        self.assertIn('增幅回路选了第 2 个「异常效应强化」', self.logs)
        self.assertEqual(self.buff_title, '异常效应强化')

    def test_buff_by_system(self):
        x1, x2, x3, x4 = BUFF_CARD_XS
        hsin = MatrixJob(MATRIX_SINGULARITY, 1, team('Hsin', 'Suoming', 'Lily'))  # 同奏 → 基础伤害强化
        self.assertEqual(self.run_buff(None, {1, 2, 3, 4}, titles=self.TITLES, job=hsin, auto=True)[1], [x3, '确认'])
        self.assertIn('这期的卡没读到说明, 按主C的体系选「基础伤害强化」', self.logs)
        self.assertEqual(self.buff_title, '基础伤害强化')
        hiyuki = MatrixJob(MATRIX_SINGULARITY, 1, team('Hiyuki', 'Lucilla', 'Suisui'))
        self.assertEqual(self.run_buff(None, {1, 2, 3, 4}, titles=self.TITLES, job=hiyuki, auto=True)[1],
                         [x2, '确认'])
        # 卡名一个没读出来照上次读到的
        self.assertEqual(self.run_buff(None, {1, 2, 3, 4}, known=self.TITLES, job=hiyuki, auto=True)[1],
                         [x2, '确认'])
        # 没有体系的队照「增幅回路选第几个」
        changli = MatrixJob(MATRIX_SINGULARITY, 1, team('Changli', 'Lupa', 'Brant'))
        self.assertEqual(self.run_buff(None, {1, 2, 3, 4}, titles=self.TITLES, job=changli, auto=True, default=4)[1],
                         [x4, '确认'])
        # 按配队表打(不是全自动分析)不按体系选: 配队表里单独选了的照选的, 没选的用默认第几个
        self.assertEqual(self.run_buff('谐度破坏强化', {1, 2, 3, 4}, titles=self.TITLES, job=hsin)[1],
                         [x4, '确认'])
        self.assertEqual(self.run_buff(None, {1, 2, 3, 4}, titles=self.TITLES, job=hsin, default=2)[1], [x2, '确认'])

    S18 = {  # 这期四张卡的说明(nanoka.cc 原文)
        '通用强化': '敌人受到伤害最终提升20%，受到共鸣解放伤害最终提升20%。',
        '异常效应强化': '角色附加异常效应时，使目标受到伤害最终提升25%，持续30秒；敌人受到霜渐效应伤害最终提升80%。',
        '基础伤害强化': '角色获得护盾时，伤害最终提升25%，持续2秒；声骸技能伤害最终提升65%；角色响应同奏时，造成伤害最终提升55%，持续30秒。',
        '谐度破坏强化': '角色附加谐度·偏移状态时，全队伤害最终提升25%，持续30秒。角色造成震谐伤害后，造成伤害最终提升30%，持续30秒。',
    }

    def test_buff_by_damage(self):
        """全自动分析: 这期存了卡的说明就按伤害构成算倍数挑, 日志写这队的伤害构成和排名; 重打比卡时带指定的那张。"""
        x1, x2, x3, x4 = BUFF_CARD_XS
        hsin = MatrixJob(MATRIX_SINGULARITY, 1, team('Hsin', 'Suoming', 'Lily'))
        self.assertEqual(self.run_buff(None, {1, 2, 3, 4}, titles=self.TITLES, job=hsin, auto=True, cards=self.S18)[1],
                         [x3, '确认'])
        picked = [log for log in self.logs if log.startswith('按伤害构成选增幅: 这队 共鸣技能')]
        self.assertEqual(len(picked), 1)
        self.assertTrue(picked[0].endswith('→ 选「基础伤害强化」'), picked[0])
        for members, position in ((('Aemeath', 'Linnai', 'Mornye'), x4), (('Hiyuki', 'Lucilla', 'Suisui'), x2),
                                  (('Changli', 'Mortefi', 'Verina'), x1)):
            job = MatrixJob(MATRIX_SINGULARITY, 1, team(*members))
            self.assertEqual(self.run_buff(None, {1, 2, 3, 4}, titles=self.TITLES, job=job, auto=True,
                                           cards=self.S18)[1], [position, '确认'], members)
        self.assertEqual(self.run_buff(None, {1, 2, 3, 4}, titles=self.TITLES, job=replace(hsin, card='通用强化'),
                                       auto=True, cards=self.S18)[1], [x1, '确认'])
        self.assertIn('这次换「通用强化」打, 和上一次比', self.logs)
        # 按定位凑的、凑数的固定选第一个: 辅助(洛瑟菈、穗穗)能挂效应也不选加效应的卡; 不留排名, 就不会换卡重打比
        hiyuki = team('Hiyuki', 'Lucilla', 'Suisui')
        for kind in (KIND_GENERIC, KIND_FILL):
            job = MatrixJob(MATRIX_SINGULARITY, 1, replace(hiyuki, entry=replace(hiyuki.entry, kind=kind)))
            self.assertEqual(self.run_buff(None, {1, 2, 3, 4}, titles=self.TITLES, job=job, auto=True, default=3,
                                           cards=self.S18)[1], [x1, '确认'], kind)
            self.assertEqual(self.card_ranking, [])
            self.assertEqual(self.buff_title, '通用强化')
        # 打得不差再打: 带的还是上一次那张
        self.assertEqual(self.run_buff(None, {1, 2, 3, 4}, titles=self.TITLES, job=replace(hsin, card='基础伤害强化'),
                                       auto=True, cards=self.S18, last='基础伤害强化')[1], [x3, '确认'])
        self.assertIn('这次照样带「基础伤害强化」', self.logs)
        # 这期的卡没存说明: 照主C体系
        self.assertEqual(self.run_buff(None, {1, 2, 3, 4}, titles=self.TITLES, job=hsin, auto=True, cards={})[1],
                         [x3, '确认'])
        self.assertIn('这期的卡没读到说明, 按主C的体系选「基础伤害强化」', self.logs)

    def test_buff_follows_the_mode(self):
        """爱弥斯用哪个模态就带哪张: 爱达千聚爆 → 异常效应, 爱琳莫震谐 → 谐度破坏; 模态没切成的照面板上实际的选。"""
        x1, x2, x3, x4 = BUFF_CARD_XS
        denia = MatrixJob(MATRIX_SINGULARITY, 1, team('Aemeath', 'Denia', 'Chisa'))
        linnai = MatrixJob(MATRIX_SINGULARITY, 1, team('Aemeath', 'Linnai', 'Mornye'))
        by_mode = '→ 选「异常效应强化」(爱弥斯(聚爆)、达妮娅(聚爆), 先带模态对应的)'
        for job, modes, cards, position in (
                (denia, {'Aemeath': '聚爆', 'Denia': '聚爆'}, self.S18, x2), (denia, {}, {}, x2),
                (linnai, {'Aemeath': '震谐', 'Linnai': '震谐'}, self.S18, x4), (linnai, {}, {}, x4),
                (linnai, {'Aemeath': '聚爆', 'Linnai': '震谐'}, self.S18, x2), (linnai, {'Aemeath': '聚爆'}, {}, x2)):
            self.assertEqual(self.run_buff(None, {1, 2, 3, 4}, titles=self.TITLES, job=job, auto=True, cards=cards,
                                           modes=modes)[1], [position, '确认'], (job.team_label, modes))
            if job is denia and cards:
                self.assertTrue(any(log.endswith(by_mode) for log in self.logs), self.logs)

    def test_learn_cards(self):
        """每期第一次读卡的说明: 拆得出效果的存进这期(学习文件), 日志写拆成什么; 这次读过的(没读出来的也算)不再读。"""
        boxes = [text('敌人受到伤害最终提升20%，受到共鸣', 0.099, 0.47, width=0.1),
                 text('解放伤害最终提升20%', 0.099, 0.50, width=0.1), text('看不懂的字', 0.342, 0.47, width=0.1)]
        season = Season(enemies=(Enemy('怪'),))
        store = MatrixStore([season], path='nul')
        saved, logs, reads = [], [], []
        store.save = lambda: saved.append(dict(season.cards))
        task = SimpleNamespace(store=store, season=season, cards_read=set(), width=2560, log_info=logs.append,
                               ocr=lambda *args, **kwargs: reads.append(1) or boxes, capture=lambda tag: None,
                               next_frame=lambda: np.zeros((1440, 2560, 3), np.uint8))
        MatrixTask.learn_cards(task, ('通用强化', '异常效应强化', '', ''))
        self.assertEqual(season.cards, {'通用强化': '敌人受到伤害最终提升20%，受到共鸣解放伤害最终提升20%'})
        self.assertEqual(len(saved), 1)
        self.assertIn('增幅回路「通用强化」: 全队全部伤害+20%; 全队共鸣解放伤害+20%', logs)
        self.assertTrue(any('「异常效应强化」的说明没读出来' in log for log in logs), logs)
        MatrixTask.learn_cards(task, ('通用强化', '异常效应强化', '', ''))
        self.assertEqual(len(reads), 1)

    def test_read_buff_titles(self):
        def title(name, center, width=0.08):
            return text(name, center - width / 2, 0.40, width=width)

        boxes = [title('通用強化', 0.149, 0.06), title('異常效应强化', 0.392), title('基础伤害强化', 0.637)]  # 第 4 张没读出
        saved = []
        read = []
        task = SimpleNamespace(ocr=lambda *args, **kwargs: read.append(args) or boxes, width=2560, sub=MATRIX_SINGULARITY,
                               next_frame=lambda: np.zeros((1440, 2560, 3), np.uint8))
        with mock.patch('src.task.MatrixTask.save_titles', side_effect=lambda sub, titles: saved.append((sub, titles))):
            titles = MatrixTask.read_buff_titles(task)
        self.assertEqual(titles, ('通用强化', '异常效应强化', '基础伤害强化', ''))
        self.assertEqual(saved, [(MATRIX_SINGULARITY, titles)])
        with mock.patch('src.task.MatrixTask.save_titles'), \
                mock.patch('src.task.MatrixTask.buff_tab', return_value=BUFF_TAB_NORMAL):
            MatrixTask.read_buff_titles(task)  # 有页签的新版式, 卡名那一行往下挪
        self.assertEqual(read, [BUFF_TITLE_BOX, BUFF_TABBED_TITLE_BOX])

    def test_leaves_the_special_buffs(self):
        """停在「特殊回路」(要另搭三个五星的疲劳)就切回「通常回路」; 别的不点。"""
        clicks = []
        task = SimpleNamespace(next_frame=lambda: None, click_relative=lambda x, y, after_sleep=0: clicks.append((x, y)))
        for tab in (None, BUFF_TAB_NORMAL, BUFF_TAB_SPECIAL):
            with mock.patch('src.task.MatrixTask.buff_tab', return_value=tab):
                MatrixTask.to_normal_buffs(task)
        self.assertEqual(clicks, [BUFF_NORMAL_TAB_POINT])

    def test_buff_choice_follows_the_team(self):
        settings = {'matrix_buffs': {team_key(MATRIX_SINGULARITY, FIRE.members): '通用强化'}}
        task = SimpleNamespace(settings=settings, sub=MATRIX_SINGULARITY, auto=False)
        self.assertEqual(MatrixTask.buff_choice(task, MatrixJob(MATRIX_SINGULARITY, 15, FIRE)), '通用强化')
        self.assertIsNone(MatrixTask.buff_choice(task, MatrixJob(MATRIX_SINGULARITY, 15, ICE)))
        task.sub = MATRIX_STABLE  # 稳态协议另存
        self.assertIsNone(MatrixTask.buff_choice(task, MatrixJob(MATRIX_STABLE, 1, FIRE)))

    def test_auto_ignores_the_page(self):
        """12-31 用户: 全自动分析不看页面上的设置, 都按自己的推理来: 手选的增幅、默认第几个、避不避怪抗。"""
        task = SimpleNamespace(settings={'matrix_buffs': {team_key(MATRIX_SINGULARITY, FIRE.members): '通用强化'}},
                               sub=MATRIX_SINGULARITY, CONFIG_BUFF=MatrixTask.CONFIG_BUFF,
                               CONFIG_RESIST=MatrixTask.CONFIG_RESIST,
                               config={MatrixTask.CONFIG_BUFF: 3, MatrixTask.CONFIG_RESIST: False})
        for auto, choice, position, resist in ((False, '通用强化', 3, False), (True, None, 1, True)):
            task.auto = auto
            self.assertEqual(MatrixTask.buff_choice(task, MatrixJob(MATRIX_SINGULARITY, 15, FIRE)), choice)
            self.assertEqual(MatrixTask.buff_position(task), position)
            self.assertEqual(MatrixTask.avoid_resisted(task), resist)


def model_task(auto, rehearsal=False, sub=MATRIX_SINGULARITY):
    """matrix_state 用的假 task: 读这期的怪、共鸣者强化、进度都是假的, 读了什么、记进学习文件什么都记在 reads 里。"""
    reads = []
    season = Season(enemies=tuple(Enemy(f'怪{index}') for index in range(5)))  # 共鸣者强化还没读过
    store = SimpleNamespace(add=lambda record: reads.append(('add', record)), save=lambda: None)
    task = SimpleNamespace(
        sub=sub, auto=auto, store=store, season=None, pending=None, start_progress=None, fixed_lineups=[ICE],
        config={MatrixTask.CONFIG_REHEARSAL: rehearsal, MatrixTask.CONFIG_RESIST: True},
        CONFIG_REHEARSAL=MatrixTask.CONFIG_REHEARSAL,
        CONFIG_RESIST=MatrixTask.CONFIG_RESIST, log_info=lambda message: reads.append(('log', message)),
        read_season=lambda: reads.append('season') or season,
        read_progress=lambda info: reads.append('progress') or Progress(2, 1, 0.5), templates_for=lambda members: (),
        code_of=lambda entry: '')
    return bind(task, 'reads_model', 'retry_limit', 'check_progress', 'finish_pending', 'flush_pending',
                'avoid_resisted'), reads


def steps_of(reads):
    return [read for read in reads if isinstance(read, str)]


class ModelStyleTest(unittest.TestCase):
    """奇点扩张两种打法都读怪、记分给出分模型学(12-14 用户要的: 按配队表打的时候也顺便读); 只有全自动分析拿模型挑队、重打。"""

    def test_plan_style_reads_for_learning(self):
        task, reads = model_task(auto=False)
        state = MatrixTask.matrix_state(task, TeamInfo(1))
        self.assertEqual(state.progress, Progress(2, 1, 0.5))
        self.assertIs(state.fixed, task.fixed_lineups)  # 同一个主C换上的标准队, 一次跑的几队共用
        self.assertEqual(task.start_progress, Progress(2, 1, 0.5))  # 打完拿它记这队从哪打起
        self.assertEqual(steps_of(reads), ['season', 'progress'])
        self.assertEqual(MatrixTask.retry_limit(task), 0)  # 不重打

    def test_plan_style_rehearsal_reads_nothing(self):
        """按配队表只编队不开打: 不开打没东西学, 不读; 全自动分析要拿它挑队, 照读。"""
        task, reads = model_task(auto=False, rehearsal=True)
        self.assertIsNone(MatrixTask.matrix_state(task, TeamInfo(1)))
        self.assertEqual(reads, [])
        task, reads = model_task(auto=True, rehearsal=True)
        self.assertIsNotNone(MatrixTask.matrix_state(task, TeamInfo(1)))
        self.assertEqual(steps_of(reads), ['season', 'progress'])
        self.assertEqual(MatrixTask.retry_limit(task), 4)

    def test_records_know_everyones_chains(self):
        """打完记下全队的命座(限定五星的, 0 链不写); 12-16 以前只记了主C的, 读出学习文件时队友的按现在的补上。"""
        roster = Roster(owned={'Augusta': {'chain': 2}, 'Iuno': {'chain': 0}, 'ShoreKeeper': {'chain': 2},
                               'Verina': {'chain': 6}})
        season = Season(enemies=(Enemy('怪'),))
        task = bind(SimpleNamespace(season=season, roster=roster, buff_title='通用强化', modes_now={}, fallen=False,
                                    templates_for=lambda members: (), fight_code='abc'), 'modes_in_use', 'fight_record')
        for members, chain, chains in ((('Iuno', 'ShoreKeeper', 'Augusta'), 2, {'Augusta': 2, 'ShoreKeeper': 2}),
                                       (('Verina', 'Iuno', 'Augusta'), 2, {'Augusta': 2}),
                                       (('Verina', 'Iuno', 'Zani'), 0, {})):
            record = task.fight_record(MatrixJob(MATRIX_SINGULARITY, 1, team(*members)),
                                       MatrixResult(8301, 20000, 1, 2, 5), Progress(1, 0, 1.0))
            self.assertEqual((record.chain, record.chains, record.points), (chain, chains, 8301))
            self.assertEqual(record.code, 'abc')  # 这局用的代码的指纹

        old = FightRecord('期', ('Iuno', 'ShoreKeeper', 'Augusta'), Progress(1, 0, 1.0), 8301, chain=1)
        task, _reads = model_task(auto=True)
        task.store, task.roster = None, roster
        with mock.patch.object(MatrixStore, 'load', return_value=MatrixStore(records=[old], path='nul')):
            MatrixTask.matrix_state(task, TeamInfo(1))
        self.assertEqual(old.chains, {'Augusta': 1, 'ShoreKeeper': 2})

    def test_stable_reads_nothing(self):
        for auto in (False, True):
            task, reads = model_task(auto=auto, sub=MATRIX_STABLE)
            self.assertIsNone(MatrixTask.matrix_state(task, TeamInfo(1)))
            self.assertEqual(reads, [])
            self.assertEqual(MatrixTask.retry_limit(task), 0)

    def test_read_error_drops_this_team(self):
        """读进度出错: 这队不沿用上一队开打时的进度(打完不记), 上一队不知道打到哪、只记得分; 点了停止照样停。"""
        for auto in (False, True):
            task, reads = model_task(auto=auto)
            task.season = Season(enemies=tuple(Enemy(f'怪{index}') for index in range(5)), boosts={})
            previous = SimpleNamespace(start=Progress(1, 0, 1.0), points=4680.0, end=None)
            task.pending, task.start_progress = previous, Progress(1, 0, 1.0)
            task.read_progress = mock.Mock(side_effect=ValueError('读坏了'))
            self.assertIsNone(MatrixTask.matrix_state(task, TeamInfo(1)))
            self.assertIsNone(task.start_progress)
            self.assertIsNone(task.pending)
            self.assertIn(('add', previous), reads)
            self.assertIsNone(previous.end)
            said = [message for kind, message in (read for read in reads if isinstance(read, tuple)) if kind == 'log']
            self.assertIn('这队照命座低的先上挑' if auto else '这队打完不记给出分模型学', said[-1])
            task.read_progress = mock.Mock(side_effect=TaskDisabledException())
            with self.assertRaises(TaskDisabledException):
                MatrixTask.matrix_state(task, TeamInfo(1))


class MatrixBuffsTest(unittest.TestCase):
    """每队选哪张增幅回路: 按队里的人存, 存卡名(读到过的话), 换期对不上用默认。"""

    def test_team_key(self):
        self.assertEqual(team_key(MATRIX_SINGULARITY, ('Hsin', 'Rover', 'Douling'), Elements.ELECTRIC),
                         f'{MATRIX_SINGULARITY}|Douling+Hsin+Rover@ELECTRIC')
        self.assertEqual(team_key(MATRIX_SINGULARITY, ('Suoming', 'Hsin', 'Lily'), Elements.ELECTRIC),
                         team_key(MATRIX_SINGULARITY, ('Hsin', 'Lily', 'Suoming')))  # 没漂泊者不带形态
        self.assertNotEqual(team_key(MATRIX_STABLE, ('Hsin',)), team_key(MATRIX_SINGULARITY, ('Hsin',)))

    def test_stored_choices(self):
        key = team_key(MATRIX_SINGULARITY, FIRE.members)
        options = {'matrix_buffs': {key: '異常效应強化', 'a': 0, 'b': 5, 'c': True, 'd': 'abc', 'e': 3}}
        self.assertEqual(stored_choice(options, MATRIX_SINGULARITY, FIRE.members), '异常效应强化')
        changed = with_choice(options, 'f', 2)
        self.assertEqual(changed, {key: '异常效应强化', 'e': 3, 'f': 2})  # 坏的项去掉
        self.assertEqual(with_choice({'matrix_buffs': changed}, key, None), {'e': 3, 'f': 2})  # None = 改回默认
        self.assertEqual(len(options['matrix_buffs']), 6)  # 给的是新字典
        self.assertIsNone(stored_choice({'matrix_buffs': 'broken'}, MATRIX_SINGULARITY, FIRE.members))

    def test_titles_and_matching(self):
        self.assertEqual(clean_title(' 異常效应強化。'), '异常效应强化')
        titles = ('通用强化', '异常效应强化', '基础伤害强化', '谐度破坏强化')
        self.assertEqual(find_title(titles, '基础伤害强化'), 3)
        self.assertEqual(find_title(titles, '異常效应強化'), 2)
        self.assertEqual(find_title(titles, '谐度破环强化'), 4)  # OCR 认错一个字
        self.assertIsNone(find_title(titles, '护盾强化'))
        self.assertIsNone(find_title(('甲强化', '乙强化', '', ''), '丙强化'))  # 两张一样像: 不猜
        self.assertIsNone(find_title((), '通用强化'))

    def test_resolve(self):
        titles = ('通用强化', '异常效应强化', '基础伤害强化', '谐度破坏强化')
        self.assertEqual(resolve(3, titles, 1), (3, ''))
        self.assertEqual(resolve(None, titles, 2), (2, ''))
        self.assertEqual(resolve('通用强化', titles, 2), (1, ''))
        self.assertEqual(resolve('旧的强化', titles, 2), (2, '这期增幅回路里没有「旧的强化」, 用默认第 2 个'))
        self.assertEqual(resolve('通用强化', ('', '', '', ''), 2), (2, '没读出卡名, 「通用强化」用默认第 2 个'))

    def test_titles_cache(self):
        import tempfile
        from datetime import datetime
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'cache' / 'matrix_buffs.json'
            self.assertEqual(load_titles(MATRIX_SINGULARITY, path), ())
            when = datetime(2026, 12, 9, 10, 0)
            self.assertTrue(save_titles(MATRIX_SINGULARITY, ('通用強化', '异常效应强化', '基础伤害强化', '谐度破坏强化'),
                                        path, when))
            self.assertFalse(save_titles(MATRIX_SINGULARITY, ('通用强化', '', '', ''), path, when))  # 没变不写
            self.assertFalse(save_titles(MATRIX_STABLE, ('', '', '', ''), path, when))  # 一个都没读出不写
            self.assertTrue(save_titles(MATRIX_SINGULARITY, ('', '', '新的强化', ''), path, when))  # 读不出的沿用上次
            self.assertEqual(load_titles(MATRIX_SINGULARITY, path), ('通用强化', '异常效应强化', '新的强化', '谐度破坏强化'))
            self.assertEqual(load_titles(MATRIX_STABLE, path), ())
            path.write_text('{broken', encoding='utf-8')
            self.assertEqual(load_titles(MATRIX_SINGULARITY, path), ())


class SetupTeamTest(unittest.TestCase):
    """编队时有人疲劳用光(列表里是红「⚡0」)或者找不到: 记下来, 重新挑一队。"""

    def make(self, outcomes, circles_ok=True, levels=None, low=LOW_TEMPLATE, score=0):
        calls = []
        outcomes = iter(outcomes)
        task = SimpleNamespace(
            sub=MATRIX_SINGULARITY, auto=False, pools=pools(), fatigue={}, banned=set(), rover_form=None, scanned=True,
            planned={}, aid_groups=[], config=level_config(low=low, **{MatrixTask.CONFIG_RESIST: True}),
            avoid_resisted=lambda: True, name='自动矩阵', levels=dict(levels or {}), chosen=(),
            **LEVEL_ATTRS,
            read_page=lambda: Page(PAGE_TEAM), info_set=lambda *args: None,
            log_info=lambda message: calls.append(('log', message)),
            read_team_info=lambda: TeamInfo(number=4, resisted=(Elements.FIRE,)), matrix_state=lambda info: None,
            read_left_panel=lambda: (1000, score),
            read_circles=lambda: (None, None, None), open_list=lambda: True, close_list=lambda: calls.append('esc'),
            confirm_list=lambda: calls.append('确定') or True,
            check_circles=lambda job: (circles_ok, '' if circles_ok else '编队页上是 空 / 空 / 空'),
            set_modes=lambda job: calls.append(('modes', job.order)) or (True, ''),
            set_buff=lambda job: calls.append(('buff', job.order)) or (True, ''),
            capture=lambda tag: None, preferred=lambda number: (), target_score=lambda: 0, table={},
            coco_job=lambda job, label: job,
            settle_table_aids=lambda number, index: None, with_table_aid=lambda job: job,
            record_label=lambda label, status, reason='', team='': calls.append((label, status, reason)),
            record=lambda job, status, reason='': calls.append((job.label, status, reason)))

        def select_members(order, filled=3):
            calls.append(('select', order))
            ok, reason, again, update = next(outcomes)
            task.fatigue.update(update)
            return ok, reason, again

        task.select_members = select_members
        return bind(task, *LEVEL_METHODS, 'remaining_teams', 'table_rows', 'change_members'), calls

    def test_table_is_followed(self):
        """按配队表打奇点扩张: 上表上那一队(编队页读到第 4 队); 设了「总积分到多少就停」要强的先上: 只照手选的。"""
        task, _calls = self.make([(True, '', False, {})] * 3)
        task.table = {4: HAVOC, 5: ICE}
        self.assertIs(MatrixTask.setup_team(task, 1).candidate, HAVOC)
        task.target_score = lambda: 58000
        self.assertEqual(task.table_rows(), {})
        self.assertIs(MatrixTask.setup_team(task, 1).candidate, ICE)  # 怪抗热熔
        task.pools = pools({sing(5): ICE})
        self.assertEqual(task.table_rows(), {5: ICE})
        self.assertIs(MatrixTask.setup_team(task, 1).candidate, ELEC)

    def test_prepare_table(self):
        """开打前照「自动打本」页存的设置把奇点扩张的表排好(和页面上一样); 全自动分析不照表。"""
        from src.endgame.planner import plan_matrix, team_value
        from src.endgame.settings import OPTIONS_DEFAULT, STYLE_AUTO, plan_options, with_mode_style
        roster = Roster()
        for name in FIRE.members + ICE.members + ELEC.members:
            roster.set_owned(name)
        for form in list(roster.rover_forms):
            roster.set_rover_form(form, False)
        entries = [candidate.entry for candidate in (FIRE, ICE, ELEC)]
        group = ['Roccia', 'Xiangliyao', 'Phoebe']
        settings = dict(OPTIONS_DEFAULT, manual_teams={sing(1): team_value(FIRE.members)}, matrix_teams={
            MATRIX_SINGULARITY: 3}, matrix_aids={sing(1): group, sing(2): group[:2]})  # 第 2 队存坏了
        for style in (None, STYLE_AUTO):
            if style:
                settings['mode_options'] = with_mode_style(settings, MODE_MATRIX, style)
            logs = []
            task = SimpleNamespace(config={}, log_info=logs.append, CONFIG_TEMPLATES=MatrixTask.CONFIG_TEMPLATES,
                                   sub_to_run=lambda options: MATRIX_SINGULARITY)
            with mock.patch('src.task.MatrixTask.load_settings', return_value=settings), \
                    mock.patch('src.task.MatrixTask.load_roster', return_value=roster), \
                    mock.patch('src.task.MatrixTask.build_catalog', return_value=entries):
                MatrixTask.prepare(task)
            if style:
                self.assertEqual((task.table, task.table_aids), ({}, {}))
                continue
            self.assertEqual(task.table_aids, {1: tuple(group)})
            shown = plan_matrix(entries, roster, plan_options(settings, MODE_MATRIX))
            self.assertEqual({number: team.members for number, team in task.table.items()},
                             {pick.key[2]: pick.candidate.members for pick in shown.picks})
            self.assertEqual(task.table[1].members, FIRE.members)
            self.assertEqual(len(task.table), 3)
            self.assertRegex(next(line for line in logs if line.startswith('照配队表打')),
                             r'^照配队表打: 1 [^,]*长离[^,]*\(手选\), 2 [^,(]*, 3 [^,(]*$')

    @staticmethod
    def steps(calls):
        return [call for call in calls if not (isinstance(call, tuple) and call[0] == 'log')]

    def test_exhausted_member_then_next_team(self):
        task, calls = self.make([(False, '珂莱塔疲劳用光了', True, {'Carlotta': 0}), (True, '', False, {})])
        job = MatrixTask.setup_team(task, 1)
        self.assertIs(job.candidate, ELEC)  # 怪抗热熔: 先挑冷凝队, 珂莱塔用光了换导电队
        self.assertEqual(job.number, 4)
        self.assertEqual(self.steps(calls), [('select', ICE.order), 'esc', ('select', ELEC.order), '确定',
                                             ('modes', ELEC.order), ('buff', ELEC.order)])

    def test_mode_not_set_stops(self):
        """轴写明的模态切不到: 这队不打, 停下。"""
        task, calls = self.make([(True, '', False, {})])
        task.set_modes = lambda job: (False, '心没切到电磁模态')
        self.assertIsNone(MatrixTask.setup_team(task, 1))
        self.assertEqual(self.steps(calls)[-1], ('奇点扩张 第 4 队', '失败', '心没切到电磁模态'))
        self.assertNotIn('buff', [call[0] for call in self.steps(calls)])

    def test_team_with_a_record_is_not_fought_again(self):
        """编队页「当前队伍得分」不是 0 = 这一队打过了(结算页点返回回来的), 再点前往是重打: 不编不打。"""
        task, calls = self.make([], score=673)
        self.assertIsNone(MatrixTask.setup_team(task, 1))
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][:2], ('奇点扩张 第 4 队', '失败'))
        self.assertIn('已经有记录', calls[0][2])
        task, calls = self.make([(True, '', False, {})], score=None)  # 读不出来照常编
        self.assertIsNotNone(MatrixTask.setup_team(task, 1))
        task, calls = self.make([(True, '', False, {})], score=8)  # 0 误读成 8: 照常编
        self.assertIsNotNone(MatrixTask.setup_team(task, 1))

    def test_plan_style_does_not_choose_by_model(self):
        """按配队表: 读到的怪和进度只记下来学, 挑队不拿它(照原来的规矩); 全自动分析才拿来排先后。"""
        state = object()
        for auto in (False, True):
            task, _calls = self.make([(True, '', False, {})])
            task.auto, task.matrix_state = auto, lambda info: state
            seen = []

            def spy(*args, **kwargs):
                seen.append(kwargs.get('state'))
                return choose_team(*args, **{**kwargs, 'state': None})

            with mock.patch('src.task.MatrixTask.choose_team', side_effect=spy):
                self.assertIs(MatrixTask.setup_team(task, 1).candidate, ICE)
            self.assertEqual(seen, [state if auto else None])

    def test_gives_up(self):
        task, calls = self.make([(False, '点卡没进队', False, {})])
        self.assertIsNone(MatrixTask.setup_team(task, 1))
        self.assertEqual(calls[-1], ('奇点扩张 第 4 队', '失败', '点卡没进队'))
        # 圆圈对不上: 同一队重编一次, 还不对就停
        task, calls = self.make([(True, '', False, {}), (True, '', False, {})], circles_ok=False)
        self.assertIsNone(MatrixTask.setup_team(task, 1))
        self.assertEqual([call for call in calls if call[0] == 'select'], [('select', ICE.order)] * 2)
        self.assertEqual(calls[-1], ('奇点扩张 第 4 队', '失败', '编队页上是 空 / 空 / 空'))
        # 谁都上不了
        task, calls = self.make([])
        task.fatigue.update({'Changli': 0, 'Zhezhi': 0, 'Yinlin': 0, 'Taoqi': 0})
        self.assertIsNone(MatrixTask.setup_team(task, 1))
        self.assertEqual(self.steps(calls), ['esc', ('奇点扩张 第 4 队', '失败', '剩下的人凑不出队')])

    def test_missed_clicks_form_the_same_team_again(self):
        """点击没点上(点的人没进队、页签切不到、确定没点动、列表没打开): 同一队重新编一次, 还不行才停(2027-01-01 反馈)。"""
        missed = (False, '点折枝的卡没进队', SAME_TEAM, {})
        task, calls = self.make([missed, (True, '', False, {})])
        self.assertIs(MatrixTask.setup_team(task, 1).candidate, ICE)
        self.assertEqual(self.steps(calls), [('select', ICE.order), 'esc', ('select', ICE.order), '确定',
                                             ('modes', ICE.order), ('buff', ICE.order)])
        self.assertIn(('log', '奇点扩张 第 4 队: 点折枝的卡没进队, 这一队重新编一次'), calls)
        task, calls = self.make([missed, missed])
        self.assertIsNone(MatrixTask.setup_team(task, 1))
        self.assertEqual(self.steps(calls), [('select', ICE.order), 'esc'] * 2 + [
            ('奇点扩张 第 4 队', '失败', '点折枝的卡没进队')])
        # 重新编的那次发现有人疲劳用光: 照样换一队
        task, calls = self.make([missed, (False, '珂莱塔疲劳用光了', True, {'Carlotta': 0}), (True, '', False, {})])
        self.assertIs(MatrixTask.setup_team(task, 1).candidate, ELEC)

    def test_missed_confirm_and_list(self):
        """「确定」没点动: 还在角色编队页才按 esc(已经回到编队页再按会把它也关掉), 再重新编一次; 列表没打开也再开一次。"""
        for page, back in ((PAGE_LIST, ['esc']), (PAGE_TEAM, [])):
            task, calls = self.make([(True, '', False, {})] * 2)
            answers, pages = iter([False, True]), iter([PAGE_TEAM, page])
            task.confirm_list = lambda: calls.append('确定') or next(answers)
            task.read_page = lambda: Page(next(pages))
            self.assertIs(MatrixTask.setup_team(task, 1).candidate, ICE)
            self.assertEqual(self.steps(calls), [('select', ICE.order), '确定', *back, ('select', ICE.order), '确定',
                                                 ('modes', ICE.order), ('buff', ICE.order)])
        for opened, formed in (([False, True], True), ([False, False], False)):
            task, calls = self.make([(True, '', False, {})])
            answers = iter(opened)
            task.open_list = lambda: next(answers)
            self.assertEqual(MatrixTask.setup_team(task, 1) is not None, formed)
        self.assertEqual(self.steps(calls), [('奇点扩张 第 4 队', '失败', '打不开角色编队页')])

    def test_low_level_members(self):
        """没练的(卡上自己的等级低于 90): 默认上场从模板角色里选(日志写出来); 设成不上场就换一队。"""
        task, calls = self.make([(True, '', False, {})], levels={'Zhezhi': 50, 'Carlotta': 90})
        self.assertIs(MatrixTask.setup_team(task, 1).candidate, ICE)
        self.assertIn(('log', '奇点扩张 第 4 队: 从模板角色里选 折枝(自己 50 级)'), calls)
        task, calls = self.make([(True, '', False, {})], levels={'Zhezhi': 50}, low=LOW_SKIP)
        self.assertIs(MatrixTask.setup_team(task, 1).candidate, ELEC)  # 冷凝队有折枝: 跳过
        self.assertFalse(any(isinstance(call, tuple) and '模板' in str(call[1]) for call in calls))


def card(name, value=1, exhausted=False, element=None, level=90, selected=False):
    return SimpleNamespace(name=name, value=value, insufficient=exhausted, element=element, card_left=142,
                           card_top=280, level=level, selected=selected)


class NameOffset(str):
    """拿名字当卡的位置(假画面按名字认是哪张卡)。"""
    def __truediv__(self, other):
        return str(self)


class ScanListTest(unittest.TestCase):
    """读疲劳和等级: 切到「角色选择」页签、点滚动条回到顶、一页页往下翻(不用滚轮), 翻到底以后列表上没看到的人记 0。"""
    PAGES = [  # (这页的卡, 滑块上下沿)
        # 队里装着模板釉瑚(金框、Lv.90, 排最前面); 原来的釉瑚(70 级)在后面
        ([card('Youhu', 1, selected=True), card('Changli', 2), card('Mortefi', 1, level=50),
          card('', element=Elements.ICE)], (269, 568)),
        ([card('Mortefi', 1, level=50), card('Verina', None, level=None), card('Youhu', 1, level=70)],
         (449, 748)),  # 维里奈这页疲劳、等级都没读出来
        ([card('Verina', 1, level=1), card('Carlotta', exhausted=True)], (896, 1195)),  # 到底了
    ]

    def run_scan(self, pages, start=2, tab_ok=True):
        state = {'page': start}
        clicks, logs, tabs, levels_read = [], [], [], []

        def click_ref(x, y, after_sleep=0):
            clicks.append((x, round(y)))
            state['page'] = 0 if y <= SCROLLBAR_SPAN[0] + 2 else min(len(pages) - 1, state['page'] + 1)

        def read_level(frame, item, k):
            levels_read.append(item.name)
            return item.level

        task = SimpleNamespace(
            name='自动矩阵', width=2560, fatigue={}, levels={}, rover_form=None, scanned=False, config=level_config(),
            season=None, **LEVEL_ATTRS, heads=SimpleNamespace(all_names=lambda: []), info_set=lambda *args: None,
            log_info=logs.append, next_frame=lambda: state['page'], click_ref=click_ref,
            list_layout=MatrixTask.list_layout, list_span=MatrixTask.list_span,
            switch_tab=lambda tab: tabs.append(tab) or tab_ok,
            read_fatigue=lambda frame, item, k: item.value, read_level=read_level,
            pool_members=lambda: ['Baizhi', 'Calcharo', 'Carlotta', 'Changli', 'Mortefi', 'Verina', 'Youhu', 'Zhezhi'])
        task.target_element = lambda name: MatrixTask.target_element(task, name)
        task.scroll_list_to_top = lambda: MatrixTask.scroll_list_to_top(task)
        task.page_list_down = lambda frame: MatrixTask.page_list_down(task, frame)
        bind(task, 'level_line', 'low_policy')
        with mock.patch('src.task.MatrixTask.scan_cards', side_effect=lambda frame, names, heads: pages[frame][0]),                 mock.patch('src.task.MatrixTask.list_scrollbar', side_effect=lambda frame, span=None: pages[frame][1]),                 mock.patch('src.task.MatrixTask.card_element', side_effect=lambda frame, item: item.element):
            MatrixTask.scan_list(task)
        task.tabs, task.levels_read = tabs, levels_read
        return task, clicks, logs

    def test_reads_every_page_and_settles_the_rest(self):
        task, clicks, logs = self.run_scan(self.PAGES)
        self.assertEqual(task.tabs, [TAB_OWN])
        top = (SCROLLBAR_X, SCROLLBAR_SPAN[0] + 1)
        self.assertEqual(clicks, [top, (SCROLLBAR_X, round(568 + 299 * 0.6)), (SCROLLBAR_X, round(748 + 299 * 0.6)), top])
        # 卡里读到的 + 灰卡(珂莱塔); 没看到的: 卡卡罗 0, 折枝 / 白芷 可能是那张认不出的冷凝卡, 不下结论
        self.assertEqual(task.fatigue, {'Youhu': 1, 'Changli': 2, 'Mortefi': 1, 'Verina': 1, 'Carlotta': 0,
                                        'Calcharo': 0})
        # 等级: 模板釉瑚的 90 被原卡的 70 盖掉; 莫特斐读过一次就不再读; 维里奈第二页没读出来, 第三页再读
        self.assertEqual(task.levels, {'Youhu': 70, 'Changli': 90, 'Mortefi': 50, 'Verina': 1})
        self.assertEqual(task.levels_read, ['Youhu', 'Changli', 'Mortefi', 'Verina', 'Youhu', 'Verina'])
        self.assertTrue(task.scanned)
        self.assertIn('没练的(低于 90 级, 上场从模板角色里选): 维里奈 1, 莫特斐 50, 釉瑚 70', logs)
        self.assertIn('卡卡罗', logs[-1])

    def boost_task(self, details, arrows, selected=()):
        """读共鸣者强化用的假 task: details 点开那张卡右边写的字 {类名: [行]}; arrows 有金箭头的人; selected 本来在队里的。"""
        team, clicks, current = set(selected), [], []

        def click(x, y, after_sleep=0):
            clicks.append(x)
            current[:] = [x]
            team.symmetric_difference_update({x})

        def ocr(*args, **kwargs):
            lines = details.get(current[0], ())
            return [SimpleNamespace(name=line, x=1500, y=600 + 55 * index, width=300, height=30)
                    for index, line in enumerate(lines)]

        cards = [SimpleNamespace(name=name, x=name, y=0, card_left=NameOffset(name), card_top=0, selected=name in team)
                 for name in arrows | set(details)]
        task = SimpleNamespace(width=2560, click=click, ocr=ocr, next_frame=lambda: None)
        patches = (mock.patch('src.task.MatrixTask.card_boosted', side_effect=lambda frame, left, top: left in arrows),
                   mock.patch('src.task.MatrixTask.is_selected_card', side_effect=lambda frame, left, top: left in team))
        return task, cards, patches, team, clicks

    def test_boosts_read_from_the_list(self):
        details = {'Roccia': ['洛可可已获得强化', '角色最终伤害提升20%。施放共鸣解放时，队伍中的', '角色湮灭伤害加成提升20%，持续30秒。'],
                   'Changli': ['今汐已获得强化', '角色最终伤害提升25%。'],  # 说明还是上一张卡的: 不算
                   'Verina': ['维里奈']}
        task, cards, patches, team, clicks = self.boost_task(details, {'Roccia', 'Changli'}, selected=('Roccia',))
        boosts, missed = {}, set()
        with patches[0], patches[1]:
            MatrixTask.read_card_boosts(task, None, cards, boosts, missed)
        self.assertEqual(boosts, {'Roccia': Boost(0.2, 0.2, '湮灭')})
        self.assertEqual(missed, {'Changli'})
        self.assertEqual(team, {'Roccia'})  # 点过的都点回原样
        self.assertNotIn('Verina', clicks)

    def test_boosts_saved_only_when_all_read(self):
        logs, stored = [], []
        season = Season(enemies=(Enemy('怪'),))
        task = SimpleNamespace(season=season, log_info=logs.append, store=SimpleNamespace(
            set_boosts=lambda season_, boosts: stored.append(boosts), save=lambda: None))
        MatrixTask.save_boosts(task, {'Changli': Boost(0.25)}, {'Roccia'})
        self.assertEqual((stored, season.boosts), ([], {'Changli': Boost(0.25)}))  # 这次先用着, 下次再读
        self.assertIn('没读出来: 洛可可', logs[-1])
        MatrixTask.save_boosts(task, {'Changli': Boost(0.25)}, set())
        self.assertEqual(stored, [{'Changli': Boost(0.25)}])

    def test_tab_not_recognized_still_reads(self):
        task, _clicks, logs = self.run_scan(self.PAGES, tab_ok=False)
        self.assertIn('没认出「角色选择」页签选上了没有, 照当前列表读', logs)
        self.assertEqual(task.levels['Youhu'], 70)

    def test_seen_but_unread_is_not_zeroed(self):
        pages = [([card('Changli', None), card('Mortefi', 1)], (896, 1195))]  # 一页就到底; 长离的疲劳没读出来
        task, _clicks, logs = self.run_scan(pages, start=0)
        self.assertNotIn('Changli', task.fatigue)
        self.assertEqual(task.fatigue['Calcharo'], 0)
        self.assertIn('疲劳没读出来, 当还有 1 点: 长离', logs)
        self.assertEqual(task.listed, {'Changli', 'Mortefi'})

    def test_no_scrollbar_settles_nothing(self):
        pages = [([card('Changli', 2)], None)]
        task, clicks, logs = self.run_scan(pages, start=0)
        self.assertEqual(clicks, [])
        self.assertEqual(task.fatigue, {'Changli': 2})
        self.assertIn('没翻到底', logs[-1])


class SubToRunTest(unittest.TestCase):
    """稳态协议会复写: 「自动打本」页没勾「打稳态协议」(默认)时, 「打哪个」选了稳态也改打奇点扩张, 日志里说一句。"""

    def sub(self, chosen, settings):
        logs = []
        task = bind(SimpleNamespace(config={MatrixTask.CONFIG_SUB: chosen}, CONFIG_SUB=MatrixTask.CONFIG_SUB,
                                    log_info=logs.append), 'sub_to_run')
        return task.sub_to_run(settings), logs

    def test_stable_needs_the_page_switch(self):
        self.assertEqual(self.sub('奇点扩张', {}), (MATRIX_SINGULARITY, []))
        sub, logs = self.sub('稳态协议', {})
        self.assertEqual(sub, MATRIX_SINGULARITY)
        self.assertEqual(len(logs), 1)
        self.assertIn('改打奇点扩张', logs[0])
        self.assertEqual(self.sub('稳态协议', {'matrix_stable': True}), (MATRIX_STABLE, []))
        self.assertEqual(self.sub('奇点扩张', {'matrix_stable': True}), (MATRIX_SINGULARITY, []))


class NoteUnlistedTest(unittest.TestCase):
    """列表上有、用人里没勾的人: 没勾就不上(候选不动), 只在日志里提一句。"""

    def run_note(self, listed, roster=None):
        logs = []
        roster = roster or Roster(owned={'Changli': {'chain': 0}, 'Zhezhi': {'chain': 0}})
        task = SimpleNamespace(roster=roster, listed=set(listed), pools=pools(), log_info=logs.append)
        bind(task, 'note_unlisted')
        before = task.pools
        task.note_unlisted()
        self.assertIs(task.pools, before)  # 不补人、不重算候选
        return logs

    def test_unticked_listed_members_are_only_logged(self):
        logs = self.run_note(['Changli', 'Yangyang', 'Taoqi', ROVER, 'NoSuchChar'])
        # 勾了的长离、漂泊者(形态另算)、不认识的名字不提
        self.assertEqual(logs, ['游戏列表里有、用人里没勾的(没拿来配队, 要用就在「自动打本」的用人里勾上): 桃祈、秧秧'])

    def test_all_ticked_says_nothing(self):
        self.assertEqual(self.run_note(['Changli', 'Zhezhi']), [])
        logs = []
        task = SimpleNamespace(roster=None, listed={'Yangyang'}, log_info=logs.append)  # 还没读角色库
        bind(task, 'note_unlisted')
        task.note_unlisted()
        self.assertEqual(logs, [])


class RunTeamsTest(unittest.TestCase):
    def run_flow(self, jobs, limit=0, rehearsal=False, left=(True,) * 9, next_ok=True, results=None, fallen=(),
                 planned=None, skipped=(), improved=(), restarts=0, target=0, totals=(), aid_groups=()):
        """target: 「到多少分停」; totals: 每次开打前编队页读到的总积分(读完了当读不出)。"""
        calls = []
        jobs = iter(jobs)
        totals = iter(totals)
        results = iter(results or [MatrixResult(1000, 5000, 1, 2, 5)] * 9)
        skipped = iter(skipped)
        improved = iter(improved)

        def improve_slot(job, result, index):
            outcome = next(improved, True)
            if outcome == 'next':  # 重打过: 已经在下一队的编队页
                calls.append(('重打', job.number))
                task.result_skipped = SKIPPED_NEXT
                return True
            return outcome

        def fight_team(job):
            calls.append(('打', job.number))
            task.result_skipped = next(skipped, None)
            return next(results)

        task = SimpleNamespace(result_skipped=None, restarts=restarts, aid_groups=list(aid_groups),
            config={MatrixTask.CONFIG_REHEARSAL: rehearsal, MatrixTask.CONFIG_TARGET: target}, fatigue={}, pools=pools(),
            banned=set(), rover_form=None, sub=MATRIX_SINGULARITY, planned_count=planned,
            CONFIG_REHEARSAL=MatrixTask.CONFIG_REHEARSAL, CONFIG_TARGET=MatrixTask.CONFIG_TARGET,
            read_left_panel=lambda: (next(totals, None), 0), go_to_team_page=lambda: calls.append('进编队页'),
            max_teams=lambda: limit, setup_team=lambda index: next(jobs, None),
            fight_team=fight_team,
            record=lambda job, status, reason='': calls.append((status, reason)), log_info=lambda message: None,
            click_result_return=lambda: calls.append('返回'), excluded=lambda: set(), fallen_names=lambda: list(fallen),
            click_next_team=lambda: calls.append('下一队伍') or next_ok,
            note_fight=lambda job, result: None, improve_slot=improve_slot)
        task.leave_result = lambda: MatrixTask.leave_result(task)
        task.drop_aid = lambda reason: calls.append(reason) or task.aid_groups.clear()
        bind(task, 'fight_notes', 'target_score', 'target_reached')
        with mock.patch('src.task.MatrixTask.any_team_left', side_effect=list(left)):
            MatrixTask.run_teams(task)
        self.task = task
        return calls, task.fatigue

    def test_held_members_come_back(self):
        """别的人凑不出队了、留着献祭的还没用上: 放回来接着打。"""
        first, second = MatrixJob(MATRIX_SINGULARITY, 1, FIRE), MatrixJob(MATRIX_SINGULARITY, 2, ICE)
        calls, _ = self.run_flow([first, second], left=(False, True, False), aid_groups=[('a', 'b', 'c')])
        fought = [call for call in calls if isinstance(call, tuple) and call[0] == '打']
        self.assertEqual(fought, [('打', 1), ('打', 2)])
        self.assertIn('别的人凑不出队了, 算力支援还没用上', calls)
        calls, _ = self.run_flow([first, second], left=(False, True))  # 没留人: 照常打完就停
        self.assertNotIn(('打', 2), calls)

    def test_slot_retried(self):
        """打差了重打过的位置已经在下一队的编队页: 不点「下一队伍」接着打; 重打出岔子(返回 False)就停下。"""
        first, second = MatrixJob(MATRIX_SINGULARITY, 1, FIRE), MatrixJob(MATRIX_SINGULARITY, 2, ICE)
        done = ('打完', '得分 1000, 总积分 5000, 第 1 轮 2/5')
        calls, _ = self.run_flow([first, second], left=(True, False), improved=('next', True))
        self.assertEqual(calls, ['进编队页', ('打', 1), done, ('重打', 1), ('打', 2), done, '下一队伍'])
        calls, _ = self.run_flow([first, second], improved=(False,))
        self.assertEqual(calls, ['进编队页', ('打', 1), done])
        calls, _ = self.run_flow([first, second], limit=1, improved=('next',))  # 打满了: 已经在下一队, 不再点
        self.assertEqual(calls, ['进编队页', ('打', 1), done, ('重打', 1)])

    def test_result_page_skipped(self):
        """结算页被宏多按的键按过去了(12-14 实机): 已经在下一队的编队页就不点「下一队伍」, 接着打;
        回到了刚打完这队的编队页就停下(再点前往是重打)。"""
        first, second = MatrixJob(MATRIX_SINGULARITY, 1, FIRE), MatrixJob(MATRIX_SINGULARITY, 2, ICE)
        done = ('打完', '得分 1000, 总积分 5000, 第 1 轮 2/5')
        calls, _ = self.run_flow([first, second], left=(True, False), skipped=('next', None))
        self.assertEqual(calls, ['进编队页', ('打', 1), done, ('打', 2), done, '下一队伍'])
        calls, _ = self.run_flow([first, second], limit=1, skipped=('next',))
        self.assertEqual(calls, ['进编队页', ('打', 1), done])
        calls, _ = self.run_flow([first, second], skipped=('same',))
        self.assertEqual(calls, ['进编队页', ('打', 1), done])

    def test_flow(self):
        first, second = MatrixJob(MATRIX_SINGULARITY, 1, FIRE), MatrixJob(MATRIX_SINGULARITY, 2, ICE)
        done = ('打完', '得分 1000, 总积分 5000, 第 1 轮 2/5')
        # 停下时点「下一队伍」停在下一队的编队页(12-14 实机: 点「返回」回的是刚打完这队的编队页, 下次开始就成了重打)
        calls, fatigue = self.run_flow([first, second], left=(True, False))
        self.assertEqual(calls, ['进编队页', ('打', 1), done, '下一队伍', ('打', 2), done, '下一队伍'])
        self.assertEqual(fatigue['Changli'], 0)
        calls, _ = self.run_flow([first, second], limit=1)
        self.assertEqual(calls, ['进编队页', ('打', 1), done, '下一队伍'])
        calls, _ = self.run_flow([first, second], limit=1, next_ok=False)  # 没有下一队伍才点返回
        self.assertEqual(calls, ['进编队页', ('打', 1), done, '下一队伍', '返回'])
        calls, _ = self.run_flow([first, second], next_ok=False)
        self.assertEqual(calls, ['进编队页', ('打', 1), done, '下一队伍', '返回'])
        calls, _ = self.run_flow([first], rehearsal=True)
        self.assertEqual(calls, ['进编队页', ('编好了', '只编队不开打, 停在这一队的编队页')])
        calls, _ = self.run_flow([first, second], results=[None])  # 没打成: 停下(失败在 fight_team 里记了)
        self.assertEqual(calls, ['进编队页', ('打', 1)])
        calls, _ = self.run_flow([first], limit=1, fallen=('灯灯',))  # 打的时候切不上的人记在结果里
        self.assertEqual(calls[2], ('打完', '得分 1000, 总积分 5000, 第 1 轮 2/5 · 切不上: 灯灯'))
        calls, _ = self.run_flow([first], limit=1, fallen=('灯灯',), restarts=3)  # 倒人重开了几次也记
        self.assertEqual(calls[2], ('打完', '得分 1000, 总积分 5000, 第 1 轮 2/5 · 有人倒了重开 3 次 · 切不上: 灯灯'))
        # 配队表里给这个子模式定了队数(加过、删过队): 打满就停; 「最多打几队」更少的照它
        calls, _ = self.run_flow([first, second], planned=1)
        self.assertEqual(calls, ['进编队页', ('打', 1), done, '下一队伍'])
        calls, _ = self.run_flow([first, second], limit=1, planned=3)
        self.assertEqual(calls, ['进编队页', ('打', 1), done, '下一队伍'])
        calls, _ = self.run_flow([first, second], planned=2, left=(True, True))
        self.assertEqual(calls, ['进编队页', ('打', 1), done, '下一队伍', ('打', 2), done, '下一队伍'])
        self.assertEqual(self.task.team_limit, 2)

    def test_stop_at_target(self):
        """「到多少分停」(拿满档位就够): 每队开打前在编队页看总积分, 到了就停在这一页; 不重打(下一队照样加分)。"""
        jobs = [MatrixJob(MATRIX_SINGULARITY, number, FIRE) for number in (1, 2, 3)]
        done = ('打完', '得分 1000, 总积分 5000, 第 1 轮 2/5')
        calls, _ = self.run_flow(jobs, target=58000, totals=[20000, 45000, 61000], improved=('next',) * 3)
        self.assertEqual(calls, ['进编队页', ('打', 1), done, '下一队伍', ('打', 2), done, '下一队伍'])
        calls, _ = self.run_flow(jobs, target=58000, totals=[61000])  # 开始时就到了: 一队不打
        self.assertEqual(calls, ['进编队页'])
        calls, _ = self.run_flow(jobs, target=58000, totals=[None, None], left=(True, False))  # 读不出总积分: 照打
        self.assertEqual(calls, ['进编队页', ('打', 1), done, '下一队伍', ('打', 2), done, '下一队伍'])
        task = bind(SimpleNamespace(sub=MATRIX_STABLE, config={MatrixTask.CONFIG_TARGET: 58000},
                                    CONFIG_TARGET=MatrixTask.CONFIG_TARGET), 'target_score')
        self.assertEqual(task.target_score(), 0)  # 稳态协议不管它

    def test_remaining_teams(self):
        """打满几队就停的: 挑队时告诉 choose_team 算上这队还剩几队(只在最强的这么多支里按出场顺序挑)。"""
        task = bind(SimpleNamespace(team_limit=3), 'remaining_teams')
        self.assertEqual([task.remaining_teams(index) for index in (1, 2, 3, 4)], [3, 2, 1, 1])
        task.team_limit = 0
        self.assertIsNone(task.remaining_teams(1))


class ArenaTest(unittest.TestCase):
    """进场: 有开战标记走过去按 F; 没标记但计时在往下走就直接打; 计时不动(还没开始)不算。"""

    def arena(self, markers, timers, hud=True, time_out=0.05):
        markers, timers = iter(markers), iter(timers)
        task = SimpleNamespace(next_frame=lambda: None, find_start_marker=lambda: next(markers, False),
                               in_team=lambda: (hud, 0, 3), start_dialog=lambda: False, sleep=lambda seconds: None,
                               get_abyss_remaining_time=lambda force=False: next(timers, None))
        return MatrixTask.wait_arena(task, time_out=time_out)

    def test_wait_arena(self):
        self.assertEqual(self.arena([False, True], [None]), ARENA_MARKER)
        self.assertEqual(self.arena([], [240.0, 240.0, 239.0]), ARENA_RUNNING)
        self.assertIsNone(self.arena([], [240.0] * 100000))  # 计时停着: 还没开打
        self.assertIsNone(self.arena([], [239.0, 238.0], hud=False))  # 没有队伍 HUD: 不读计时

    def go(self, pages, buttons=True):
        """pages: 每次看到的页面(最后一个一直是它)。返回 (点上没有, 点了几次, 日志)。"""
        pages, state, clicks, logs = list(pages), {}, [], []

        def read_page():
            state['page'] = pages.pop(0) if len(pages) > 1 else pages[0]
            return Page(state['page'])

        def wait_page(predicate, time_out=0):
            page = read_page()
            return page if predicate(page) else None

        task = SimpleNamespace(
            read_page=read_page, wait_page=wait_page, ocr=lambda *args, **kwargs: [text('前往')] if buttons else [],
            click_box=lambda box, after_sleep=0: clicks.append((state['page'], box.name)), log_info=logs.append,
            click_relative=lambda x, y, after_sleep=0: clicks.append((state['page'], '位置')))
        return MatrixTask.click_go(task), clicks, logs

    def test_click_go_until_the_page_changes(self):
        """「前往」没点动(2027-01-01 反馈: 停在编队页干等一分钟): 还在编队页就再点, 最多 3 次; 换页了就不再点。"""
        click = (PAGE_TEAM, '前往')
        self.assertEqual(self.go([PAGE_TEAM, PAGE_UNKNOWN]), (True, [click], []))
        done, clicks, logs = self.go([PAGE_TEAM, PAGE_TEAM, PAGE_TEAM, PAGE_DIALOG])
        self.assertEqual((done, clicks, logs), (True, [click] * 2, ['「前往」没点上, 再点一次(第 2 次)']))
        # 刚等完就换页了: 点上了, 不再点
        self.assertEqual(self.go([PAGE_TEAM, PAGE_TEAM, PAGE_UNKNOWN]), (True, [click], []))
        done, clicks, logs = self.go([PAGE_TEAM])
        self.assertEqual((done, len(clicks), logs[-1]), (False, 3, '「前往」点了 3 次都还在编队页'))
        self.assertEqual(self.go([PAGE_LIST]), (False, [], []))  # 本来就不在编队页: 一下都不点

    RESULT_TEXTS = [text('队伍得分', y=0.2), text('6264', y=0.25), text('当前总积分', y=0.3), text('182814', y=0.35)]

    def fight(self, arena, walked=True, result_page=True, deaths=(), menu=True, total_before=None, over=False,
              in_arena=True, started=True, on_field=0, last_on_field=0, kind=None):
        """deaths: 每一局打的时候倒的人(None = 没倒), 按局的顺序; menu: 场内 esc 菜单里点不点得到「重新挑战」;
        total_before: 开打前编队页的总积分; over: 发现倒人时已经出结算页了; in_arena: 没重开成以后还在不在场内;
        started: 按了 F 挑战开没开起来(press_start); on_field: 进场时站场的是几号位(0 = 1 号位);
        last_on_field: 重开以后站场的(上一把最后在场的人); kind: 这队的轴是哪种(没给是轮椅轴)。"""
        calls = []
        deaths = iter(deaths)
        field = [on_field]

        def send_key(key, after_sleep=0):
            calls.append(key)
            if key == '1':
                field[0] = 0

        task = SimpleNamespace(
            name='自动矩阵', info_set=lambda *args: None, sleep=lambda seconds: calls.append(('等', seconds)),
            reset_combat_state=lambda reason: None, wait_arena=lambda: arena, capture=lambda tag: calls.append(tag),
            walk_to_box=lambda *args, **kwargs: calls.append('走过去') or walked, find_start_marker=None,
            find_f_with_text=None, load_chars=lambda: True, chars=[], log_info=lambda message: None,
            send_key=send_key, force_abyss_combat=lambda: calls.append('开战'),
            wait_result=lambda: Page(PAGE_RESULT) if result_page else None, next_frame=lambda: None,
            read_page=lambda: Page(PAGE_RESULT if over else PAGE_WORLD), in_team=lambda: (in_arena, field[0], 3),
            ocr=lambda *args, **kwargs: list(self.RESULT_TEXTS), total_before=total_before, slot_record=0,
            retrying=False, died=None, restarts=0, restart_off=False, lock_first_target=lambda: calls.append('锁怪'),
            press_start=lambda: calls.append('f') or (1000.0 if started else None),
            pause_combat_checks=lambda reason: calls.append('脱战'))

        def combat_loop():
            calls.append('打')
            died = next(deaths, None)
            if died:
                task.died = died

        def restart_fight(job):
            calls.append('重开')
            field[0] = last_on_field
            return menu

        def noted(t, now=None, pressed=True):
            calls.append(f'记成 {now:.0f} 按了 F' if pressed else '记成开打(没按 F)')

        task.combat_loop, task.restart_fight = combat_loop, restart_fight
        bind(task, 'start_round', 'wait_before_start', 'restart_due', 'restart_limit', 'read_result', 'check_score')
        with mock.patch('src.task.MatrixTask.note_program_f_press', side_effect=noted):
            team = FIRE if kind is None else replace(FIRE, entry=replace(FIRE.entry, kind=kind))
            result = MatrixTask.fight_once(task, MatrixJob(MATRIX_SINGULARITY, 3, team))
        self.task = task
        return result, calls

    def test_fight_once(self):
        result, calls = self.fight(ARENA_MARKER)
        self.assertEqual((result.team_score, result.total), (6264, 182814))
        # 站到开战标记上先等 5 秒再按 F(12-15 用户要的); 结算页总积分读两次一样才算(中间隔 0.3 秒)
        self.assertEqual(calls, ['走过去', ('等', PRE_FIGHT_WAIT), 'f', '记成 1000 按了 F', '开战', '锁怪', '打',
                                 ('等', RESULT_READ_INTERVAL)])
        self.assertEqual(PRE_FIGHT_WAIT, 5)
        result, calls = self.fight(ARENA_RUNNING)
        # 计时在走: 不走、不等、不按 F
        self.assertEqual(calls, ['记成开打(没按 F)', '开战', '锁怪', '打', ('等', RESULT_READ_INTERVAL)])
        self.assertEqual(self.fight(None), ('没进场或没找到开战标记', ['3_no_marker']))
        self.assertEqual(self.fight(ARENA_MARKER, walked=False)[0], '走不到开战标记')
        self.assertEqual(self.fight(ARENA_MARKER, result_page=False)[0], '没认出结算页')
        # 按了几次 F 挑战都没开始: 不对着空气打, 截图、报原因
        self.assertEqual(self.fight(ARENA_MARKER, started=False),
                         ('按了 F 挑战没开始', ['走过去', ('等', PRE_FIGHT_WAIT), 'f', '3_not_started']))

    def test_fight_once_checks_the_score(self):
        """12-15 釉瑚队: 结算页读到 1373、总积分 5394, 开打前 5021 → 交出去的是 373; 开打前没读到就照读到的。"""
        self.RESULT_TEXTS = [text('队伍得分', y=0.2), text('1373', y=0.25), text('当前总积分', y=0.3),
                             text('5394', y=0.35)]
        self.assertEqual(self.fight(ARENA_RUNNING, total_before=5021)[0], MatrixResult(373, 5394))
        self.assertEqual(self.fight(ARENA_RUNNING)[0], MatrixResult(1373, 5394))

    def test_restart_when_someone_falls(self):
        """有人倒了直接重开(场内 esc 菜单「重新挑战」), 重开以后照样走过去、等 5 秒、按 F。"""
        round_ = ['走过去', ('等', PRE_FIGHT_WAIT), 'f', '记成 1000 按了 F', '开战', '锁怪', '打']
        result, calls = self.fight(ARENA_MARKER, deaths=('丹瑾',))
        self.assertEqual(result.team_score, 6264)
        self.assertEqual(calls, round_ + ['脱战', '重开'] + round_ + [('等', RESULT_READ_INTERVAL)])
        self.assertEqual(self.task.restarts, 1)
        # 最多重开 3 次: 第 4 局再倒人就打完这一局
        result, calls = self.fight(ARENA_MARKER, deaths=('a', 'b', 'c', 'd'))
        self.assertEqual(RESTART_LIMIT, 3)
        self.assertEqual((calls.count('重开'), calls.count('打'), self.task.restarts), (3, 4, 3))
        self.assertEqual(result.team_score, 6264)
        # 菜单里没有「重新挑战」: 不重开了(不算重开过), 接着打完这一局
        result, calls = self.fight(ARENA_MARKER, deaths=('丹瑾', '秧秧'), menu=False)
        self.assertEqual(calls, round_ + ['脱战', '重开', '开战', '打', ('等', RESULT_READ_INTERVAL)])
        self.assertEqual((result.team_score, self.task.restart_off, self.task.restarts), (6264, True, 0))
        # 没重开成、已经不在场内(出结算了): 不再打, 直接等结算页
        result, calls = self.fight(ARENA_MARKER, deaths=('丹瑾',), menu=False, in_arena=False)
        self.assertEqual(calls, round_ + ['脱战', '重开', ('等', RESULT_READ_INTERVAL)])
        self.assertEqual(result.team_score, 6264)

    def test_filler_team_restarts_once(self):
        """凑分的队(按定位凑的、凑数的)只重开 1 次: 12-30 桃祈/丹瑾/秧秧重开满 3 次多花四分半, 只打出 436 分。"""
        for kind in (KIND_GENERIC, KIND_FILL):
            result, calls = self.fight(ARENA_MARKER, deaths=('丹瑾', '丹瑾', '丹瑾'), kind=kind)
            self.assertEqual((calls.count('重开'), calls.count('打'), self.task.restarts), (FILL_RESTART_LIMIT, 2, 1))
            self.assertEqual(result.team_score, 6264)

    def test_opener_back_on_field(self):
        """重开以后站场的是上一把最后在场的人(用户 12-20 说的): 按 F 以前先按「1」切回 1 号位(轴的起手), 再等 5 秒。"""
        first = ['走过去', ('等', PRE_FIGHT_WAIT), 'f', '记成 1000 按了 F', '开战', '锁怪', '打']
        again = ['走过去', '1', ('等', OPENER_POLL), ('等', PRE_FIGHT_WAIT), 'f', '记成 1000 按了 F', '开战', '锁怪', '打']
        result, calls = self.fight(ARENA_MARKER, deaths=('丹瑾',), last_on_field=2)
        self.assertEqual(calls, first + ['脱战', '重开'] + again + [('等', RESULT_READ_INTERVAL)])
        self.assertEqual(result.team_score, 6264)
        result, calls = self.fight(ARENA_RUNNING, on_field=1)  # 计时已经在走: 不切(开打以后队伍代码自己切)
        self.assertNotIn('1', calls)

    def test_no_restart_once_the_fight_is_over(self):
        """倒人的时候已经出结算页了: 不按 esc、不重开, 照常读分。宏是倒人被叫停的、还记着在打: 读分(要等)之前先记成脱战,
        不然 sleep_check 看不到队伍 HUD 会当脱战抛出来。"""
        result, calls = self.fight(ARENA_RUNNING, deaths=('丹瑾',), over=True)
        self.assertEqual(calls, ['记成开打(没按 F)', '开战', '锁怪', '打', '脱战', ('等', RESULT_READ_INTERVAL)])
        self.assertEqual((result.team_score, self.task.restarts, self.task.restart_off), (6264, 0, True))

    def wait_result(self, timers, fighting, died=None):
        pages = iter([Page(PAGE_WORLD)] * len(timers) + [Page(PAGE_RESULT)])
        timers, fighting = iter(timers), iter(fighting)
        calls = []
        task = SimpleNamespace(read_page=lambda: next(pages), in_combat=lambda: next(fighting),
                               log_info=lambda message: None, sleep=lambda seconds: None,
                               get_abyss_remaining_time=lambda force=False: next(timers),
                               force_abyss_combat=lambda: calls.append('开战'), combat_loop=lambda: calls.append('打'),
                               restart_due=lambda: died is not None)
        return MatrixTask.wait_result(task), calls

    def test_wait_result_resumes_a_fight(self):
        self.assertEqual(self.wait_result([100.0, None], [True, False]), (Page(PAGE_RESULT), ['开战', '打']))
        # 计时读不到(矩阵的计时位置没核对过)但还在打: 也回去接着打
        self.assertEqual(self.wait_result([None, None], [True, False]), (Page(PAGE_RESULT), ['开战', '打']))
        self.assertEqual(self.wait_result([0.0], []), (Page(PAGE_RESULT), []))  # 计时到 0: 不接着打
        # 接着打的时候有人倒了: 不等结算, 回去重开
        self.assertEqual(self.wait_result([100.0, None], [True, False], died='丹瑾'), (None, ['开战', '打']))


class StartPressTest(unittest.TestCase):
    """按了 F 看挑战开没开起来: 开战提示(F)连着 0.4 秒没了、开战标记也没了才算(标记还在的看计时走没走);
    3 秒还在就再按, 一共按 3 次(12-18 实机: 按了 F 没开起来, 对着空气打了一分钟)。"""

    def press(self, has_f, marker=lambda now: False, timer=lambda now: None, walk=True):
        """has_f(现在, 按过几次 F) -> 开战提示在不在。返回 (开起来那一下 F 的时刻, 记下的动作, 按了几次 F)。"""
        clock, presses, calls = [1000.0], [0], []

        def send_key(key):
            calls.append(key)
            presses[0] += 1

        def advance(seconds):
            clock[0] += seconds

        task = SimpleNamespace(
            next_frame=lambda: advance(0.05), sleep=advance, log_info=calls.append, send_key=send_key,
            find_f_with_text=lambda: has_f(clock[0], presses[0]), box_of_screen=lambda *args: None,
            find_abyss_start_marker=lambda box=None: marker(clock[0]),
            get_abyss_remaining_time=lambda force=False: timer(clock[0]), find_start_marker=None,
            walk_to_box=lambda *args, **kwargs: calls.append('走过去') or walk)
        bind(task, 'press_start', 'start_confirmed')
        with mock.patch('src.task.arena_common.time', SimpleNamespace(time=lambda: clock[0])):  # 深塔、海墟共用这份
            pressed = task.press_start()
        return pressed, calls, presses[0]

    def test_started(self):
        self.assertEqual(self.press(lambda now, presses: presses == 0), (1000.0, ['f'], 1))

    def test_press_again(self):
        pressed, calls, presses = self.press(lambda now, presses: presses < 2)
        self.assertEqual(presses, 2)
        self.assertEqual(calls, ['f', '按了 F 挑战没开始(开战提示还在), 再按一次 F(第 2 次)', 'f'])
        self.assertGreater(pressed, 1000.0 + START_CHECK_TIME)  # F 之后等待从开起来的那一下算
        self.assertEqual(self.press(lambda now, presses: True)[::2], (None, START_PRESSES))

    def test_flicker_is_not_a_start(self):
        """提示一两帧没认出又回来了: 不算, 接着按; 连着没了 0.4 秒才算。"""
        flicker = lambda now, presses: presses == 0 or not 1000.2 <= now < 1000.3
        self.assertEqual(self.press(flicker)[::2], (None, START_PRESSES))
        self.assertEqual(self.press(lambda now, presses: presses == 0 or now >= 1001.0)[::2], (1000.0, 1))

    def test_marker_still_there(self):
        """提示没了、开战标记还在: 走开了, 先走回去再按; 标记在但计时在往下走也算开起来了。"""
        pressed, calls, presses = self.press(lambda now, presses: presses == 0, marker=lambda now: True)
        self.assertEqual((pressed, presses, calls.count('走过去')), (None, START_PRESSES, START_PRESSES - 1))
        self.assertEqual(self.press(lambda now, presses: presses == 0, marker=lambda now: True, walk=False)[::2],
                         (None, 1))
        counting = self.press(lambda now, presses: presses == 0, marker=lambda now: True,
                              timer=lambda now: 300 - (now - 1000))
        self.assertEqual(counting, (1000.0, ['f'], 1))


class SwitchWatchTest(unittest.TestCase):
    """持宏队伍切人不走框架(切不上只打一句警告接着按): 任务看号码键和队伍 HUD, 一个人切了两回以上、
    从第一回算起 10 秒一直没切过去、游戏没让切(HUD 在、停在别人身上): 当他倒了; 还能重开就让队伍代码停下。"""

    def make(self, restarts=0, thread=None):
        task = object.__new__(MatrixTask)
        task.chars = [FakeChar(0, 'healer'), FakeChar(1, 'sub'), FakeChar(2, 'main')]
        task.fallen, task.died, task.restarts, task.restart_off = set(), None, restarts, False
        task.switch_tries, task.switch_watch = {}, True
        task.switch_thread = thread or threading.current_thread()
        task.logs = []
        task.log_info = task.logs.append
        return task

    @staticmethod
    def burst(task, index, start, seconds=2.5, current=2):
        """切 index 一回(MacroKit 每 0.03 秒按一下号码键、每帧看一眼 HUD), 一直停在 current 上。"""
        now = start
        while now < start + seconds:
            task.note_switch_key(index, now)
            task.check_switches(current, now + 0.02)
            now += 0.1

    def test_two_failed_bursts(self):
        task = self.make()
        self.burst(task, 0, 0.0)
        self.assertEqual((task.fallen, task.died), (set(), None))  # 切不上一回: 演出卡住也会
        with self.assertRaises(NotInCombatException):
            self.burst(task, 0, 8.0)
        self.assertEqual((task.fallen, task.died), ({0}, '卜灵'))
        self.assertEqual(task.logs, ['切不到卜灵(切了 2 回、10 秒没切过去, 多半倒了)'])

    def test_close_bursts(self):
        """两回切不上隔得很近(怪的时缓、大招演出): 不到 10 秒不算。"""
        task = self.make()
        self.burst(task, 0, 0.0)
        self.burst(task, 0, 4.0)
        self.assertEqual((task.fallen, task.died), (set(), None))

    def test_switched_in_between(self):
        task = self.make()
        self.burst(task, 0, 0.0)
        task.note_switch_key(0, 5.0)
        task.check_switches(0, 5.1)  # 这回切过去了
        self.burst(task, 0, 8.0)
        self.assertEqual((task.fallen, task.died), (set(), None))

    def test_hud_hidden_is_no_evidence(self):
        """切的时候 HUD 整个不在(大招演出): 看不出游戏没让切, 不算。"""
        task = self.make()
        for start in (0.0, 8.0, 16.0):
            for step in range(25):
                task.note_switch_key(0, start + step * 0.1)
        task.check_switches(2, 30.0)
        self.assertEqual((task.fallen, task.died), (set(), None))

    def test_no_restart_left(self):
        """重开满了: 记下倒了, 不停下(接着打完这一局)。"""
        task = self.make(restarts=RESTART_LIMIT)
        self.burst(task, 0, 0.0)
        self.burst(task, 0, 8.0)
        self.assertEqual((task.fallen, task.died), ({0}, '卜灵'))
        task = self.make(thread=threading.Thread())  # 不是打的那个线程: 不在它上面停
        self.burst(task, 0, 0.0)
        self.burst(task, 0, 8.0)
        self.assertEqual(task.died, '卜灵')

    def test_watches_keys_and_hud(self):
        """号码键、队伍 HUD 谁按的谁读的都算; 只在打的时候看。"""
        task = self.make()
        with mock.patch.object(BaseCombatTask, 'send_key', return_value=None), \
                mock.patch.object(BaseWWTask, 'in_team', return_value=(True, 2, 3)):
            task.send_key(1)
            task.send_key('e')
            self.assertEqual(list(task.switch_tries), [0])
            self.assertEqual(task.in_team(), (True, 2, 3))
            self.assertTrue(task.switch_tries[0].refused)
            task.switch_watch = False
            task.send_key('2')
            self.assertNotIn(1, task.switch_tries)


class SelectMembersTest(unittest.TestCase):
    """编队点人: 先在「角色选择」页签拿掉原来的人, 再按号位顺序点; 要用模板的人切到「模板角色」页签去点。"""

    def run_select(self, order, levels=None, chosen=(), found=None, low=LOW_TEMPLATE, missed=0, late=0):
        """missed: 游戏漏掉头几下点卡; late: 点了以后再看几眼才变成选中。"""
        calls, selected = [], set()
        lost, pending = iter([True] * missed), {}
        state = {'tab': TAB_OWN, 'last': None}

        def switch_tab(tab):
            calls.append(('tab', tab))
            state['tab'] = tab
            return True

        def find_card_scrolling(name, names):
            state['last'] = name
            if found is not None and (name, state['tab']) not in found:
                return None, None
            key = (name, state['tab'])
            if key in pending:
                pending[key] -= 1
                if pending[key] <= 0:
                    del pending[key]
                    selected.symmetric_difference_update({key})
            return SimpleNamespace(name=name, x=1.0, y=2.0, score=0.9, insufficient=False,
                                   selected=(name, state['tab']) in selected), None

        def click(x, y, after_sleep=0):
            key = (state['last'], state['tab'])
            calls.append(('click', *key))
            if next(lost, False):
                return
            if late:
                pending[key] = late
            else:
                selected.symmetric_difference_update({key})  # 点一下进队, 再点一下出队

        task = SimpleNamespace(
            heads=SimpleNamespace(all_names=lambda: [], has=lambda name: True), banned=set(), fatigue={},
            levels=dict(levels or {}), chosen=tuple(chosen), config=level_config(low=low), **LEVEL_ATTRS,
            switch_tab=switch_tab, clear_selection=lambda expected: calls.append('clear') or True,
            find_card_scrolling=find_card_scrolling, click=click, probe_for=lambda name, names: False,
            log_info=lambda message: None, sleep=lambda seconds: None)
        bind(task, 'level_line', 'low_policy', 'templates_for', 'put_in', 'click_card')
        with mock.patch('src.task.MatrixTask.CARD_WAIT', 0.05 if late else 0):
            result = MatrixTask.select_members(task, order)
        self.in_team = {name for name, _tab in selected}
        return result, calls, task.banned

    def test_missed_click_is_repeated(self):
        """点了没进队(2027-01-01 反馈: 游戏在最前面时点击会漏): 补点, 一共 3 下; 还不行就让上面把这一队重新编。"""
        order, click = ('Douling', 'Lumi'), ('click', 'Douling', TAB_OWN)
        for missed in (1, 2):
            result, calls, _banned = self.run_select(order, missed=missed)
            self.assertEqual(result, (True, '', False))
            self.assertEqual(calls.count(click), missed + 1)
            self.assertEqual(self.in_team, set(order))
        result, calls, banned = self.run_select(order, missed=3)
        self.assertEqual(result, (False, '点卜灵的卡没进队', SAME_TEAM))
        self.assertEqual((calls.count(click), banned), (3, set()))  # 人没问题: 不排除他

    def test_late_selection_is_not_clicked_off(self):
        """选中得晚: 多看几眼, 不急着再点(再点就把人拿掉了)。"""
        result, calls, _banned = self.run_select(('Douling', 'Lumi'), late=3)
        self.assertEqual(result, (True, '', False))
        self.assertEqual([call for call in calls if call[0] == 'click'],
                         [('click', 'Douling', TAB_OWN), ('click', 'Lumi', TAB_OWN)])
        self.assertEqual(self.in_team, {'Douling', 'Lumi'})

    def test_tab_or_old_team_stuck(self):
        """页签切不到、原来的人拿不掉也是没点上: 这一队重新编。"""
        for tab, cleared, reason in ((None, True, '切不到「角色选择」页签'), (TAB_OWN, False, '拿不掉原来队里的人')):
            task = SimpleNamespace(heads=SimpleNamespace(all_names=lambda: [], has=lambda name: True),
                                   templates_for=lambda order: (), switch_tab=lambda want: want == tab,
                                   clear_selection=lambda expected: cleared)
            self.assertEqual(MatrixTask.select_members(task, ('Douling',)), (False, reason, SAME_TEAM))

    def test_probe_opens_the_card_it_wants(self):
        """挨个点认不出的卡找人: 告诉 unknown_cards 找的是谁(像他的卡不跳过), 点开是他就留着。
        一直没点上: 右边写的还是上一个人, 不拿这张卡面记成他。"""
        point = (868.0, 386.0)
        self.assertEqual(self.run_probe([True]), (True, [point], ['Aemeath']))
        self.assertEqual(self.run_probe([False, True]), (True, [point] * 2, ['Aemeath']))
        self.assertEqual(self.run_probe([False] * 3), (False, [point] * 3, []))

    def run_probe(self, selected):
        """selected: 每次看那张卡选中没有。返回 (进队没有, 点了哪, 记了谁的卡面)。"""
        clicks, asked, learned = [], [], []
        card = SimpleNamespace(x=868.0, y=386.0, card_left=778.0, card_top=276.0)
        task = SimpleNamespace(
            width=2560, heads=SimpleNamespace(learn=lambda name, crop: learned.append(name)), list_layout=None,
            target_element=lambda name: None, scroll_list_to_top=lambda: None, next_frame=lambda: None,
            page_list_down=lambda frame: False, click=lambda x, y, after_sleep=0: clicks.append((x, y)),
            detail_member=lambda: 'Aemeath', log_info=lambda message: None)
        bind(task, 'click_card')

        def unknown(*args, target=None, **kwargs):
            asked.append(target)
            return [card]

        with mock.patch('src.task.MatrixTask.unknown_cards', side_effect=unknown), \
                mock.patch('src.task.MatrixTask.card_crop', return_value=np.zeros((2, 2, 3))), \
                mock.patch('src.task.MatrixTask.CARD_WAIT', 0), \
                mock.patch('src.task.MatrixTask.is_selected_card', side_effect=selected):
            done = MatrixTask.probe_for(task, 'Aemeath', [])
        self.assertEqual(asked, ['Aemeath'])
        return done, clicks, learned

    def test_template_member_from_its_tab(self):
        result, calls, _banned = self.run_select(('Douling', 'Lumi', 'Xiangliyao'), levels={'Lumi': 1, 'Douling': 90})
        self.assertEqual(result, (True, '', False))
        self.assertEqual(calls, [('tab', TAB_OWN), 'clear',
                                 ('tab', TAB_OWN), ('click', 'Douling', TAB_OWN),
                                 ('tab', TAB_TEMPLATE), ('click', 'Lumi', TAB_TEMPLATE),
                                 ('tab', TAB_OWN), ('click', 'Xiangliyao', TAB_OWN)])
        # 点名用模板的: 没练的设成不上场也照样从模板里选
        _result, calls, _banned = self.run_select(('Douling', 'Lumi'), chosen=('Douling',), low=LOW_SKIP)
        self.assertIn(('click', 'Douling', TAB_TEMPLATE), calls)
        self.assertIn(('click', 'Lumi', TAB_OWN), calls)

    def test_template_missing(self):
        found = {('Douling', TAB_OWN), ('Lumi', TAB_OWN)}  # 模板角色里没有灯灯: 不拿 1 级的凑, 换一队
        result, calls, banned = self.run_select(('Douling', 'Lumi'), levels={'Lumi': 1}, found=found)
        self.assertEqual(result, (False, '模板角色里没找到灯灯', True))
        self.assertEqual(banned, {'Lumi'})
        self.assertNotIn(('click', 'Lumi', TAB_OWN), calls)


class SwitchTabTest(unittest.TestCase):
    def run_switch(self, tab, seen):
        seen, clicks = iter(seen), []
        task = SimpleNamespace(next_frame=lambda: None, click_ref=lambda x, y, after_sleep=0: clicks.append((x, y)))
        with mock.patch('src.task.MatrixTask.list_tab', side_effect=lambda frame: next(seen)):
            return MatrixTask.switch_tab(task, tab), clicks

    def test_switch_tab(self):
        self.assertEqual(self.run_switch(TAB_OWN, [TAB_OWN]), (True, []))  # 已经在了: 不点
        self.assertEqual(self.run_switch(TAB_TEMPLATE, [TAB_OWN, TAB_TEMPLATE]),
                         (True, [LIST_TAB_CENTERS[TAB_TEMPLATE]]))
        self.assertEqual(self.run_switch(TAB_OWN, [None] * 4), (False, [LIST_TAB_CENTERS[TAB_OWN]] * 3))


class FakeChar:
    """切人挑目标(BaseCombatTask._choose_switch_target)要用到的那几样; 名字按号位是 卜灵 / 灯灯 / 相里要。"""
    NAMES = ('Douling', 'Lumi', 'Xiangliyao')

    def __init__(self, index, role):
        self.index = index
        self.is_main_dps, self.is_sub_dps, self.is_healer = role == 'main', role == 'sub', role == 'healer'
        self.char_type = SimpleNamespace(value={'main': 'MainDps', 'sub': 'SubDps', 'healer': 'Healer'}[role])
        self.buff_time, self.last_buff_time, self.last_switch_time, self.last_switch_in_time = 0, 0.0, -1.0, 0.0

    def __str__(self):
        return self.NAMES[self.index]

    def get_switch_priority(self, current_char=None, has_intro=False, target_low_con=False):
        return SwitchPriority.NORMAL

    def healer_full_con_switch_locked(self):
        return False

    def has_buff(self):
        return False

    def native_perform(self):
        return True

    def time_elapsed_accounting_for_freeze(self, since):
        return 100.0


class FallenTest(unittest.TestCase):
    """切人 10 秒没切上(框架报 failed switch chars): 那个人多半倒了, 这一局不再切他(12-09 1 级灯灯开场就倒了,
    框架反复切她, 每回白等 10 秒)。"""

    def make(self, fallen=()):
        task = object.__new__(MatrixTask)
        task.chars = [FakeChar(0, 'healer'), FakeChar(1, 'sub'), FakeChar(2, 'main')]
        task.fallen = set(fallen)
        task.switch_target = (None, 0.0)
        task.logs = []
        task.log_info = task.logs.append
        return task

    def test_switch_skips_fallen(self):
        task = self.make()
        current = task.chars[0]
        self.assertIs(task._choose_switch_target(current, True), task.chars[2])  # 有入场技: 先主C
        self.assertIs(task.switch_target[0], task.chars[2])
        task.fallen = {2}
        self.assertIs(task._choose_switch_target(current, True), task.chars[1])
        task.fallen = {1, 2}
        self.assertIs(task._choose_switch_target(current, True), current)  # 没人能切: 留在场上

    def test_note_failed_switch(self):
        task = self.make()
        task.switch_target = (task.chars[1], time.time())
        task.note_failed_switch(NotInCombatException('combat check not in combat'))
        self.assertEqual(task.fallen, set())
        task.note_failed_switch(NotInCombatException(FAILED_SWITCH))
        self.assertEqual(task.fallen, {1})
        self.assertEqual(task.logs, ['切不到灯灯(多半倒了), 这一局不再切他'])
        self.assertEqual(task.fallen_names(), ['灯灯'])
        task.note_failed_switch(NotInCombatException(FAILED_SWITCH))  # 记过了不再说
        self.assertEqual(len(task.logs), 1)
        task = self.make()
        task.switch_target = (task.chars[2], time.time() - 60)  # 挑目标是一分钟前的事: 不算他
        task.note_failed_switch(NotInCombatException(FAILED_SWITCH))
        self.assertEqual(task.fallen, set())


class ResultButtonsTest(unittest.TestCase):
    def test_return_only_on_the_result_page(self):
        def run(kind, buttons):
            clicks = []
            task = SimpleNamespace(read_page=lambda: Page(kind), ocr=lambda *args, **kwargs: buttons,
                                   click_box=lambda box, after_sleep=0: clicks.append(box.name),
                                   click_relative=lambda x, y, after_sleep=0: clicks.append((x, y)),
                                   cancel_overwrite=lambda: False)
            return MatrixTask.click_result_return(task), clicks

        self.assertEqual(run(PAGE_RESULT, [text('返回', 0.7, 0.9)]), (True, ['返回']))
        self.assertEqual(run(PAGE_TEAM, [text('返回', 0.7, 0.9)]), (False, []))
        self.assertTrue(run(PAGE_RESULT, [])[0])

    def test_overwrite_is_always_cancelled(self):
        """重打过的队点返回弹「成绩确认 是否覆盖奇点扩张队伍1的记录」(覆盖会重置后面所有队): 一律取消。12-14 实机原文。"""
        def run(texts):
            box = OverwriteBox(texts)
            return box.attach(SimpleNamespace(log_info=lambda message: None)).cancel_overwrite(), box.clicks

        dialog = [text('成绩确认', 0.1, 0.12), text('是否覆盖奇点扩张队伍1的记录？', 0.5, 0.2),
                  text('选择更新将重置当前队伍和后续所有队伍记录', 0.4, 0.61), text('取消', 0.56, 0.84),
                  text('确认', 0.8, 0.84)]
        self.assertEqual(run(dialog), (True, ['取消']))
        self.assertEqual(run(dialog[:3]), (True, [OVERWRITE_CANCEL_POINT]))  # 没读到「取消」点固定位置
        self.assertEqual(run([text('下一队伍', 0.8, 0.9)]), (False, []))

    def test_hub_told_by_its_entries(self):
        """险境强袭页的标题每季换(S3「心明魇灭」是艺术字读不对): 右边两块子模式和「共鸣者强化」入口都在就算。"""
        def on_hub(entry, cards):
            texts = {'matrix_boost_entry': entry, 'matrix_hub_cards': cards}
            return MatrixTask.on_hub(SimpleNamespace(ocr=lambda *args, name='', **kwargs: texts[name]))

        self.assertTrue(on_hub([text('共鸣者強化')], [text('稳态协议'), text('奇点扩张')]))
        self.assertFalse(on_hub([], [text('奇点扩张')]))
        self.assertFalse(on_hub([text('共鸣者强化')], []))

    def test_wrong_screen_ratio_stops_the_task(self):
        """不是 16:9(12-29 有人 2560x1600)不开始, 说清楚怎么改; 差一两个像素不算。"""
        for size in ((2560, 1440), (1920, 1080), (1600, 901), (0, 0)):
            MatrixTask.check_screen(SimpleNamespace(width=size[0], height=size[1]))
        with self.assertRaisesRegex(RuntimeError, '2560x1600.*16:9.*1920x1080'):
            MatrixTask.check_screen(SimpleNamespace(width=2560, height=1600))

    def test_book_blocked_inside_the_arena(self):
        """人站在挑战场地里点开始: 打不开索拉指南, 说清楚要先退出来。"""
        def message(tips):
            task = SimpleNamespace(
                name='自动矩阵', key_config={}, info_set=lambda *args: None, ensure_main=lambda **kwargs: None,
                send_key=lambda *args, **kwargs: None, in_team_and_world=lambda: False, wait_page=lambda *args, **kwargs: None,
                in_arena=lambda: bool(tips))
            with self.assertRaises(RuntimeError) as caught:
                MatrixTask.open_book_periodic(task)
            return str(caught.exception)

        self.assertIn('挑战场地里', message([text('与回音之钥交互开启挑战')]))
        self.assertIn('按 f2 没打开索拉指南', message([]))

    def test_start_inside_the_arena_never_restarts_the_fight(self):
        """人在场地里点开始(12-29 实机): 框架回大世界会按 esc 点弹框右边, 场地里那是「重新挑战」, 会重开正在打的这一局。
        没开打认提示、打着认倒计时, 都不按键不点; 都没认出时看弹框, 有「重新挑战」就关掉。普通副本照旧点确认退出。"""
        def start(cls, tip=(), timer=None, dialog=()):
            done, texts = [], {'endgame_arena_tip': tip, 'endgame_arena_restart': dialog}
            task = SimpleNamespace(
                ocr=lambda *args, match=None, name='', **kwargs: [item for item in texts[name] if match.search(item.name)],
                get_abyss_remaining_time=lambda force=False: timer, logged_in=False,
                in_team_and_world=lambda: True, in_realm=lambda: True, wait_in_team_and_world=lambda **kwargs: None,
                send_key=lambda key, **kwargs: done.append(key), click_dialog_right_button=lambda: done.append('右边按钮'))
            task.in_arena = lambda: cls.in_arena(task)
            task.esc_world_confirm = lambda: cls.esc_world_confirm(task)
            try:
                cls.is_main(task)
            except RuntimeError as e:
                self.assertIn('挑战场地里', str(e))
                done.append('提示')
            return done

        for cls in (MatrixTask, TowerTask, WastesTask):
            with self.subTest(cls.__name__):
                self.assertEqual(start(cls, tip=[text('与回音之钥交互开启挑战')]), ['提示'])
                self.assertEqual(start(cls, timer=98.4), ['提示'])
                self.assertEqual(start(cls, dialog=[text('返回'), text('重新挑战')]), ['esc', 'esc', '提示'])
                self.assertEqual(start(cls, dialog=[text('取消'), text('确认')]), ['esc', '右边按钮'])

    def test_progress_checked_against_the_last_score(self):
        """这队开打时的进度用上一队的得分核对: 没读出来、读错了都用得分推出来的(12-14 实机数)。"""
        enemies = (Enemy('飞廉之猩', (), ''), Enemy('达妮娅', (), ''), Enemy('无冠者', (), ''),
                   Enemy('辛吉勒姆', (), ''), Enemy('矩阵奇藏', (), '', True))
        solved = {(1, False): 4680.0, (2, False): 9159.0, (3, False): 20221.0, (1, True): 5667.0,
                  (2, True): 13456.0, (3, True): 22241.0}
        logs = []
        task = SimpleNamespace(season=Season(enemies=enemies, points=dict(solved)), log_info=logs.append,
                               pending=SimpleNamespace(start=Progress(2, 1, 0.9864), points=3433.0))
        got = MatrixTask.check_progress(task, Progress(2, 1, 0.15))
        self.assertAlmostEqual(got.hp, 0.6116, delta=0.001)
        self.assertIn('对不上', logs[-1])
        got = MatrixTask.check_progress(task, None)
        self.assertEqual(got.at(), (2, 1))
        self.assertIn('没读出来', logs[-1])
        right = Progress(2, 1, 0.6120)
        self.assertIs(MatrixTask.check_progress(task, right), right)
        task.season = Season(enemies=enemies)  # 分值没从记录解出来: 读到的照用
        wrong = Progress(2, 1, 0.15)
        self.assertIs(MatrixTask.check_progress(task, wrong), wrong)
        task.pending = None
        self.assertIsNone(MatrixTask.check_progress(task, None))

    def test_result_from_team_page(self):
        """打完没见到结算页、已经在编队页: 用总积分减开打前的算这队得分(12-14 实机: 132200 - 87902)。"""
        def run(panel, before=87902):
            logs = []
            task = SimpleNamespace(total_before=before, result_skipped=None, capture=lambda tag: None,
                                   log_info=logs.append, read_left_panel=lambda: panel)
            return MatrixTask.result_from_team_page(task, MatrixJob(MATRIX_SINGULARITY, 18, FIRE)), task.result_skipped

        result, skipped = run((132200, 0))
        self.assertEqual((result.team_score, result.total, skipped), (44298, 132200, 'next'))
        result, skipped = run((673, 673), before=0)  # 回到了刚打完这队的编队页
        self.assertEqual((result.team_score, skipped), (673, 'same'))
        self.assertIsInstance(run((None, 0))[0], str)
        self.assertIsInstance(run((132200, 0), before=None)[0], str)

    def test_fight_over_reads_at_most_once_a_second(self):
        reads = []
        task = SimpleNamespace(_over_checked=0.0,
                               ocr=lambda *args, **kwargs: reads.append(kwargs.get('name')) or [text('下一队伍', 0.8, 0.9)])
        with mock.patch('src.task.MatrixTask.time.time', side_effect=[100.0, 100.4, 101.2]):
            self.assertTrue(MatrixTask.fight_over(task))
            self.assertFalse(MatrixTask.fight_over(task))
            self.assertTrue(MatrixTask.fight_over(task))
        self.assertEqual(len(reads), 2)

    def test_current_score(self):
        self.assertEqual(parse_current_score('总积分673当前队伍得分0'), 0)  # 12-14 实机: 没打过的第 2 队
        self.assertEqual(parse_current_score('总积分 673 当前队伍得分 673'), 673)
        self.assertEqual(parse_total_score('总积分132200当前队伍得分0'), 132200)
        self.assertIsNone(parse_total_score('当前队伍得分0'))
        self.assertIsNone(parse_current_score('第1轮得分倍率：1.00'))

    def test_confirm_list_never_blind_clicks_on_the_team_page(self):
        """「确定」认不出字: 只有还在角色编队页才点它的位置; 编队页同一个地方是「前往」(点了就开打)。"""
        def run(kind, buttons):
            clicks = []
            pages = iter([kind, PAGE_TEAM, PAGE_TEAM])
            task = SimpleNamespace(read_page=lambda: Page(next(pages)), ocr=lambda *args, **kwargs: buttons,
                                   click_box=lambda box, after_sleep=0: clicks.append(box.name),
                                   click_relative=lambda x, y, after_sleep=0: clicks.append((x, y)),
                                   wait_page=lambda predicate, time_out=0: Page(PAGE_TEAM))
            return MatrixTask.confirm_list(task), clicks

        self.assertEqual(run(PAGE_LIST, [text('确定', 0.86, 0.9)]), (True, ['确定']))
        self.assertEqual(run(PAGE_LIST, []), (True, [LIST_CONFIRM_POINT]))
        self.assertEqual(run(PAGE_TEAM, []), (True, []))  # 已经回编队页了: 不点


# 覆盖框(12-14 实机截图, 1280 宽量的位置): 左边原记录、右边新记录, 「重置后总积分」两边是总分
OVERWRITE_TEXTS = [
    text('成绩确认', 0.07, 0.10), text('是否覆盖奇点扩张队伍1的记录？', 0.36, 0.18), text('原记录', 0.11, 0.26),
    text('新记录！', 0.56, 0.26), text('挑战进度', 0.105, 0.455), text('轮次1', 0.33, 0.455), text('1/5', 0.40, 0.455),
    text('挑战进度', 0.555, 0.455), text('轮次1', 0.79, 0.455), text('1/5', 0.86, 0.455),
    text('队伍积分', 0.105, 0.508, width=0.055), text('673', 0.415, 0.508),
    text('队伍积分', 0.555, 0.508, width=0.055), text('768(+95)', 0.83, 0.508, width=0.06),
    text('选择更新将重置当前队伍和后续所有队伍记录', 0.13, 0.59, width=0.35),
    text('重置后总积分', 0.125, 0.672), text('673', 0.567, 0.672), text('768', 0.83, 0.672),
    text('取消', 0.55, 0.82), text('确认', 0.785, 0.82),
]


def overwrite_texts(old='673', new='768(+95)', team=1):
    texts = list(OVERWRITE_TEXTS)
    texts[1] = text(f'是否覆盖奇点扩张队伍{team}的记录？', 0.36, 0.18)
    texts[11] = text(old, 0.415, 0.508)
    texts[13] = text(new, 0.83, 0.508, width=0.06)
    return texts


class OverwriteBox:
    """假的几页: 结算页 → 「下一队伍」→ 覆盖框 → 取消 / 确认 → 下一队的编队页。lost: 点框的前几下游戏没收到;
    unread: 框关了, 但认不出换到了哪一页。kept: 游戏里最后留的是哪个记录。"""
    KINDS = {'result': PAGE_RESULT, 'box': PAGE_OVERWRITE, 'next': PAGE_TEAM, 'unread': PAGE_UNKNOWN}

    def __init__(self, texts, at='box', lost=0, unread=False):
        self.texts, self.at, self.lost, self.unread = texts, at, lost, unread
        self.clicks, self.kept = [], None

    def click(self, what):
        self.clicks.append(what)
        if what == '下一队伍':
            assert self.at == 'result', self.at
            self.at = 'box'
        elif self.lost > 0:
            self.lost -= 1
        else:
            assert self.at == 'box', self.at  # 框关了就不该再点: 那底下是编队页
            self.kept = 'new' if what in ('确认', OVERWRITE_CONFIRM_POINT) else 'old'
            self.at = 'unread' if self.unread else 'next'

    def attach(self, task):
        """把这几页挂到假的 task 上, 走真的 answer_overwrite。"""
        def wait_page(predicate, time_out=0):
            page = task.read_page()
            return page if predicate(page) else None

        task.read_page = lambda: Page(self.KINDS[self.at])
        task.wait_page = wait_page
        task.ocr = lambda *args, **kwargs: self.texts if self.at == 'box' else []
        task.wait_ocr = lambda *args, **kwargs: [text('下一队伍', 0.86, 0.9)] if self.at == 'result' else []
        task.click_box = lambda box, after_sleep=0: self.click(box.name)
        task.click_relative = lambda x, y, after_sleep=0: self.click((x, y))
        task.capture = lambda tag: None
        return bind(task, 'answer_overwrite', 'read_overwrite', 'cancel_overwrite', 'press_next_team',
                    'settle_overwrite')


class OverwriteTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_overwrite(OVERWRITE_TEXTS), Overwrite(673, 768, 95, 1))
        self.assertTrue(parse_overwrite(OVERWRITE_TEXTS).better())
        worse = parse_overwrite(overwrite_texts('5964', '4100(-1864)'))
        self.assertEqual((worse.old, worse.new, worse.delta, worse.better()), (5964, 4100, -1864, False))
        self.assertEqual(parse_overwrite(overwrite_texts('673', '768（+95）')).delta, 95)  # 全角括号
        self.assertEqual(parse_overwrite(overwrite_texts('673', '768（＋95）')), Overwrite(673, 768, 95, 1))  # 全角加号
        self.assertTrue(parse_overwrite(overwrite_texts('673', '768')).better())  # 没读到差: 比两个数
        self.assertFalse(parse_overwrite(overwrite_texts('673', '673')).better())  # 一样高不换
        self.assertIsNone(parse_overwrite(OVERWRITE_TEXTS[:12]).better())  # 新记录没读到
        inline = [text('队伍积分673', 0.105, 0.508), text('队伍积分768(+95)', 0.555, 0.508)]
        self.assertEqual(parse_overwrite(inline), Overwrite(673, 768, 95))
        asked = [text('是否覆盖奇点扩张队伍12的记录?', 0.36, 0.18)]
        self.assertEqual(parse_overwrite(asked).team, 12)

    def test_answer(self):
        run = self.answer
        shown, keep, clicks, logs = run(OVERWRITE_TEXTS, lambda info: info.better())
        self.assertEqual((shown, keep, clicks), (True, True, ['确认']))  # 「成绩确认」那个标题不当按钮
        self.assertIn('原记录 673, 新记录 768(+95) → 确认', logs[0])
        self.assertEqual(run(OVERWRITE_TEXTS, lambda info: False)[2], ['取消'])
        self.assertEqual(run(OVERWRITE_TEXTS[:-2], lambda info: True)[2], [OVERWRITE_CONFIRM_POINT])
        self.assertEqual(run(OVERWRITE_TEXTS[:-2], lambda info: None)[2], [OVERWRITE_CANCEL_POINT])
        self.assertEqual(run([text('下一队伍', 0.8, 0.9)], lambda info: True)[:3], (False, False, []))

    def answer(self, texts, decide, **box):
        logs = []
        box = OverwriteBox(texts, **box)
        shown, keep, _info = box.attach(SimpleNamespace(log_info=logs.append)).answer_overwrite(decide)
        return shown, keep, box.clicks, logs

    def test_lost_click_is_pressed_again(self):
        """点了游戏没收到, 框还开着: 再点同一个按钮(只点一次的话, 后面看到框还在会点取消, 分高的新记录就没了)。"""
        for want, name in ((True, '确认'), (False, '取消')):
            for lost in (1, 2):
                shown, keep, clicks, logs = self.answer(OVERWRITE_TEXTS, lambda info: want, lost=lost)
                self.assertEqual((shown, keep, clicks), (True, want, [name] * (lost + 1)))
                self.assertEqual(sum(f'「{name}」没点上, 再点一次' in line for line in logs), lost, logs)
            shown, keep, clicks, logs = self.answer(OVERWRITE_TEXTS, lambda info: want, lost=99)  # 一直没反应
            self.assertEqual((shown, keep, clicks), (True, None, [name] * BACK_TRIES))
            self.assertIn(f'「{name}」点了 {BACK_TRIES} 次都没反应', logs[-1])
        # 框关了、换页慢认不出来: 不再点
        self.assertEqual(self.answer(OVERWRITE_TEXTS, lambda info: True, unread=True)[:3], (True, True, ['确认']))


# 主页右边队伍列表(12-14 实机截图 g6, 14 队打完, 选中第 15 个空队)
MAIN_ROWS = [
    text('11 ·', 0.468, 0.28), text('第3轮', 0.765, 0.27), text('5/5', 0.79, 0.30), text('+46718', 0.89, 0.28),
    text('12·', 0.468, 0.387), text('第4轮', 0.765, 0.377), text('1/5', 0.79, 0.407), text('+6264', 0.895, 0.387),
    text('13.', 0.468, 0.494), text('第4轮', 0.765, 0.484), text('1/5', 0.79, 0.514), text('+641', 0.90, 0.494),
    text('14', 0.468, 0.601), text('第4轮', 0.765, 0.591), text('1/5', 0.79, 0.621), text('+1240', 0.895, 0.601),
    text('15 ·', 0.462, 0.707),
]


class RetryPages:
    """回打过的位置重打要走的几页(假的): 结算页「返回」/ 下一队的编队页点叉 → 主页 → 选一行 → 「重新挑战」→ 提示框「确认」→
    这个位置的编队页。lost: {哪一步: 前几下游戏没收到}; odd: 点「重新挑战」弹的是别的框; other: 主页上选着的是别的队。"""
    STEPS = {'返回': ('result', 'slot'), '叉': ('next', 'main'), '行': ('main', 'row'),
             '重新挑战': ('row', 'prompt'), '确认': ('prompt', 'slot'), '取消': ('odd', 'row')}
    KINDS = {'result': PAGE_RESULT, 'next': PAGE_TEAM, 'slot': PAGE_TEAM, 'main': PAGE_MAIN, 'row': PAGE_MAIN,
             'prompt': PAGE_DIALOG, 'odd': PAGE_DIALOG}

    def __init__(self, number=14, score=1240, at='next', lost=None, odd=False, other=False):
        self.number, self.score, self.at, self.odd, self.other = number, score, at, odd, other
        self.lost = dict(lost or {})
        self.clicks = []

    def click(self, step):
        self.clicks.append(step)
        if self.lost.get(step, 0) > 0:
            self.lost[step] -= 1
            return
        came_from, to = self.STEPS[step]
        assert self.at == came_from, (step, self.at)  # 只该在这一步的页面上点
        self.at = 'odd' if self.odd and to == 'prompt' else to

    def texts(self, name):
        if name == 'matrix_return':
            return [text('返回', 0.7, 0.9)] if self.at == 'result' else []
        if name == 'matrix_main_list' and self.at in ('main', 'row'):
            return [text(f'{self.number:02d}', 0.468, 0.601), text(f'+{self.score}', 0.895, 0.601),
                    text(f'{self.number + 1:02d} ·', 0.462, 0.707)]
        if name == 'matrix_rechallenge':
            return [text('重新挑战', 0.80, 0.89)] if self.at == 'row' or self.other and self.at == 'main' else []
        prompt = [text('重新挑战并保存挑战结果后将重置当前队伍和当前队伍之后的所有记录，是', 0.25, 0.44)]
        buttons = [text('取消', 0.31, 0.61), text('确认', 0.63, 0.61)]
        if name == 'matrix_rechallenge_prompt':
            return prompt if self.at == 'prompt' else []
        if name == 'matrix_dialog':
            return {'prompt': prompt + buttons, 'odd': [text('是否重置全部记录', 0.3, 0.44)] + buttons}.get(self.at, [])
        return []

    def attach(self, task):
        """把这几页挂到假的 task 上, 走真的 back_to_slot / rechallenge。"""
        def wait_page(predicate, time_out=0):
            page = task.read_page()
            return page if predicate(page) else None

        task.read_page = lambda: Page(self.KINDS[self.at])
        task.wait_page = wait_page
        task.ocr = lambda *args, match=None, name='', **kwargs: self.texts(name)
        task.wait_ocr = lambda *args, match=None, time_out=0, name='', **kwargs: self.texts(name)
        task.click_ref = lambda x, y, after_sleep=0: self.click('叉')
        task.click_relative = lambda x, y, after_sleep=0: self.click('行')
        task.click_box = lambda box, after_sleep=0: self.click(box.name)
        task.read_team_info = lambda: TeamInfo(self.number if self.at == 'slot' else self.number + 1)
        task.read_left_panel = lambda: (60000, self.score if self.at == 'slot' else 0)
        task.sleep = lambda seconds: None
        task.height = 1440
        return bind(task, 'back_to_slot', 'rechallenge', 'press_until', 'came_to', 'handle_dialog')


class MainRowTest(unittest.TestCase):
    def test_find_team_row(self):
        row = find_team_row(MAIN_ROWS, 14)
        self.assertEqual(row.name, '14')
        self.assertIsNone(find_team_row(MAIN_ROWS, 13))  # 下面还有打过的第 14 队: 重新挑战会清掉它
        self.assertIsNone(find_team_row(MAIN_ROWS, 15))  # 空队(没得分)
        self.assertIsNone(find_team_row(MAIN_ROWS, 16))
        self.assertIsNone(find_team_row(MAIN_ROWS[:12], 14))
        self.assertEqual(find_team_row(MAIN_ROWS, 14, 1240).name, '14')
        self.assertEqual(find_team_row(MAIN_ROWS, 14, 9999).name, '14')  # 记着的分不对, 但队号读出来正是它
        self.assertIsNone(find_team_row(MAIN_ROWS, 13, 641))

    def test_find_low_team_row(self):
        """队号 01~09 读不稳(12-14 实机: 「06」读成「0」、「08」整个读丢、「09」拆成「0」「9」两块), 按得分框认最下面那行。"""
        rows = [
            text('0', 0.468, 0.28), text('+558', 0.895, 0.28),
            text('7', 0.474, 0.387), text('+2706', 0.895, 0.387),
            text('+2084', 0.895, 0.494),
            text('0', 0.462, 0.601), text('9', 0.476, 0.601), text('+4536', 0.895, 0.601),
            text('10 ·', 0.462, 0.707),
        ]
        self.assertEqual(find_team_row(rows, 9, 4536).name, '9')
        self.assertEqual(find_team_row(rows, 9).name, '9')
        self.assertIsNone(find_team_row(rows, 8, 2084))  # 下面还有打过的第 9 队
        self.assertIsNone(find_team_row(rows, 10, 4536))  # 空队
        dropped = rows[:5]  # 第 8 队是最后打的, 队号整个读丢
        row = find_team_row(dropped, 8, 2084)
        self.assertEqual(row.name, '+2084')
        self.assertIsNone(find_team_row(dropped, 8, 2706))  # 得分对不上、队号也没读出来: 不点
        self.assertIsNone(find_team_row([text('11 ·', 0.468, 0.28), text('+46718', 0.89, 0.28)], 1, 46718))

    def test_rechallenge(self):
        """从下一队的编队页: 关掉回主页 → 点第 14 队那行 → 右下「重新挑战」→ 提示写着保存了才清记录 → 确认。"""
        clicks = []
        pages = iter([Page(PAGE_TEAM)])
        prompt = [text('重新挑战并保存挑战结果后将重置当前队伍和当前队伍之后的所有记录，是', 0.25, 0.44),
                  text('否继续', 0.47, 0.48), text('取消', 0.31, 0.61), text('确认', 0.63, 0.61)]

        def ocr(*args, name=None, **kwargs):
            return {'matrix_main_list': MAIN_ROWS, 'matrix_dialog': prompt,
                    'matrix_rechallenge': [text('重新挑战', 0.80, 0.89)]}.get(name, [])

        def wait_ocr(*args, name=None, **kwargs):
            return {'matrix_rechallenge': [text('重新挑战', 0.80, 0.89)], 'matrix_rechallenge_prompt': prompt[:1]
                    }.get(name, [])

        task = SimpleNamespace(read_page=lambda: next(pages, Page(PAGE_MAIN)), height=1440,
                               wait_page=lambda predicate, time_out=0: Page(PAGE_MAIN) if predicate(Page(PAGE_MAIN))
                               else Page(PAGE_TEAM), ocr=ocr, wait_ocr=wait_ocr, log_info=lambda message: None,
                               capture=lambda tag: None,
                               click_ref=lambda x, y, after_sleep=0: clicks.append(('ref', x, y)),
                               click_relative=lambda x, y, after_sleep=0: clicks.append((round(x, 3), round(y, 3))),
                               click_box=lambda box, after_sleep=0: clicks.append(box.name), sleep=lambda seconds: None)
        bind(task, 'press_until', 'came_to')
        slot = SimpleNamespace(number=14, label='奇点扩张 第 14 队')
        self.assertTrue(MatrixTask.rechallenge(task, slot))
        self.assertEqual(clicks, [('ref', *CLOSE_REF), (MAIN_ROW_CLICK_X, 0.616), '重新挑战', '确认'])
        clicks.clear()
        slot.number = 13  # 下面还有打过的队: 不点
        self.assertFalse(MatrixTask.rechallenge(task, slot))
        self.assertEqual(clicks, [])

    def go_back(self, from_result=False, **pages):
        """走一遍回第 14 队 -> (回去了没有, 点了什么, 日志)。"""
        logs = []
        pages = RetryPages(at='result' if from_result else 'next', **pages)
        task = pages.attach(SimpleNamespace(log_info=logs.append, capture=lambda tag: None))
        slot = SimpleNamespace(number=14, label='第 14 队', best_score=1240.0)
        return task.back_to_slot(slot, from_result=from_result), pages.clicks, logs

    WAY = ['叉', '行', '重新挑战', '确认']

    def test_lost_click_is_pressed_again(self):
        """12-30 第 14 队: 点叉那一下被闪过来的窗口吞了, 只点一次就放弃。路上哪一步没点上都再点, 日志说一声。"""
        self.assertEqual(self.go_back()[:2], (True, self.WAY))
        self.assertEqual(self.go_back(from_result=True)[:2], (True, ['返回']))
        for step in self.WAY:
            for times in (1, 2):
                ok, clicks, logs = self.go_back(lost={step: times})
                at = self.WAY.index(step)
                self.assertEqual((ok, clicks), (True, self.WAY[:at] + [step] * times + self.WAY[at:]))
                self.assertEqual(sum('没点上, 再点一次' in line for line in logs), times, logs)
        ok, clicks, logs = self.go_back(from_result=True, lost={'返回': 1})
        self.assertEqual((ok, clicks), (True, ['返回', '返回']))

    def test_stuck_step_is_logged(self):
        """点了 BACK_TRIES 次都没反应: 停下, 写明卡在哪一步, 后面的不点。"""
        words = {'叉': '编队页右上角的叉', '行': '主页列表里这一行', '重新挑战': '主页的「重新挑战」', '确认': '提示框的「确认」'}
        for step, word in words.items():
            ok, clicks, logs = self.go_back(lost={step: 99})
            self.assertEqual((ok, clicks), (False, self.WAY[:self.WAY.index(step)] + [step] * BACK_TRIES))
            self.assertIn(f'{word}点了 {BACK_TRIES} 次都没反应', logs[-1])
        ok, clicks, logs = self.go_back(from_result=True, lost={'返回': 99})
        self.assertEqual((ok, clicks), (False, ['返回'] * BACK_TRIES))
        self.assertIn(f'结算页的「返回」点了 {BACK_TRIES} 次都没反应', logs[-1])

    def test_never_confirms_another_dialog(self):
        """点「重新挑战」弹的不是「重新挑战并保存…」: 只点取消, 框里写的什么记进日志。"""
        ok, clicks, logs = self.go_back(odd=True)
        self.assertFalse(ok)
        self.assertNotIn('确认', clicks)
        self.assertIn('取消', clicks)
        self.assertTrue(any('是否重置全部记录' in line and '取消' in line for line in logs), logs)

    def test_other_team_selected(self):
        """认不出要点的那一行、主页右下却有「重新挑战」(选着的是别的队): 不点它。"""
        logs = []
        pages = RetryPages(other=True)
        task = pages.attach(SimpleNamespace(log_info=logs.append, capture=lambda tag: None))
        slot = SimpleNamespace(number=12, label='第 12 队', best_score=641.0)  # 它下面还有打过的第 14 队
        self.assertFalse(task.back_to_slot(slot, from_result=False))
        self.assertEqual(pages.clicks, ['叉'])
        self.assertIn('主页列表里没认出这一行(或者它下面还有打过的队)', logs[-1])


class RetryRuleTest(unittest.TestCase):
    """打差了重打(12-14 用户要的): 同一队打两次还不行换一队, 最多三队, 留分最高的。"""
    UNIT = 4680.0  # 第 1 轮一只怪满血的分

    def test_underperformed(self):
        A = frozenset({'Camellya', 'Sanhua', 'Verina'})
        self.assertTrue(underperformed(Attempt(A, 1145, 6389), self.UNIT))  # 12-14 椿: 36 秒倒人
        self.assertFalse(underperformed(Attempt(A, 5000, 6389), self.UNIT))  # 估分的七成八
        self.assertFalse(underperformed(Attempt(A, 400, 650), self.UNIT))  # 凑数队: 少的分不够一局
        self.assertTrue(underperformed(Attempt(A, 8500, 10000, fallen=True), self.UNIT))  # 有人倒了要到九成
        self.assertFalse(underperformed(Attempt(A, 9200, 10000, fallen=True), self.UNIT))
        self.assertTrue(underperformed(Attempt(A, 3000, None, fallen=True), self.UNIT))  # 没有估分只看倒没倒
        self.assertFalse(underperformed(Attempt(A, 3000, None), self.UNIT))

    def test_underperformed_by_own_low(self):
        """用户 12-31: 看这队自己平时最差的两成, 不看打到估分的几成: 忽高忽低的队不反复重打, 一直很稳的少一点也算打差。"""
        A = frozenset({'Hiyuki', 'Lucilla', 'Suisui'})
        self.assertFalse(underperformed(Attempt(A, 6000, 10000, low=5500), self.UNIT))  # 估分的六成, 它常这样
        self.assertTrue(underperformed(Attempt(A, 5000, 10000, low=5500), self.UNIT))
        self.assertTrue(underperformed(Attempt(A, 8500, 10000, low=9000), self.UNIT))  # 很稳的队
        self.assertFalse(underperformed(Attempt(A, 9100, 10000, low=9500), self.UNIT))  # 少的分不够一局
        self.assertTrue(underperformed(Attempt(A, 8500, 10000, True, low=5500), self.UNIT))  # 有人倒了照旧到九成

    def test_next_try(self):
        A, B, C = frozenset('a'), frozenset('b'), frozenset('c')

        def bad(members):
            return Attempt(members, 3000, 10000)

        good = Attempt(A, 9000, 10000)
        self.assertIsNone(next_try([good], 4, self.UNIT))
        self.assertEqual(next_try([bad(A)], 4, self.UNIT), RETRY_SAME)
        self.assertEqual(next_try([bad(A), bad(A)], 4, self.UNIT), RETRY_SWAP)
        self.assertEqual(next_try([bad(A), bad(A), bad(B)], 4, self.UNIT), RETRY_SAME)
        self.assertEqual(next_try([bad(A), bad(A), bad(B), bad(B)], 4, self.UNIT), RETRY_SWAP)
        self.assertIsNone(next_try([bad(A), bad(A), bad(B), bad(B), bad(C)], 4, self.UNIT))  # 多打满 4 次
        self.assertIsNone(next_try([bad(A), bad(A), bad(B), bad(B), bad(C), bad(C)], 9, self.UNIT))  # 试满三队
        self.assertIsNone(next_try([bad(A), bad(A)], 1, self.UNIT))
        self.assertIsNone(next_try([bad(A)], 0, self.UNIT))
        blind = Attempt(A, 3000, None, fallen=True)
        self.assertEqual(next_try([blind], 4, self.UNIT), RETRY_SAME)
        self.assertIsNone(next_try([blind, blind], 4, self.UNIT))  # 没有估分不换队

    def test_axes_counted_apart(self):
        """12-30 爱琳莫: 椰果轴 10415、8445, 换轮椅轴倒了人 6411 → 轮椅轴才打一次, 再打一次; 还不行才换队。"""
        A, unit = frozenset({'Aemeath', 'Linnai', 'Mornye'}), 10000.0
        coco = [Attempt(A, 10415, 29653, axis='coco'), Attempt(A, 8445, 29653, axis='coco')]
        floor = Attempt(A, 6411, 30572, True, axis='wheelchair')
        self.assertEqual(next_try([*coco, floor], 4, unit), RETRY_SAME)
        self.assertEqual(next_try([*coco, floor, floor], 4, unit), RETRY_SWAP)
        self.assertIsNone(next_try([*coco, floor], 2, unit))  # 一共只让多打两次
        self.assertIsNone(next_try([*coco, Attempt(A, 29844, 30572, axis='wheelchair')], 4, unit))  # 保底打出来了

    def test_judged_on_the_best(self):
        """已经有一次打得不差: 后来再打的(打得不差再打的、比卡的)打差了也不重打, 覆盖框留的是好的那次。"""
        A = frozenset('a')
        self.assertIsNone(next_try([Attempt(A, 9000, 10000), Attempt(A, 3000, 10000)], 4, self.UNIT))
        self.assertEqual(next_try([Attempt(A, 3000, 10000), Attempt(A, 2000, 10000)], 4, self.UNIT), RETRY_SWAP)

    def test_retry_gain(self):
        """再打一局估多拿多少分: 打得和估的一样、一局浮动两成, 大约多拿记录的一成三; 打得越多越拿得准(少),
        浮动越大越多, 记录比这队平常高得多就几乎没有; 只有估分、只有打过的分也能算。"""
        once = retry_gain(10000, [10000], 10000, 0.2)
        self.assertAlmostEqual(once, 1261, delta=15)
        self.assertLess(retry_gain(10000, [10000, 10000, 10000], 10000, 0.2), once)
        self.assertGreater(retry_gain(10000, [10000], 10000, 0.3), once)
        self.assertLess(retry_gain(10000, [10000, 6000], 10000, 0.2), once)  # 另一次打得少: 这队平常没那么高
        self.assertLess(retry_gain(10000, [16000], 16000, 0.2), 0.08 * 16000)  # 模型估得低: 往低里拉一点
        self.assertLess(retry_gain(5000, [5000], 20000, 0.2), 10)
        self.assertGreater(retry_gain(None, [10000], 10000, 0.2), 0)
        self.assertGreater(retry_gain(10000, [], 10000, 0.2), 0)
        self.assertEqual(retry_gain(None, [], 10000, 0.2), 0)
        self.assertEqual(retry_gain(10000, [10000], 0, 0.2), 0)
        # 12-18 实机: 同一个位置重打的浮动只有 0.03 左右, 打过一次就差不多听打出来的: 只有记录的 1.7% 上下
        self.assertAlmostEqual(retry_gain(30000, [30000], 30000, 0.03), 520, delta=10)
        self.assertLess(retry_gain(60000, [30000], 30000, 0.03), 700)  # 模型估高一倍也只多一点

    def test_restarts_count_as_tries(self):
        """局里倒人重开过还打差了: 这队已经算打过两次, 直接换队, 不再原队重打。"""
        A = frozenset('a')
        self.assertEqual(next_try([Attempt(A, 3000, 10000, True, restarts=1)], 4, self.UNIT), RETRY_SWAP)
        self.assertEqual(next_try([Attempt(A, 3000, 10000, True, restarts=3)], 4, self.UNIT), RETRY_SWAP)
        self.assertEqual(next_try([Attempt(A, 3000, 10000, True)], 4, self.UNIT), RETRY_SAME)
        self.assertIsNone(next_try([Attempt(A, 3000, None, True, restarts=1)], 4, self.UNIT))  # 没有估分不换队
        self.assertIsNone(next_try([Attempt(A, 9500, 10000, True, restarts=1)], 4, self.UNIT))  # 打得还行

    def test_worth_and_refund(self):
        self.assertTrue(worth_trying(10000, 5000, self.UNIT))
        self.assertFalse(worth_trying(5500, 5000, self.UNIT))
        self.assertTrue(worth_trying(None, 5000, self.UNIT))
        fatigue = {'Changli': 0, 'Verina': 1}
        refund(fatigue, ('Changli', 'Mortefi', 'Verina'))
        self.assertEqual(fatigue, {'Changli': 1, 'Mortefi': 1, 'Verina': 2})


class CocoRuleTest(unittest.TestCase):
    """椰果轴凹分(12-20 用户: 凹出来就是赚了, 凹不出来再用轮椅轴保一下下限)。"""
    A = frozenset('a')

    def tries(self, *scores, restarts=0):
        return [Attempt(self.A, score, 10000, restarts=restarts) for score in scores]

    def test_step(self):
        self.assertIsNone(coco_step(self.tries(10000), 10000, 2, 4))  # 到了轮椅轴的估分: 凹出来了
        self.assertEqual(coco_step(self.tries(7000), 10000, 2, 4), RETRY_COCO)
        self.assertEqual(coco_step(self.tries(7000, 8000), 10000, 2, 4), RETRY_FLOOR)  # 凹满 2 次
        self.assertEqual(coco_step(self.tries(7000, 8000), 10000, 3, 4), RETRY_COCO)
        self.assertEqual(coco_step(self.tries(7000, restarts=1), 10000, 2, 4), RETRY_FLOOR)  # 局里重开也算一次
        self.assertEqual(coco_step(self.tries(7000), 10000, 3, 1), RETRY_FLOOR)  # 再凹就留不出保底那局
        self.assertEqual(coco_step(self.tries(7000, 8000), 10000, 5, 2), RETRY_FLOOR)
        self.assertIsNone(coco_step(self.tries(7000, 8000), 10000, 5, 1))  # 打满了
        self.assertIsNone(coco_step(self.tries(7000), 10000, 2, 0))
        self.assertEqual(coco_step(self.tries(99999), None, 2, 4), RETRY_COCO)  # 估不出轮椅轴的分: 当没到
        self.assertIsNone(coco_step([], 10000, 2, 4))

    def test_middle_step(self):
        """12-31 用户: 椰果轴凹两次没到 → 进阶轴 → 还没到 → 轮椅轴。"""
        self.assertEqual(coco_step(self.tries(7000), 10000, 2, 4, True), RETRY_COCO)
        self.assertEqual(coco_step(self.tries(7000, 8000), 10000, 2, 4, True), RETRY_MIDDLE)
        once, twice = self.tries(7000, 8000, 9000), self.tries(7000, 8000, 9000, 9100)  # 后面 1 / 2 次是进阶轴
        self.assertEqual(coco_step(once, 10000, 2, 4, False, once[2:]), RETRY_COCO)  # 进阶轴也打两次
        self.assertEqual(coco_step(twice, 10000, 2, 4, False, twice[2:]), RETRY_FLOOR)
        self.assertEqual(coco_step(once, 10000, 2, 3, False, once[2:]), RETRY_FLOOR)  # 只剩一局: 留给保底
        self.assertIsNone(coco_step(self.tries(7000, 8000, 10500), 10000, 2, 4, False, self.tries(10500)))  # 进阶轴打到了
        self.assertEqual(coco_step(self.tries(7000, 8000), 10000, 2, 2, True), RETRY_FLOOR)  # 只剩一局: 留给保底

    def test_middle_of(self):
        mixed = Pools(ranked=[FIRE, ICE], natives=[], manual={}, middle=[FIRE_MIDDLE])
        self.assertIs(middle_of(mixed, FIRE), FIRE_MIDDLE)
        self.assertIsNone(middle_of(mixed, ICE))
        self.assertIsNone(middle_of(mixed, FIRE_MIDDLE))  # 这队最稳的就是进阶轴: 它自己保底
        self.assertIsNone(middle_of(pools(), FIRE))

    def test_coco_of(self):
        mixed = Pools(ranked=[FIRE, ICE], natives=[], manual={},
                      advanced=[FIRE_COCO, coco('Carlotta', 'Zhezhi', 'ShoreKeeper')])
        self.assertIs(coco_of(mixed, FIRE), FIRE_COCO)
        self.assertIsNone(coco_of(mixed, ELEC))  # 没有椰果轴
        self.assertIsNone(coco_of(mixed, FIRE_COCO))  # 本来就是椰果轴
        native = Candidate(entry=replace(FIRE.entry, kind=KIND_NATIVE), order=FIRE.order)
        self.assertIsNone(coco_of(mixed, native))
        self.assertIsNone(coco_of(pools(), FIRE))  # 没开「允许进阶轴」: 没有椰果轴
        best = coco('Changli', 'Mortefi', 'Verina', score=70, name='椰果2')
        self.assertIs(coco_of(replace(mixed, advanced=[best, FIRE_COCO]), FIRE), best)  # 排在前面的(分高的)
        rover = team('Rover', 'Changli', 'Verina', rover_form=Elements.FIRE)
        other_form = coco('Rover', 'Changli', 'Verina', rover_form=Elements.WIND)
        self.assertIsNone(coco_of(replace(mixed, advanced=[other_form]), rover))  # 漂泊者形态不一样
        mornye = team('Aemeath', 'Linnai', 'Mornye')
        fusion = coco('Aemeath', 'Linnai', 'Mornye', char_modes={'Aemeath': '聚爆'})
        tune = coco('Aemeath', 'Linnai', 'Mornye')
        self.assertIsNone(coco_of(replace(mixed, advanced=[fusion]), mornye))  # 模态不一样
        self.assertIs(coco_of(replace(mixed, advanced=[fusion, tune]), mornye), tune)

    def make_task(self, **config):
        logs = []
        task = SimpleNamespace(sub=MATRIX_SINGULARITY, auto=True, log_info=logs.append,
                               pools=Pools(ranked=[FIRE, ICE], natives=[], manual={}, advanced=[FIRE_COCO]),
                               config={MatrixTask.CONFIG_TARGET: 0, **config},
                               CONFIG_TARGET=MatrixTask.CONFIG_TARGET)
        return bind(task, 'coco_job', 'coco_limit', 'retry_limit', 'target_score'), logs

    def test_coco_job(self):
        """挑到的队有椰果轴: 先用它凹, 挑到的轮椅轴留着保底。"""
        task, logs = self.make_task()
        job = task.coco_job(MatrixJob(MATRIX_SINGULARITY, 5, FIRE), '第 5 队')
        self.assertIs(job.candidate, FIRE_COCO)
        self.assertIs(job.floor, FIRE)
        self.assertEqual(logs, ['第 5 队: 有椰果轴, 先用它凹(最多 2 次), 没到轮椅轴的估分再用轮椅轴打一次保底'])
        self.assertIs(task.coco_job(job, '第 5 队'), job)  # 已经换过
        self.assertIs(task.coco_job(MatrixJob(MATRIX_SINGULARITY, 5, ICE), '').candidate, ICE)  # 这队没有椰果轴
        manual = MatrixJob(MATRIX_SINGULARITY, 5, FIRE, manual=True)
        self.assertIs(task.coco_job(manual, ''), manual)

    def test_coco_job_with_middle(self):
        task, logs = self.make_task()
        task.pools.middle = [FIRE_MIDDLE]
        job = task.coco_job(MatrixJob(MATRIX_SINGULARITY, 5, FIRE), '第 5 队')
        self.assertEqual([job.candidate, job.middle, job.floor], [FIRE_COCO, FIRE_MIDDLE, FIRE])
        task.pools.advanced = []  # 没有椰果轴: 从进阶轴开始
        job = task.coco_job(MatrixJob(MATRIX_SINGULARITY, 5, FIRE), '第 5 队')
        self.assertEqual([job.candidate, job.middle, job.floor], [FIRE_MIDDLE, None, FIRE])
        self.assertEqual(logs, ['第 5 队: 有椰果轴, 先用它凹(最多 2 次), 没到轮椅轴的估分换进阶轴打(最多 2 次), 还没到再用轮椅轴打一次保底',
                                '第 5 队: 有进阶轴, 先用它打(最多 2 次), 没到轮椅轴的估分再用轮椅轴打一次保底'])
        task.pools.advanced = [FIRE_COCO]  # 这队没有轮椅轴, 挑到的就是进阶轴: 椰果凹不出来用它保底
        job = task.coco_job(MatrixJob(MATRIX_SINGULARITY, 5, FIRE_MIDDLE), '')
        self.assertEqual([job.candidate, job.middle, job.floor], [FIRE_COCO, None, FIRE_MIDDLE])

    def test_coco_job_off(self):
        """不凹: 「到多少分停」、按配队表打。以前存着的次数(页面上去掉了)全自动不看。"""
        task, _logs = self.make_task(**{'椰果轴凹几次': 0, '打差了重打几次': 0})
        self.assertIs(task.coco_job(MatrixJob(MATRIX_SINGULARITY, 5, FIRE), '').candidate, FIRE_COCO)
        for config, auto in (({MatrixTask.CONFIG_TARGET: 58000}, True), ({}, False)):
            task, logs = self.make_task(**config)
            task.auto = auto
            job = MatrixJob(MATRIX_SINGULARITY, 5, FIRE)
            self.assertIs(task.coco_job(job, ''), job, config)
            self.assertEqual(logs, [])


class ExpectedPointsTest(unittest.TestCase):
    def test_point_floor(self):
        """手定的估分下限(matrix_model.POINT_FLOORS)也管重打、保底看的估分: 椰果轴、轮椅轴都是。"""
        season = Season(enemies=tuple(Enemy(name) for name in ('甲', '乙', '丙', '丁')) + (Enemy('矩阵奇藏', chest=True),))
        members = ('Suisui', 'Lucilla', 'Hiyuki')
        for chain, floored in ((6, True), (5, False)):
            roster = Roster(owned={'Suisui': {'chain': 0}, 'Lucilla': {'chain': 0}, 'Hiyuki': {'chain': chain}})
            record = FightRecord(season.key, members, Progress(2, 2, 0.75), 13713, chain=chain,
                                 chains={'Hiyuki': chain}, time=time.time())
            task = SimpleNamespace(store=MatrixStore([season], [record] * 8), season=season, roster=roster, config={},
                                   avoid_resisted=lambda: True, templates_for=lambda order: (), code_of=lambda entry: None)
            for candidate in (coco(*members), team(*members)):
                job = SimpleNamespace(entry=candidate.entry, order=members, card='')
                points, low = MatrixTask.points_range(task, job, Progress(2, 2, 0.75))
                self.assertEqual(round(points) == 25000, floored, (chain, candidate.entry.kind, points))
                self.assertEqual(low is None, floored)  # 单独定了下限的不看它自己最差的两成: 没打到就多凹


class ImproveSlotTest(unittest.TestCase):
    """一个位置打差了: 结算页「返回」回来重打, 之后从主页「重新挑战」进来, 每次覆盖框留分高的; 最后在下一队的编队页。"""

    def make(self, first, outcomes, expected=10000.0, limit=4, back=True, swap=None, fallen=False, restarts=0,
             ranking=(), card='', tried=(), luck=0, spread=0.2, coco=0, estimates=None, swap_coco=False, pages=None,
             low=None, middle=''):
        """middle: 'after' = 椰果轴后面还有进阶轴; 'first' = 没有椰果轴, 第一次用进阶轴打。ranking: 第一次选卡时按伤害构成排的 [(卡名, 倍数)]; card: 第一次带的; tried: 学习记录里这队这期带过的卡;
        luck: 打得不差再打一局至少要估多拿多少分(0 = 不这么打); spread: 学到的这队同一个位置重打的浮动;
        coco: 椰果轴凹几次(> 0 时第一次用 A 队的椰果轴打, 轮椅轴保底); estimates: 按轴的类型估分 {类型: 分}, 别的按 expected;
        swap_coco: 第一次用 A 队的轮椅轴打, 换上来的 B 队才有椰果轴; pages: 走真的 back_to_slot, 页面用这个 RetryPages。"""
        calls = []
        self.logs, self.axes, self.budgets = [], [], []
        outcomes = iter(outcomes)
        first_job = MatrixJob(MATRIX_SINGULARITY, 5, FIRE_COCO, floor=FIRE) if coco and not swap_coco \
            else MatrixJob(MATRIX_SINGULARITY, 5, FIRE)
        if middle:
            first_job = replace(first_job, middle=FIRE_MIDDLE) if middle == 'after' \
                else replace(first_job, candidate=FIRE_MIDDLE)
        jobs = {'A': first_job, 'B': MatrixJob(MATRIX_SINGULARITY, 5, ICE)}

        def target(step, slot):
            if step == RETRY_SAME:
                return slot.jobs[-1], slot.attempts[-1].expected
            return (jobs[swap], expected * 1.2) if swap else (None, None)

        def back_to_slot(slot, from_result):
            calls.append(('回', '返回' if from_result else '重新挑战'))
            return back

        def fight_team(job):
            calls.append(('打', job.team_label))
            self.axes.append(job.entry.kind)
            self.budgets.append(task.coco_restarts)
            score = next(outcomes)
            if pages is not None:
                pages.at = 'result'
            return None if score is None else MatrixResult(score, 50000 + score, 1, 2, 5)

        def setup(job, slot):  # 编队、选卡: 指定了卡就带它(MatrixTask.set_buff 记进 buff_title)
            calls.append(('编', job.team_label) + ((job.card,) if job.card else ()))
            task.buff_title = job.card or task.buff_title
            return job

        def settle(job, result, slot):
            keep = result.team_score > slot.best_score
            calls.append(('留', result.team_score if keep else slot.best_score))
            if keep:
                slot.best_job, slot.best_result = job, result
            if pages is not None:  # 覆盖框点完在下一队的编队页
                pages.at, pages.score = 'next', round(slot.best_score)
            return keep

        task = SimpleNamespace(
            start_progress=Progress(1, 0, 1.0),
            slot_info=None, total_before=50000, results=[('奇点扩张 第 5 队', '', '打完', '')], restarts=restarts,
            fallen={1} if fallen else set(), retrying=False, result_skipped=None, log_info=self.logs.append,
            retry_limit=lambda: limit, retry_target=target, coco_limit=lambda: coco,
            pools=Pools(ranked=[FIRE, ICE], natives=[], manual={}, advanced=[ICE_COCO] if swap_coco else []),
            expected_points=lambda job, start, card=None: (estimates or {}).get(job.entry.kind, expected),
            points_range=lambda job, start, card=None: ((estimates or {}).get(job.entry.kind, expected), low),
            luck_threshold=lambda: luck, code_of=lambda entry: '',
            back_to_slot=back_to_slot, read_page=lambda: Page(PAGE_RESULT),
            setup_retry=setup,
            fight_team=fight_team, card_ranking=list(ranking), buff_title=card, templates_for=lambda order: (),
            season=SimpleNamespace(full_points=lambda round_, chest=False: 4680.0, key='这期'),
            store=SimpleNamespace(records=[FightRecord('这期', FIRE.members, Progress(1, 0, 1.0), 5000, buff=title)
                                           for title in tried], replay_spread=lambda key=None: spread),
            fallen_names=lambda: [], settle_retry=settle, capture=lambda tag: None,
            note_slot=lambda slot: calls.append(('定', slot.best_score, len(slot.attempts))),
            leave_slot=lambda slot: calls.append('去下一队') or True)
        bind(task, 'retry_reason', 'fight_notes', 'card_retry', 'luck_retry', 'coco_retry', 'coco_target',
             'coco_job', 'swap_coco', 'floor_points', 'hard_tries', 'slot_retries')
        if pages is not None:
            pages.at, pages.score = 'result', first
            pages.attach(task)
        ok = MatrixTask.improve_slot(task, jobs['A'], MatrixResult(first, 50000 + first, 1, 2, 5), 5)
        return ok, calls, task

    def test_good_first_try(self):
        ok, calls, task = self.make(9000, [])
        self.assertEqual((ok, calls, task.result_skipped), (True, [], None))  # 还在结算页, 照常点下一队伍
        ok, calls, _ = self.make(3000, [], limit=0)
        self.assertEqual((ok, calls), (True, []))

    def test_same_team_again(self):
        ok, calls, task = self.make(3000, [9000])
        A = FIRE_LABEL
        self.assertEqual(calls, [('回', '返回'), ('编', A), ('打', A), ('留', 9000), ('定', 9000, 2), '去下一队'])
        self.assertEqual((ok, task.result_skipped, task.retrying), (True, SKIPPED_NEXT, False))

    def test_own_low_line(self):
        """打到估分的六成, 这队自己平时最差的两成比这还低: 不重打; 比那还低才重打, 日志写明。"""
        ok, calls, _ = self.make(6000, [], low=5500.0)
        self.assertEqual((ok, calls), (True, []))
        ok, calls, _ = self.make(5000, [9000], low=5500.0)
        self.assertIn(('留', 9000), calls)
        self.assertTrue(any('平时最差两成也有 5500' in line for line in self.logs), self.logs)

    def test_swap_after_two_bad(self):
        ok, calls, _ = self.make(3000, [3500, 11000], swap='B')
        A, B = FIRE_LABEL, ICE_LABEL
        self.assertEqual(calls, [('回', '返回'), ('编', A), ('打', A), ('留', 3500),
                                 ('回', '重新挑战'), ('编', B), ('打', B), ('留', 11000), ('定', 11000, 3), '去下一队'])
        ok, calls, _ = self.make(3000, [3500], swap=None)  # 没有别的队能换: 留 3500
        self.assertEqual(calls[-2:], [('定', 3500, 2), '去下一队'])

    def test_restarted_team_is_swapped(self):
        """第一次那局里倒人重开过还打差了: 直接换队(不再原队重打)。"""
        ok, calls, _ = self.make(3000, [11000], swap='B', restarts=1)
        B = ICE_LABEL
        self.assertEqual(calls, [('回', '返回'), ('编', B), ('打', B), ('留', 11000), ('定', 11000, 2), '去下一队'])

    CLOSE = [('通用强化', 1.25), ('异常效应强化', 1.23), ('基础伤害强化', 1.05)]

    def test_compare_close_cards(self):
        """打得还行, 但挑卡时最好的两张估得差不多: 同一队换第二张再打一次, 留分高的; 比过一次不再打。"""
        A = FIRE_LABEL
        ok, calls, task = self.make(9000, [9800], ranking=self.CLOSE, card='通用强化')
        self.assertEqual(calls, [('回', '返回'), ('编', A, '异常效应强化'), ('打', A), ('留', 9800), ('定', 9800, 2),
                                 '去下一队'])
        self.assertEqual((ok, task.result_skipped), (True, SKIPPED_NEXT))
        ok, calls, _ = self.make(9000, [3000], ranking=self.CLOSE, card='通用强化')  # 第二张打差了也不再打
        self.assertEqual(calls[-3:], [('留', 9000), ('定', 9000, 2), '去下一队'])

    def test_compare_after_mode_card(self):
        """先带的是模态对应的那张、别的估得还高一点: 打得还行就换那张再打一次, 留分高的。"""
        ok, calls, _ = self.make(9000, [9800], ranking=[('异常效应强化', 1.23), ('通用强化', 1.33)], card='异常效应强化')
        self.assertEqual(calls[1], ('编', FIRE_LABEL, '通用强化'))
        self.assertEqual(calls[-2:], [('定', 9800, 2), '去下一队'])

    def test_no_card_compare(self):
        far = [('通用强化', 1.25), ('异常效应强化', 1.10)]
        for first, kwargs in ((9000, dict(ranking=far, card='通用强化')),  # 差得多: 不比
                              (9000, dict(ranking=self.CLOSE, card='通用强化', tried=['异常效应强化'])),  # 这期带它打过了
                              (9000, dict(ranking=self.CLOSE, card='异常效应强化')),  # 带的不是排第一的(点不上顺延了)
                              (9000, dict(ranking=(), card='通用强化')),  # 卡是配队表里选的
                              (9000, dict(ranking=self.CLOSE, card='通用强化', limit=0)),
                              (9500, dict(ranking=self.CLOSE, card='通用强化', fallen=True))):  # 有人倒了(分够不重打)
            ok, calls, _ = self.make(first, [], **kwargs)
            self.assertEqual((ok, calls), (True, []), kwargs)

    def test_luck_retry(self):
        """打得不差的强队: 估同一队带同一张卡再打一局能多拿的分够门槛就再打, 留分高的; 打满上限不再打。"""
        A = FIRE_LABEL
        ok, calls, task = self.make(30000, [33000], expected=30000.0, limit=1, luck=1000, card='通用强化')
        self.assertEqual(calls, [('回', '返回'), ('编', A, '通用强化'), ('打', A), ('留', 33000), ('定', 33000, 2),
                                 '去下一队'])
        self.assertEqual((ok, task.result_skipped), (True, SKIPPED_NEXT))
        self.assertTrue(any('估同一队再打一局能多拿' in line for line in self.logs))
        ok, calls, _ = self.make(30000, [26000, 31000], expected=30000.0, limit=2, luck=1000)  # 打低了不亏, 接着打
        self.assertEqual(calls[-3:], [('留', 31000), ('定', 31000, 3), '去下一队'])

    def test_no_luck_retry(self):
        for first, kwargs in ((30000, dict(expected=30000.0, luck=5000)),  # 估多拿的不够门槛
                              (3000, dict(expected=3000.0, luck=1000)),  # 弱队: 再打也多拿不了多少
                              (30000, dict(expected=30000.0, luck=1000, spread=0.05)),  # 这队每局都差不多
                              (30000, dict(expected=30000.0, luck=0))):  # 不这么打
            ok, calls, _ = self.make(first, [], **kwargs)
            self.assertEqual((ok, calls), (True, []), kwargs)
        self.make(30000, [], expected=30000.0, luck=5000)
        self.assertTrue(any('不到 5000' in line for line in self.logs))

    def test_luck_skips_broken(self):
        """打得不差再打的那局打崩了(不到最好那局的 85%): 不拿它估这队平常打多少, 照样估、够门槛接着打。"""
        A = FIRE_LABEL
        ok, calls, _ = self.make(30000, [20000, 30500], expected=30000.0, limit=3, luck=800, spread=0.05,
                                 card='通用强化')
        self.assertEqual(calls, [('回', '返回'), ('编', A, '通用强化'), ('打', A), ('留', 30000),
                                 ('回', '重新挑战'), ('编', A, '通用强化'), ('打', A), ('留', 30500),
                                 ('定', 30500, 3), '去下一队'])

    def test_luck_after_swap(self):
        """换上的队打得不差: 再打的是分最高的那队(不是第一个); 比过卡、打得不差再打过的位置不再比卡。"""
        B = ICE_LABEL
        ok, calls, _ = self.make(3000, [3500, 11000, 12500], swap='B', limit=3, luck=1000)
        self.assertEqual(calls[-7:], [('留', 11000), ('回', '重新挑战'), ('编', B), ('打', B), ('留', 12500),
                                      ('定', 12500, 4), '去下一队'])
        ok, calls, _ = self.make(9000, [9800, 9900], ranking=self.CLOSE, card='通用强化', limit=2, luck=500)
        self.assertEqual([call for call in calls if call[0] == '编'],
                         [('编', FIRE_LABEL, '异常效应强化'), ('编', FIRE_LABEL, '异常效应强化')])

    WHEEL = {KIND_WHEELCHAIR: 10000.0}  # 轮椅轴从这开打估 10000

    def test_coco_hit_first_time(self):
        """椰果轴第一次就打到了轮椅轴的估分: 凹出来了, 不用保底。"""
        ok, calls, task = self.make(12000, [], coco=2, estimates=self.WHEEL)
        self.assertEqual((ok, calls, task.result_skipped), (True, [], None))
        self.assertTrue(any('凹出来了' in line for line in self.logs))

    def test_coco_then_floor(self):
        """凹满 2 次还没到: 换轮椅轴打一次保底(带凹的时候那张卡), 覆盖框留高的; 凹过的位置不比卡。"""
        A = FIRE_LABEL
        ok, calls, task = self.make(7000, [8000, 9500], coco=2, estimates=self.WHEEL, card='通用强化',
                                    ranking=ImproveSlotTest.CLOSE)
        self.assertEqual(calls, [('回', '返回'), ('编', A), ('打', A), ('留', 8000),
                                 ('回', '重新挑战'), ('编', A, '通用强化'), ('打', A), ('留', 9500),
                                 ('定', 9500, 3), '去下一队'])
        self.assertEqual(self.axes, [KIND_ADVANCED, KIND_WHEELCHAIR])
        self.assertEqual(self.budgets, [0, None])  # 第二次凹是最后一次: 局里倒人不再重开; 保底那局照常
        self.assertEqual((ok, task.result_skipped), (True, SKIPPED_NEXT))
        self.assertTrue(any('椰果轴再凹一次' in line for line in self.logs))
        self.assertTrue(any('椰果轴凹了 2 次(7000、8000), 没到轮椅轴估的 10000 → 换轮椅轴打一次保底' in line
                            for line in self.logs))

    def replay_slot_14(self, lost):
        """12-30 实机第 14 队 绯洛穗: 椰果轴 3645、13713, 轮椅轴估 17624; lost: 回主页的路上哪一步游戏没收到。"""
        pages = RetryPages(number=5, lost=lost)
        ok, calls, _ = self.make(3645, [13713, 17000], coco=2, expected=17240.0, estimates={KIND_WHEELCHAIR: 17624.0},
                                 limit=2, pages=pages)
        return ok, calls, pages

    def test_floor_is_fought_after_a_lost_click(self):
        """点叉那一下没收到: 再点一次, 轮椅轴保底照打(12-30 就是这里放弃的, 只留了 13713)。"""
        for lost in ({}, {'叉': 1}, {'重新挑战': 1}, {'叉': 2, '确认': 1}):
            ok, calls, pages = self.replay_slot_14(lost)
            self.assertEqual(self.axes, [KIND_ADVANCED, KIND_WHEELCHAIR], lost)
            self.assertEqual((ok, calls[-3:]), (True, [('留', 17000), ('定', 17000, 3), '去下一队']))
            self.assertTrue(any('没到轮椅轴估的 17624 → 换轮椅轴打一次保底' in line for line in self.logs))

    def test_missed_floor_is_logged(self):
        """实在回不去: 日志写明卡在哪一步、保底没打成、留多少分, 接着打下一队。"""
        ok, calls, pages = self.replay_slot_14({'叉': 99})
        self.assertEqual(self.axes, [KIND_ADVANCED])
        self.assertEqual((ok, calls[-2:]), (True, [('定', 13713, 2), '去下一队']))
        self.assertIn(f'编队页右上角的叉点了 {BACK_TRIES} 次都没反应', self.logs[-2])
        self.assertIn('轮椅轴保底没打成, 留 13713 分', self.logs[-1])

    def test_coco_hit_on_second_try(self):
        ok, calls, _ = self.make(7000, [11000], coco=3, estimates=self.WHEEL)
        self.assertEqual(self.axes, [KIND_ADVANCED])
        self.assertEqual(self.budgets, [1])  # 凹 3 次用了 1 次: 这一局倒人还能重开 1 次
        self.assertEqual(calls[-2:], [('定', 11000, 2), '去下一队'])

    def test_coco_restart_counts(self):
        """第一次那局里倒人重开过: 已经算凹了两次, 直接换轮椅轴保底。"""
        ok, calls, _ = self.make(7000, [9000], coco=2, estimates=self.WHEEL, fallen=True, restarts=1)
        self.assertEqual(self.axes, [KIND_WHEELCHAIR])
        self.assertTrue(any('椰果轴凹了 2 次(7000; 局里重开 1 次)' in line for line in self.logs))

    def test_coco_middle_floor(self):
        """椰果凹满 2 次 → 进阶轴 2 次 → 轮椅轴保底; 换的几局都带凹的时候那张卡。"""
        ok, calls, _ = self.make(7000, [8000, 9000, 9100, 9500], coco=2, estimates=self.WHEEL, card='通用强化', middle='after')
        self.assertEqual(self.axes, [KIND_ADVANCED, KIND_NORMAL, KIND_NORMAL, KIND_WHEELCHAIR])
        self.assertEqual(self.budgets, [0, 1, 0, None])  # 进阶轴局里倒人重开也算一次; 轮椅轴那局照常重开
        self.assertEqual([call for call in calls if call[0] == '编'][1:], [('编', FIRE_LABEL, '通用强化')] * 3)
        self.assertEqual(calls[-2:], [('定', 9500, 5), '去下一队'])
        self.assertTrue(any('进阶轴再打一次' in line for line in self.logs), self.logs)
        self.assertTrue(any('椰果轴凹了 2 次(7000、8000), 没到轮椅轴估的 10000 → 换进阶轴打' in line
                            and '保底' not in line for line in self.logs), self.logs)
        self.assertTrue(any('椰果轴凹了 2 次(7000、8000), 进阶轴打了 2 次(9000、9100), 没到轮椅轴估的 10000 → 换轮椅轴打一次保底' in line
                            for line in self.logs), self.logs)

    def test_middle_hits(self):
        """进阶轴打到了轮椅轴的估分: 不用保底。"""
        ok, calls, _ = self.make(7000, [8000, 10500], coco=2, estimates=self.WHEEL, middle='after')
        self.assertEqual(self.axes, [KIND_ADVANCED, KIND_NORMAL])
        self.assertTrue(any('进阶轴打出 10500' in line and '不用保底' in line for line in self.logs), self.logs)

    def test_middle_first(self):
        """没有椰果轴: 进阶轴打两次(次数不跟椰果轴的设置走), 没到就轮椅轴保底。"""
        ok, calls, _ = self.make(7000, [8000, 9500], coco=5, estimates=self.WHEEL, middle='first')
        self.assertEqual(self.axes, [KIND_NORMAL, KIND_WHEELCHAIR])
        self.assertTrue(any('进阶轴打了 2 次(7000、8000), 没到轮椅轴估的 10000 → 换轮椅轴打一次保底' in line for line in self.logs))
        ok, calls, _ = self.make(10500, [], coco=2, estimates=self.WHEEL, middle='first')
        self.assertEqual(self.axes, [])

    def test_middle_tries_count_apart(self):
        """三级都有的队进阶轴那几次另算: 椰果 2、进阶 2、轮椅 1 都打差了, 轮椅轴还能补一次, 再不行换队。"""
        ok, calls, _ = self.make(3000, [3100, 3200, 3300, 3400, 3500, 11000], coco=2, estimates=self.WHEEL, swap='B',
                                 middle='after')
        self.assertEqual(self.axes, [KIND_ADVANCED, KIND_NORMAL, KIND_NORMAL] + [KIND_WHEELCHAIR] * 3)  # B 队也是轮椅轴
        self.assertEqual(calls[-2:], [('定', 11000, 7), '去下一队'])

    def test_middle_not_played_not_counted(self):
        """椰果轴一次就凹出来了: 进阶轴没打, 再打一局(多拿分)还是最多 limit 次。"""
        ok, calls, _ = self.make(12000, [12100, 12200], coco=2, expected=12000.0, estimates=self.WHEEL, limit=2,
                                 luck=1, middle='after')
        self.assertEqual(self.axes, [KIND_ADVANCED] * 2)

    def test_coco_keeps_a_floor_try(self):
        """只能多打 1 次: 不再凹, 留给轮椅轴保底。"""
        ok, calls, _ = self.make(7000, [9000], coco=3, limit=1, estimates=self.WHEEL)
        self.assertEqual(self.axes, [KIND_WHEELCHAIR])
        self.assertEqual(calls[-2:], [('定', 9000, 2), '去下一队'])

    def test_coco_floor_bad_then_swap(self):
        """椰果、轮椅都打差了: 两种轴分开数, 轮椅轴也打满两次还不行才换一队。"""
        ok, calls, _ = self.make(3000, [3500, 3200, 3300, 11000], coco=2, estimates=self.WHEEL, swap='B')
        self.assertEqual(self.axes, [KIND_ADVANCED] + [KIND_WHEELCHAIR] * 3)  # B 队也是轮椅轴
        self.assertEqual(calls[-6:], [('回', '重新挑战'), ('编', ICE_LABEL), ('打', ICE_LABEL), ('留', 11000),
                                      ('定', 11000, 5), '去下一队'])

    def test_swapped_team_tries_coco_first(self):
        """12-30 第 15 队: 换上来的队有椰果轴也先凹, 凹满 2 次没到再用它的轮椅轴保底; 前面那队打的不算凹的次数。"""
        A, B = FIRE_LABEL, ICE_LABEL
        ok, calls, task = self.make(1500, [1600, 7000, 8000, 9500], coco=2, estimates=self.WHEEL, swap='B',
                                    swap_coco=True, card='通用强化')
        self.assertEqual([call[1] for call in calls if call[0] == '打'], [A, B, B, B])
        self.assertEqual(self.axes, [KIND_WHEELCHAIR, KIND_ADVANCED, KIND_ADVANCED, KIND_WHEELCHAIR])
        self.assertEqual(self.budgets, [None, 1, 0, None])  # 凹 2 次: 第一次局里倒人还能重开 1 次, 第二次不再重开
        self.assertEqual(calls[-3:], [('留', 9500), ('定', 9500, 5), '去下一队'])
        self.assertTrue(any('有椰果轴, 先用它凹(最多 2 次)' in line for line in self.logs))
        self.assertTrue(any('椰果轴凹了 2 次(7000、8000), 没到轮椅轴估的 10000' in line for line in self.logs))
        self.assertEqual((ok, task.result_skipped), (True, SKIPPED_NEXT))

    def test_swapped_team_coco_hits(self):
        """换上来的队椰果轴一次就打到轮椅轴的估分: 不用保底。"""
        ok, calls, _ = self.make(1500, [12000], coco=2, estimates=self.WHEEL, swap='B', swap_coco=True, restarts=1)
        self.assertEqual(self.axes, [KIND_ADVANCED])
        self.assertEqual(calls[-2:], [('定', 12000, 2), '去下一队'])
        self.assertTrue(any('椰果轴打出 12000' in line and '凹出来了' in line for line in self.logs))

    def test_swapped_team_without_room_for_coco(self):
        """这个位置只剩一局: 留不出保底, 换上来的队直接打轮椅轴。"""
        ok, calls, _ = self.make(1500, [9000], coco=2, limit=1, estimates=self.WHEEL, swap='B', swap_coco=True,
                                 restarts=1)
        self.assertEqual((self.axes, self.budgets), ([KIND_WHEELCHAIR], [None]))
        self.assertFalse(any('椰果轴' in line for line in self.logs))

    def test_luck_retry_keeps_the_axis(self):
        """凹出来以后打得不差再打: 用的还是打出最好那次的椰果轴。"""
        ok, calls, _ = self.make(12000, [12500], coco=2, expected=12000.0, estimates=self.WHEEL, limit=1, luck=1000)
        self.assertEqual(self.axes, [KIND_ADVANCED])
        self.assertEqual(calls[-2:], [('定', 12500, 2), '去下一队'])

    def test_problems(self):
        ok, calls, task = self.make(3000, [], back=False)  # 回不去、还在结算页: 照常点下一队伍
        self.assertEqual((ok, calls, task.result_skipped), (True, [('回', '返回')], None))
        ok, calls, _ = self.make(3000, [None])  # 重打没打成: 停下
        self.assertFalse(ok)
        self.assertNotIn('去下一队', calls)


FIRE_LABEL = MatrixJob(MATRIX_SINGULARITY, 5, FIRE).team_label
ICE_LABEL = MatrixJob(MATRIX_SINGULARITY, 5, ICE).team_label


class RetryStepsTest(unittest.TestCase):
    def test_back_to_slot_checks_the_page(self):
        """回到的编队页要是这个位置: 队号对上; 队号读不出来就要当前队伍得分正好是这个位置的记录。"""
        def run(number, current):
            task = SimpleNamespace(rechallenge=lambda slot: True, read_team_info=lambda: TeamInfo(number),
                                   read_left_panel=lambda: (60000, current), capture=lambda tag: None,
                                   log_info=lambda message: None)
            return MatrixTask.back_to_slot(task, self.slot(), from_result=False)

        self.assertTrue(run(5, 3000))
        self.assertTrue(run(5, 3001))
        self.assertTrue(run(5, 2400))  # 队号对上, 分读得不一样也行(只记一笔)
        self.assertTrue(run(None, 3000))
        self.assertFalse(run(None, 2400))  # 读不出队号, 分也对不上: 可能点进了别的队
        self.assertFalse(run(4, 3000))
        self.assertFalse(run(5, 0))  # 没有记录的位置
        self.assertFalse(run(5, None))

    def slot(self, score=3000):
        job = MatrixJob(MATRIX_SINGULARITY, 5, FIRE)
        slot = SlotRun(job, MatrixResult(score, 53000), Progress(1, 0, 1.0), 4680.0, TeamInfo(5, (Elements.WIND,)),
                       50000, 0, 5)
        slot.add(job, Attempt(frozenset(job.order), score, 10000.0))
        return slot

    def test_swap_target(self):
        """换队: 这个位置现在记录那队的疲劳先退回来, 试过的队的主C不选, 不管配队表手选的。"""
        seen = {}
        swap = MatrixJob(MATRIX_SINGULARITY, 5, ICE)

        def choose(sub, number, pools_, fatigue, resisted, banned, rover_form, preferred, **kwargs):
            seen.update(number=number, fatigue=dict(fatigue), resisted=resisted, banned=set(banned),
                        preferred=preferred, state=kwargs.get('state'))
            return swap, ()

        task = SimpleNamespace(fatigue={'Changli': 0, 'Mortefi': 0, 'Verina': 1, 'Carlotta': 1}, roster=None,
                               excluded=lambda: {'Lucy'}, season=object(), store=object(), config={}, fixed_lineups=[],
                               sub=MATRIX_SINGULARITY,
                               avoid_resisted=lambda: True, templates_for=lambda members: set(), pools=None,
                               rover_form=None, remaining_teams=lambda index: None, log_info=lambda message: None,
                               expected_points=lambda job, start: 12000.0, code_of=lambda entry: '')
        slot = self.slot()
        with mock.patch('src.task.MatrixTask.choose_team', choose), \
                mock.patch('src.task.MatrixTask.lead_of', lambda members, roster=None, rover_form=None: members[0]):
            job, expected = MatrixTask.retry_target(task, RETRY_SWAP, slot)
        self.assertEqual((job, expected), (swap, 12000.0))
        self.assertEqual(seen['fatigue'], {'Changli': 1, 'Mortefi': 1, 'Verina': 2, 'Carlotta': 1})
        self.assertEqual(seen['banned'], {'Lucy', 'Changli'})
        self.assertEqual((seen['number'], seen['resisted'], seen['preferred']), (5, (Elements.WIND,), ()))
        self.assertEqual(seen['state'].progress, Progress(1, 0, 1.0))
        task.expected_points = lambda job, start: 3500.0  # 估的比已有的 3000 高不了多少: 不换
        with mock.patch('src.task.MatrixTask.choose_team', choose), \
                mock.patch('src.task.MatrixTask.lead_of', lambda members, roster=None, rover_form=None: members[0]):
            self.assertEqual(MatrixTask.retry_target(task, RETRY_SWAP, slot), (None, None))
        self.assertEqual(MatrixTask.retry_target(task, RETRY_SAME, slot)[1], 10000.0)

    def settle(self, new_score, texts=None, skipped=None, next_button=True, read=True, lost=0):
        stored = []
        old = SimpleNamespace(name='第一次')
        if texts is None:
            texts = overwrite_texts('3000', f'{new_score}({new_score - 3000:+d})', team=5)
        self.box = OverwriteBox(texts, at='box' if skipped == SKIPPED_POPUP else 'result', lost=lost)
        clicks = self.box.clicks
        task = self.box.attach(SimpleNamespace(
            result_skipped=skipped, pending=old, next_index=None,
            fatigue={'Changli': 0, 'Mortefi': 0, 'Verina': 0, 'Carlotta': 1, 'Zhezhi': 1, 'ShoreKeeper': 1},
            log_info=lambda message: None,
            fight_record=lambda job, result, start: SimpleNamespace(name=f'这次 {result.team_score}'),
            store_record=lambda record: stored.append(record.name)))
        if not next_button:
            task.wait_ocr = lambda *args, **kwargs: []
        slot = self.slot()
        job = MatrixJob(MATRIX_SINGULARITY, 5, ICE)
        slot.add(job, Attempt(frozenset(job.order), new_score if read else 0.0, 12000.0))
        result = MatrixResult(new_score if read else None, 50000 + new_score, 1, 3, 5)
        keep = MatrixTask.settle_retry(task, job, result, slot)
        return keep, clicks, stored, task, slot

    def test_next_team_clicked_again(self):
        """12-30 实机: 点「下一队伍」游戏没收到, 页面没动, 当成打满了停掉。按钮还在就再点, 最多 NEXT_TRIES 次;
        按钮没了(正在换页)不点, 编队页同一个位置是「前往」。"""
        def run(buttons, pages):
            clicks, logs = [], []
            buttons, pages = iter(buttons), iter(pages)
            task = bind(SimpleNamespace(
                wait_ocr=lambda *args, **kwargs: [text('下一队伍', 0.886, 0.909)] if next(buttons) else [],
                wait_page=lambda predicate, time_out=0: next(
                    (page for page in [next(pages)] if page is not None and predicate(page)), None),
                click_box=lambda box, after_sleep=0: clicks.append(box.name), log_info=logs.append), 'press_next_team')
            return MatrixTask.click_next_team(task), len(clicks), logs

        team_page, result_page = Page(PAGE_TEAM), Page(PAGE_RESULT)
        self.assertEqual(run([True], [team_page]), (True, 1, []))
        done, clicks, logs = run([True, True], [result_page, team_page])  # 第一下没点上
        self.assertEqual((done, clicks), (True, 2))
        self.assertIn('再点一次', logs[0])
        self.assertEqual(run([True, False], [None, team_page])[:2], (True, 1))  # 换页慢: 只等, 不再点
        done, clicks, logs = run([True] * 3, [result_page] * 3)
        self.assertEqual((done, clicks), (False, 3))
        self.assertIn('都没换页', logs[-1])
        self.assertEqual(run([False], []), (False, 0, []))  # 打满了: 没有这个按钮

    def test_settle_keeps_the_higher(self):
        keep, clicks, stored, task, slot = self.settle(11000)
        self.assertEqual((keep, clicks, stored), (True, ['下一队伍', '确认'], ['第一次']))
        self.assertEqual(task.pending.name, '这次 11000')
        self.assertEqual(task.next_index, 2)
        self.assertEqual(task.fatigue, {'Changli': 1, 'Mortefi': 1, 'Verina': 1, 'Carlotta': 0, 'Zhezhi': 0,
                                        'ShoreKeeper': 0})  # 原来那队退回, 新的这队扣
        self.assertEqual(slot.best_score, 11000)
        keep, clicks, stored, task, slot = self.settle(2500)
        self.assertEqual((keep, clicks, stored, task.pending.name), (False, ['下一队伍', '取消'], ['这次 2500'], '第一次'))
        self.assertEqual(task.fatigue['Changli'], 0)
        self.assertEqual(slot.best_score, 3000)

    def test_settle_problems(self):
        # 覆盖框问的是别的队(点错行进了别的位置): 分再高也不覆盖
        keep, clicks, stored, task, _slot = self.settle(11000, texts=overwrite_texts('3000', '11000(+8000)', team=4))
        self.assertEqual((keep, clicks, task.pending.name), (False, ['下一队伍', '取消'], '第一次'))
        self.assertIsNone(self.settle(11000, next_button=False)[0])  # 没有下一队伍
        self.assertIsNone(self.settle(11000, texts=[text('下一队伍', 0.86, 0.9)])[0])  # 没弹覆盖框
        keep, clicks, *_ = self.settle(11000, skipped=SKIPPED_POPUP)  # 覆盖框已经弹出来了: 直接答
        self.assertEqual((keep, clicks), (True, ['确认']))
        # 框里新记录没读到: 按自己记的分比
        keep, clicks, *_ = self.settle(11000, texts=overwrite_texts(team=5)[:12] + OVERWRITE_TEXTS[-2:])
        self.assertEqual((keep, clicks), (True, ['下一队伍', '确认']))
        # 结算页没读到这局的分: 用框里新记录的
        keep, clicks, _stored, task, slot = self.settle(11000, read=False)
        self.assertEqual((keep, slot.best_score, slot.attempts[-1].score, task.pending.name),
                         (True, 11000, 11000, '这次 11000'))

    def test_settle_after_lost_clicks(self):
        """点「确认」游戏没收到: 点到框关了才算留了新的。"""
        for lost in (1, 2):
            keep, clicks, stored, task, slot = self.settle(11000, lost=lost)
            self.assertEqual((keep, clicks, self.box.kept), (True, ['下一队伍'] + ['确认'] * (lost + 1), 'new'))
            self.assertEqual((slot.best_score, task.pending.name, stored), (11000, '这次 11000', ['第一次']))
        keep, clicks, stored, task, slot = self.settle(2500, lost=1)
        self.assertEqual((keep, clicks, self.box.kept), (False, ['下一队伍', '取消', '取消'], 'old'))
        self.assertEqual((slot.best_score, task.pending.name), (3000, '第一次'))

    def leave(self, task, slot):
        """接着走真的 leave_slot(到下一队的编队页) -> (走到了没有, 结果表改成了多少分)。"""
        noted = []
        task.note_slot = lambda slot: noted.append(slot.best_score)
        task.read_team_info = lambda: TeamInfo(6)
        task.read_left_panel = lambda: (64000, 0)
        bind(task, 'click_next_team')
        return MatrixTask.leave_slot(task, slot), noted

    def test_stuck_box_is_settled_when_leaving(self):
        """点了几次都没反应: 哪边都不算, 疲劳、学习先不记; 离开这个位置时框还开着, 照样留分高的, 不是一律取消。"""
        keep, clicks, stored, task, slot = self.settle(11000, lost=BACK_TRIES)
        self.assertEqual((keep, clicks, stored), (None, ['下一队伍'] + ['确认'] * BACK_TRIES, []))
        self.assertEqual((slot.best_score, task.pending.name, task.fatigue['Changli']), (3000, '第一次', 0))
        self.assertEqual(self.leave(task, slot), (True, [11000]))
        self.assertEqual((self.box.kept, slot.best_score, task.pending.name), ('new', 11000, '这次 11000'))
        self.assertEqual((stored, task.fatigue['Changli']), (['第一次'], 1))
        # 新的分低: 离开时点取消, 结果表不用改
        keep, clicks, stored, task, slot = self.settle(2500, lost=BACK_TRIES)
        self.assertEqual((self.leave(task, slot), self.box.kept, stored), ((True, []), 'old', ['这次 2500']))

    def test_box_shows_up_late(self):
        """点「下一队伍」一直没弹出覆盖框, 离开时才弹: 照样留分高的。"""
        keep, clicks, stored, task, slot = self.settle(11000, next_button=False)
        self.assertEqual((keep, clicks), (None, []))
        self.box.at = 'box'
        self.assertEqual(self.leave(task, slot), (True, [11000]))
        self.assertEqual((clicks, self.box.kept, slot.best_score), (['确认'], 'new', 11000))

    def test_unknown_box_is_cancelled(self):
        """没有刚重打完等着定的那次, 却弹了覆盖框: 不知道是哪次的, 取消。"""
        box = OverwriteBox(overwrite_texts('3000', '11000(+8000)', team=5))
        task = box.attach(SimpleNamespace(log_info=lambda message: None))
        self.assertIsNone(task.settle_overwrite(self.slot()))
        self.assertEqual((box.clicks, box.kept), (['取消'], 'old'))

    def test_leave_slot(self):
        def run(pages, panels):
            clicks = []
            pages, panels = iter(pages), iter(panels)
            task = SimpleNamespace(
                read_page=lambda: next(pages), read_team_info=lambda: TeamInfo(6),
                read_left_panel=lambda: next(panels), settle_overwrite=lambda slot: clicks.append('取消'),
                click_next_team=lambda: clicks.append('下一队伍') or True,
                click_ref=lambda x, y, after_sleep=0: clicks.append('关'),
                ocr=lambda *args, **kwargs: [text('开始挑战', 0.8, 0.89)], click_box=lambda box, after_sleep=0:
                clicks.append(box.name), go_to_team_page=lambda: clicks.append('走'))
            return MatrixTask.leave_slot(task, SimpleNamespace(number=5)), clicks

        self.assertEqual(run([Page(PAGE_TEAM)], [(53000, 0)]), (True, []))
        self.assertEqual(run([Page(PAGE_OVERWRITE), Page(PAGE_TEAM)], [(53000, 0)]), (True, ['取消']))
        # 还在打过的位置(当前队伍得分 3000): 回主页点开始挑战
        self.assertEqual(run([Page(PAGE_TEAM), Page(PAGE_MAIN), Page(PAGE_TEAM)], [(53000, 3000), (53000, 0)]),
                         (True, ['关', '开始挑战']))
        self.assertEqual(run([Page(PAGE_TEAM)], [(None, None)]), (True, []))  # 读不出分: 队号是下一队就行

    def test_setup_retry_remembers_the_slot_record(self):
        """重打前记下这个位置原来的记录(编队页的当前队伍得分), 结算页拿来核对: 总积分 = 开打前 − 原记录 + 这一局。"""
        def run(panel):
            steps = []
            task = bind(SimpleNamespace(name='自动矩阵', info_set=lambda *args: None, read_left_panel=lambda: panel,
                                        check_circles=lambda job: (True, ''),
                                        set_modes=lambda job: steps.append('模态') or (True, ''),
                                        set_buff=lambda job, retry=False: steps.append(('增幅', retry)) or (True, '')),
                        'setup_retry')
            slot = self.slot(score=2787)
            self.assertIs(task.setup_retry(slot.best_job, slot), slot.best_job)
            self.assertEqual(steps, ['模态', ('增幅', True)])  # 原队重打也再核对一遍模态
            return task.total_before, task.slot_record

        self.assertEqual(run((16662, 2787)), (16662, 2787))
        self.assertEqual(run((16662, None)), (16662, 2787))  # 读不出用记着的
        self.assertEqual(run((None, 0)), (None, 2787))

    def test_setup_retry_forms_again(self):
        """重打的位置上没点上也重新编一次; 人用不了(疲劳用光、找不到)不重编。"""
        def run(outcomes):
            outcomes, steps = iter(outcomes), []
            task = bind(SimpleNamespace(
                name='自动矩阵', info_set=lambda *args: None, read_left_panel=lambda: (16662, 2787),
                check_circles=lambda job: ('确定' in steps, '圆圈对不上'), read_circles=lambda: (None, None, None),
                open_list=lambda: steps.append('打开') or True, close_list=lambda: steps.append('esc'),
                confirm_list=lambda: steps.append('确定') or True, read_page=lambda: Page(PAGE_TEAM),
                select_members=lambda order, filled: next(outcomes), set_modes=lambda job: (True, ''),
                set_buff=lambda job, retry=False: (True, ''), capture=lambda tag: None,
                log_info=lambda message: None), 'setup_retry', 'change_members')
            slot = self.slot(score=2787)
            return task.setup_retry(slot.best_job, slot) is not None, steps

        missed = (False, '点卜灵的卡没进队', SAME_TEAM)
        self.assertEqual(run([missed, (True, '', False)]), (True, ['打开', 'esc', '打开', '确定']))
        self.assertEqual(run([missed, missed]), (False, ['打开', 'esc'] * 2))
        self.assertEqual(run([(False, '卜灵疲劳用光了', True)]), (False, ['打开', 'esc']))


class MatrixModesTest(unittest.TestCase):
    """编队页点「前往」左边的 ✦ 切模态: 看到那个白圈才点; 切完记下面板上是哪个, esc 回编队页。"""

    def run_modes(self, order=('Lily', 'Suoming', 'Hsin'), char_modes=None, shown=True, opens=(True,), closes=(True,),
                  switched=(True, ''), panel=None):
        calls, opens, closes, now = [], iter(opens), iter(closes), [0.0]

        def sleep(seconds):
            now[0] += seconds

        task = bind(SimpleNamespace(
            next_frame=lambda: None, sleep=sleep, capture=lambda tag: calls.append(tag),
            log_info=lambda message: calls.append(message), ref_box=lambda box: box,
            click_ref=lambda x, y, after_sleep=0: calls.append((x, y)),
            wait_ocr=lambda *box, **kwargs: ['标题'] if next(opens) else None,
            switch_modes=lambda entry, team: calls.append(('切', team)) or switched,
            read_mode=lambda slot, name: (panel or {}).get((slot, name)), modes_now={'Hsin': '上一队的'},
            send_key=lambda key, after_sleep=0: calls.append(key),
            wait_page=lambda check, time_out=0: Page(PAGE_TEAM) if next(closes) else None),
            'set_modes', 'open_mode_panel', 'modes_not_set', 'modes_in_use')
        entry = AxisEntry(members=tuple(sorted(order)), source=SOURCE_WORKSHOP, kind=KIND_WHEELCHAIR,
                          char_modes=dict(char_modes or {}))
        job = MatrixJob(MATRIX_SINGULARITY, 1, Candidate(entry=entry, order=order))
        shown = iter(shown) if isinstance(shown, tuple) else itertools.repeat(shown)
        with mock.patch('src.task.MatrixTask.matrix_mode_button_shown', side_effect=lambda frame: next(shown, False)), \
                mock.patch('src.task.MatrixTask.time.time', side_effect=lambda: now[0]):
            result = task.set_modes(job)
        self.in_use = task.modes_in_use(job)
        return result, calls

    def test_opens_switches_and_closes(self):
        order = ('Lily', 'Suoming', 'Hsin')
        self.assertEqual(self.run_modes(), ((True, ''), [MATRIX_MODE_BUTTON, ('切', order), 'esc']))
        # 第一下没点开再点一次; esc 没关掉再按一次
        self.assertEqual(self.run_modes(opens=(False, True), closes=(False, True)),
                         ((True, ''), [MATRIX_MODE_BUTTON, MATRIX_MODE_BUTTON, ('切', order), 'esc', 'esc']))
        self.assertEqual(self.run_modes(closes=(False, False))[0], (False, '关不掉共鸣模态切换面板'))
        self.assertEqual(self.run_modes(switched=(False, '心没切到电磁模态'))[0], (False, '心没切到电磁模态'))

    def test_no_button_no_click(self):
        """没看到 ✦ 一下都不点(旁边就是「前往」): 按队友定的照现在的打, 轴写明的不打。"""
        (ok, _reason), calls = self.run_modes(shown=False)
        self.assertTrue(ok)
        self.assertEqual(calls, ['unknown_mode_button', '没打开共鸣模态切换面板, 照游戏里现在的模态打'])
        self.assertEqual(self.run_modes(shown=False, char_modes={'Hsin': '电磁'}),
                         ((False, '没打开共鸣模态切换面板'), ['unknown_mode_button']))

    def test_panel_open_but_title_unread(self):
        """其实点开了、标题没认出来: 关掉再往下走, 别带着面板去选增幅。"""
        result, calls = self.run_modes(shown=(True,), opens=(False,), closes=(False, True))
        self.assertEqual(result, (True, ''))
        self.assertEqual(calls, [MATRIX_MODE_BUTTON, 'unknown_mode_button',
                                 '没打开共鸣模态切换面板, 照游戏里现在的模态打', 'esc'])

    def test_nothing_to_switch(self):
        self.assertEqual(self.run_modes(order=('Sanhua', 'Suoming', 'Verina')), ((True, ''), []))
        self.assertEqual(self.in_use, {})  # 上一队的不留着

    def test_keeps_what_the_panel_shows(self):
        """选增幅看面板上实际是哪个: 按队友该用震谐、没切成还是聚爆的按聚爆; 没读出来的按打算用的;
        队友定不下来的也打开看一眼(不切)。"""
        order = ('Aemeath', 'Linnai', 'Mornye')
        self.run_modes(order=order, panel={(0, 'Aemeath'): '聚爆', (1, 'Linnai'): '震谐'})
        self.assertEqual(self.in_use, {'Aemeath': '聚爆', 'Linnai': '震谐'})
        self.run_modes(order=order)
        self.assertEqual(self.in_use, {'Aemeath': '震谐', 'Linnai': '震谐'})
        order = ('Aemeath', 'Brant', 'Calcharo')
        self.assertEqual(self.run_modes(order=order, panel={(0, 'Aemeath'): '聚爆'}),
                         ((True, ''), [MATRIX_MODE_BUTTON, ('切', order), 'esc']))
        self.assertEqual(self.in_use, {'Aemeath': '聚爆'})


class ResultCheckTest(unittest.TestCase):
    """结算页读分(12-15 实机两种错): 总积分有往上滚的动画, 读到滚动中的数; 队伍得分左边的金色三角被认成「1」。"""

    def test_total_settled(self):
        self.assertFalse(total_settled(None, MatrixResult(2317, 2441)))
        self.assertFalse(total_settled(MatrixResult(2317, 2441), MatrixResult(2317, 13875)))  # 还在往上滚
        self.assertTrue(total_settled(MatrixResult(2317, 13875), MatrixResult(2317, 13875)))
        self.assertFalse(total_settled(MatrixResult(2317, 13875), MatrixResult(2317, None)))
        self.assertFalse(total_settled(MatrixResult(2317, None), MatrixResult(2317, None)))

    def test_fill_result(self):
        self.assertEqual(fill_result(MatrixResult(373), MatrixResult(1373, 5394, 1, 2, 5)),
                         MatrixResult(373, 5394, 1, 2, 5))
        self.assertEqual(fill_result(MatrixResult(373, 5394), None), MatrixResult(373, 5394))

    def test_leading_one_is_the_icon(self):
        """12-15 实机: 釉瑚队 373 读成 1373(开打前 5021), 赞菲维 3404 读成 13404(开打前 5394)。"""
        result, note = check_team_score(MatrixResult(1373, 5394, 1, 2, 5), 5021)
        self.assertEqual(result, MatrixResult(373, 5394, 1, 2, 5))
        self.assertIn('去掉开头的「1」是 373', note)
        result, note = check_team_score(MatrixResult(13404, 8798), 5394, 0)
        self.assertEqual(result.team_score, 3404)
        # 重打: 结算页总积分 = 开打前 − 这个位置原来的记录 + 这一局(12-14 第 1 队 673 重打 768 读成 1768)
        result, note = check_team_score(MatrixResult(1768, 768), 673, 673)
        self.assertEqual(result.team_score, 768)
        self.assertIn('原记录 673', note)

    def test_matching_scores_unchanged(self):
        """对得上的不说话(12-15 两次重打: 16662 − 2787 + 3741 = 17616、102804 − 16579 + 30761 = 116986)。"""
        for args in ((MatrixResult(3741, 17616), 16662, 2787), (MatrixResult(30761, 116986), 102804, 16579),
                     (MatrixResult(1373, 6767), 5394, 0), (MatrixResult(762, 762), 0, 0)):
            self.assertEqual(check_team_score(*args), (args[0], ''))

    def test_other_mismatch_only_noted(self):
        # 12-15 第 8 队: 总积分滚动中读成 2441(开打前 11558 + 2317 = 13875), 分不改, 只记日志
        result, note = check_team_score(MatrixResult(2317, 2441), 11558)
        self.assertEqual(result.team_score, 2317)
        self.assertIn('对不上', note)
        self.assertIn('结算页是 2441', note)
        # 去掉 1 剩下的有前导 0(真分不会这么写)不去; 只有一位的「1」也不去
        self.assertEqual(check_team_score(MatrixResult(1050, 5050), 5000)[0].team_score, 1050)
        self.assertEqual(check_team_score(MatrixResult(1, 0), 0)[0].team_score, 1)
        # 缺数核对不了: 不说话
        self.assertEqual(check_team_score(MatrixResult(1373, None), 5021), (MatrixResult(1373, None), ''))
        self.assertEqual(check_team_score(MatrixResult(1373, 5394), None), (MatrixResult(1373, 5394), ''))
        self.assertEqual(check_team_score(MatrixResult(None, 5394), 5021), (MatrixResult(None, 5394), ''))

    def read(self, totals, score='373'):
        """结算页连读: totals 是每次读到的当前总积分(None = 没读到); 每次 sleep 把假时钟往后拨。"""
        totals = iter(totals)
        sleeps, logs, now = [], [], [1000.0]

        def ocr(*args, **kwargs):
            total = next(totals)
            items = [text('队伍得分', y=0.2), text(score, y=0.25), text('挑战进度第1轮（2/5）', y=0.4)]
            if total is not None:
                items += [text('当前总积分', y=0.3), text(str(total), y=0.35)]
            return items

        def sleep(seconds):
            sleeps.append(seconds)
            now[0] += seconds

        task = SimpleNamespace(next_frame=lambda: None, ocr=ocr, sleep=sleep, log_info=logs.append)
        with mock.patch('src.task.MatrixTask.time.time', side_effect=lambda: now[0]):
            result = MatrixTask.read_result(task)
        return result, sleeps, logs

    def test_read_until_two_reads_agree(self):
        # 12-15 第 15 队: 一认出结算页读到 36052, 0.2 秒后才停在 62823
        result, sleeps, logs = self.read([36052, 52010, 62823, 62823])
        self.assertEqual((result.total, result.team_score, result.round, result.current), (62823, 373, 1, 2))
        self.assertEqual((sleeps, logs), ([RESULT_READ_INTERVAL] * 3, []))
        self.assertEqual((RESULT_READ_INTERVAL, RESULT_SETTLE_TIME), (0.3, 2.0))
        # 中间一次没读到总积分: 要前后两次连着一样才算
        result, sleeps, _logs = self.read([62823, None, 62823, 62823])
        self.assertEqual((result.total, len(sleeps)), (62823, 3))

    def test_gives_up_after_two_seconds(self):
        result, sleeps, logs = self.read(list(range(1, 20)))
        self.assertEqual(result.total, 7)  # 0 / 0.3 / … / 1.8 秒读了 7 次, 再等就过 2 秒了
        self.assertEqual(len(sleeps), 6)
        self.assertIn('没读到两次一样的(1、2、3、4、5、6、7), 用最后读到的', logs[0])
        result, _sleeps, logs = self.read([None] * 20)
        self.assertEqual((result.total, result.team_score), (None, 373))
        self.assertIn('?、?', logs[0])

    def test_check_score_logs(self):
        logs = []
        task = SimpleNamespace(total_before=5021, slot_record=0, log_info=logs.append)
        self.assertEqual(MatrixTask.check_score(task, MatrixResult(1373, 5394)).team_score, 373)
        self.assertEqual(len(logs), 1)
        task.total_before = None  # 开打前没读到: 核对不了, 照读到的
        self.assertEqual(MatrixTask.check_score(task, MatrixResult(1373, 5394)).team_score, 1373)
        self.assertEqual(len(logs), 1)


class RestartFightTest(unittest.TestCase):
    """有人倒了: 场内 esc 菜单点「重新挑战」, 确认框照字判断; 按 esc 以前先记成脱战(菜单挡住 HUD, 按键后的等待会当成脱战
    抛出来, 12-20 实机)。"""

    def restart(self, menus, dialog=(), hud=(), screen=None):
        """menus: 每按一次 esc 菜单里找到的「重新挑战」(空 = 没找到); hud: 没找到时队伍 HUD 在不在(在 = 还在场内);
        screen: 别处读到的字(默认就是 dialog: 确认框)。"""
        calls, logs, now = [], [], [1000.0]
        menus, hud = iter(menus), iter(hud)
        screen = dialog if screen is None else screen

        def sleep(seconds):
            now[0] += seconds

        task = SimpleNamespace(
            name='自动矩阵', info_set=lambda *args: None, send_key=lambda key, after_sleep=0: calls.append(key),
            wait_ocr=lambda *args, **kwargs: next(menus, []), in_team=lambda: (next(hud, False), 0, 3),
            capture=lambda tag: calls.append(tag), click_box=lambda box, after_sleep=0: calls.append(box.name),
            next_frame=lambda: None, ocr=lambda *args, **kwargs: list(screen), sleep=sleep, log_info=logs.append,
            reset_to_false=lambda reason='': calls.append('脱战'), height=1440)
        bind(task, 'confirm_restart', 'on_result_page', 'pause_combat_checks')
        with mock.patch('src.task.MatrixTask.time.time', side_effect=lambda: now[0]):
            done = MatrixTask.restart_fight(task, MatrixJob(MATRIX_SINGULARITY, 3, FIRE))
        return done, calls, logs

    MENU = [text('重新挑战', 0.5, 0.6)]
    ASK = [text('是否重新挑战？', 0.5, 0.45), text('取消', 0.35, 0.62), text('确认', 0.65, 0.62)]

    def test_menu_and_confirm(self):
        done, calls, logs = self.restart([self.MENU], self.ASK)
        self.assertEqual((done, calls), (True, ['脱战', 'esc', '3_pause_menu', '重新挑战', 'restart_dialog', '确认']))
        self.assertIn('确认', logs[-1])
        done, calls, _logs = self.restart([self.MENU])  # 没弹确认框: 当点上了(进场交给 wait_arena)
        self.assertEqual((done, calls), (True, ['脱战', 'esc', '3_pause_menu', '重新挑战']))

    def test_never_clears_other_records(self):
        ask = [text('重新挑战并保存挑战结果后将重置当前队伍和当前队伍之后的所有记录，是否继续', 0.5, 0.45),
               text('取消', 0.35, 0.62), text('确认', 0.65, 0.62)]
        done, calls, _logs = self.restart([self.MENU], ask)
        self.assertFalse(done)
        self.assertEqual(calls[-2:], ['取消', 'esc'])

    def test_no_restart_in_menu(self):
        # 菜单开着(HUD 不在)、里面没有重新挑战: 关掉菜单, 这一局接着打
        self.assertEqual(self.restart([[]], hud=(False,))[:2], (False, ['脱战', 'esc', 'unknown_pause_menu', 'esc']))
        # 第一下 esc 关掉的是复苏道具框(还在场内): 再按一次就出菜单
        done, calls, _logs = self.restart([[], self.MENU], self.ASK, hud=(True,))
        self.assertEqual((done, calls[:5]), (True, ['脱战', 'esc', 'esc', '3_pause_menu', '重新挑战']))
        # 按两次都还在场内: 不重开
        self.assertEqual(self.restart([[], []], hud=(True, True))[:2], (False, ['脱战', 'esc', 'esc', 'unknown_pause_menu']))

    def test_leave_arena_clears_combat_first(self):
        """没打成要离场: 也是先记成脱战再按 esc, 点「返回」。"""
        calls = []
        task = SimpleNamespace(send_key=lambda key, after_sleep=0: calls.append(key),
                               wait_ocr=lambda *args, **kwargs: [text('返回', 0.33, 0.63)], capture=calls.append,
                               click_box=lambda box, after_sleep=0: calls.append(box.name), log_info=lambda message: None,
                               read_page=lambda: Page(PAGE_WORLD), reset_to_false=lambda reason='': calls.append('脱战'))
        bind(task, 'pause_combat_checks')
        self.assertTrue(MatrixTask.leave_arena(task))
        self.assertEqual(calls, ['脱战', 'esc', '返回'])

    def test_result_page_restart_not_clicked(self):
        """按 esc 的时候正好打完了: 找到的是结算页左下的「重新挑战」(重打这一队), 不点。"""
        result_page = [text('队伍得分', y=0.2), text('6264', y=0.25), text('当前总积分', y=0.3),
                       text('182814', y=0.35)]
        done, calls, logs = self.restart([self.MENU], screen=result_page)
        self.assertEqual((done, calls), (False, ['脱战', 'esc']))
        self.assertIn('已经出结算页了', logs[-1])
        # 12-30 实机: 结算页刚出来, 分数还读不出, 看按钮在左下角也不点
        done, calls, logs = self.restart([[text('重新挑战', 0.09, 0.91)]])
        self.assertEqual((done, calls), (False, ['脱战', 'esc']))
        self.assertIn('已经出结算页了', logs[-1])


class DeathStopsTheFightTest(unittest.TestCase):
    """打的时候有人倒了(切人 10 秒切不上 / 框架看到复苏道具框): 还能重开就马上停下, 交给 fight_once 重开。"""

    def loop(self, error, restarts=0, restart_off=False, recent=True):
        task = object.__new__(MatrixTask)
        task.chars = [FakeChar(0, 'healer'), FakeChar(1, 'sub'), FakeChar(2, 'main')]
        task.fallen, task.died, task.restarts, task.restart_off = set(), None, restarts, restart_off
        task.switch_target = (task.chars[1], time.time() - (0 if recent else 60))
        task.logs, calls = [], []
        task.log_info = task.logs.append
        fighting = iter([True, False])
        hud = iter([True, False])

        def perform():
            raise error

        task.in_combat = lambda: next(fighting, False)
        task.get_current_char = lambda: SimpleNamespace(perform=perform)
        task.in_team = lambda: (next(hud, False), 0, 3)
        task.get_abyss_remaining_time = lambda force=False: 100.0
        task.force_abyss_combat = lambda: calls.append('接着打')
        task.combat_end = lambda: calls.append('收')
        MatrixTask.combat_loop(task)
        return task, calls

    def test_failed_switch_stops_for_a_restart(self):
        task, calls = self.loop(NotInCombatException(FAILED_SWITCH))
        self.assertEqual((task.died, task.fallen, calls), ('灯灯', {1}, ['收']))
        self.assertTrue(task.restart_due())
        # 重开满了: 不停, 照常打到出结算
        task, calls = self.loop(NotInCombatException(FAILED_SWITCH), restarts=RESTART_LIMIT)
        self.assertEqual((task.died, calls), ('灯灯', ['接着打', '收']))
        self.assertFalse(task.restart_due())
        # 菜单里没有重新挑战(这一局不重开了): 也不停
        task, calls = self.loop(NotInCombatException(FAILED_SWITCH), restart_off=True)
        self.assertEqual(calls, ['接着打', '收'])

    def test_coco_restarts_capped(self):
        """椰果轴凹分的那局: 局里重开算凹了一次, 凹的次数用完就不再重开, 打完这一局(接着换轮椅轴保底)。"""
        task, calls = self.loop(NotInCombatException(FAILED_SWITCH))
        task.coco_restarts = 1
        self.assertEqual(task.restart_limit(), 1)
        self.assertTrue(task.restart_due())
        task.restarts = 1
        self.assertFalse(task.restart_due())
        task.coco_restarts, task.restarts = 0, 0
        self.assertFalse(task.restart_due())
        task.coco_restarts = 9
        self.assertEqual(task.restart_limit(), RESTART_LIMIT)
        task.coco_restarts = None
        self.assertEqual(task.restart_limit(), RESTART_LIMIT)

    def test_revive_popup_means_dead(self):
        task, calls = self.loop(CharDeadException(FAILED_SWITCH))
        self.assertEqual((task.died, task.fallen, calls), ('灯灯', {1}, ['收']))
        self.assertIn('有角色倒下', task.logs)
        task, _calls = self.loop(CharDeadException('combat check not in combat'), recent=False)
        self.assertEqual((task.died, task.fallen), ('有人', set()))  # 不知道是谁也重开

    def test_other_breaks_are_not_deaths(self):
        task, calls = self.loop(NotInCombatException('combat check not in combat'))
        self.assertEqual((task.died, calls), (None, ['接着打', '收']))


class AffixReadTest(unittest.TestCase):
    """怪的词条(12-20 实机): 一只只点头像, 点开「危机演进」那排的词条读说明, 点空白处关掉; 乘胜追击不点。
    一只怪的词条都读到了才存, 没点开的那只下一队再读。"""
    NAMES = ('飞廉之猩', '达妮娅', '无冠者', '辛吉勒姆', '矩阵奇藏')
    CHIPS = {  # 第几只 -> [(那排读到的字, x, 点开的说明几行)]
        0: [('危机应对·乘胜追击', 0.46, ['击败飞廉之猩后，当前队伍中的所有共鸣者免疫所有伤害']),
            ('、危机演进·破枷之怒', 0.63, ['飞廉之猩受到伤害降低20%。被谐度破坏时，飞廉之猩受到', '伤害提升12.5%，可叠加4层。'])],
        1: [('基础特性', 0.46, ['达妮娅受到所有类型的異常效应伤害最终提升25%。'])],
        2: [('危机应对·乘胜追击', 0.46, ['击败后免伤']), ('危机演进·战争艺术', 0.63, ['共鸣者响应同奏时，该共鸣者',
                                                                       '造成的伤害最终提升40%。'])],
        3: [('基础特性', 0.46, ['每层迷航使辛吉勒姆受到的最终伤害提升10%。']), ('危机演进·壁垒协议', 0.76,
                                                                    ['辛吉勒姆受到伤害最终降低25%.'])],
        4: [('危机应对·乘胜追击', 0.46, ['击败后免伤']), ('危机演进·矩阵奇藏', 0.63, ['伤害按1.1倍积分。'])],
    }

    def make(self, folder, broken=(), known=None):
        calls, logs = [], []
        screen = {'selected': 4, 'open': None}
        season = Season(enemies=tuple(Enemy(name) for name in self.NAMES), affixes=known)

        def ocr(*_box, name='', **_kwargs):
            chips = self.CHIPS[screen['selected']]
            if name == 'matrix_affix_row':
                return [text(title, x=x, y=0.29, width=0.1) for title, x, _lines in chips]
            if name == 'matrix_affix_hint':
                return [text('点击空白处关闭', x=0.45, y=0.87, width=0.1)] if screen['open'] else []
            if name == 'matrix_affix_text':
                return [text(line, x=0.41, y=0.45 + 0.04 * row, width=0.18) for row, line in enumerate(screen['open'])]
            return []

        def click_box(box, after_sleep=0):
            calls.append(('点', box.name))
            if box.name not in broken:
                screen['open'] = next(lines for title, _x, lines in self.CHIPS[screen['selected']] if title == box.name)

        def click_relative(x, y, after_sleep=0):
            self.assertEqual((x, y), AFFIX_CLOSE_POINT)
            calls.append('关')
            screen['open'] = None

        def click_ref(x, y, after_sleep=0):
            screen['selected'] = next(index for index in range(5) if portrait_x(index, screen['selected']) == x)
            calls.append(('头像', screen['selected']))

        task = SimpleNamespace(ocr=ocr, click_box=click_box, click_relative=click_relative, click_ref=click_ref,
                               next_frame=lambda: None, capture=lambda tag: calls.append(('截图', tag)),
                               log_info=logs.append, width=2560,
                               store=MatrixStore([season], path=os.path.join(folder, 'learn.json')))
        return bind(task, 'read_affixes', 'read_enemy_affixes', 'close_affix'), season, calls, logs

    def test_reads_every_enemy(self):
        with tempfile.TemporaryDirectory() as folder:
            task, season, calls, logs = self.make(folder)
            self.assertEqual(task.read_affixes(season, 4), 4)  # 从第 1 只读起, 最后选中的是第 5 只
            self.assertEqual(season.affixes['飞廉之猩'], {
                '危机演进破枷之怒': '飞廉之猩受到伤害降低20%。被谐度破坏时，飞廉之猩受到伤害提升12.5%，可叠加4层。'})
            self.assertEqual(set(season.affixes['辛吉勒姆']), {'基础特性', '危机演进壁垒协议'})
            self.assertNotIn(('点', '危机应对·乘胜追击'), calls)
            self.assertEqual(calls[:4], [('头像', 0), ('点', '、危机演进·破枷之怒'), '关', ('头像', 1)])
            self.assertEqual(calls.count('关'), 6)  # 点开一个关一个
            self.assertTrue(any('这期怪的词条: ' in log and '飞廉之猩 受伤x0.80' in log for log in logs))
            stored = MatrixStore.load(os.path.join(folder, 'learn.json')).seasons[season.key].affixes
            self.assertEqual(stored, season.affixes)  # 存进学习文件, 以后不再读

    def test_unopened_enemy_read_next_time(self):
        with tempfile.TemporaryDirectory() as folder:
            task, season, calls, logs = self.make(folder, broken=('危机演进·战争艺术',))
            task.read_affixes(season, 4)
            self.assertEqual(set(season.affixes), {'飞廉之猩', '达妮娅', '辛吉勒姆', '矩阵奇藏'})
            self.assertIn(('截图', 'unknown_affix_popup'), calls)
            self.assertIn('无冠者 的词条「危机演进战争艺术」没点开, 下一队再读', logs)
            # 下一队: 只点没读到的那只
            task, season, calls, _logs = self.make(folder, known=dict(season.affixes))
            self.assertEqual(task.read_affixes(season, 4), 2)
            self.assertEqual([call for call in calls if call[0] == '头像'], [('头像', 2)])
            self.assertEqual(set(season.affixes), set(self.NAMES))


if __name__ == '__main__':
    unittest.main()
