"""自动深塔的纯逻辑(src/endgame/tower_run.py)和任务里不碰游戏的部分: 认页面标题、认结算、配队 -> 要打的层、
「只打这些层」怎么读、开始按钮只在认对的页面上点、结算页点「返回深塔」/「再次挑战」、只有打输才重打、
列表里认不出的卡(新皮肤)挨个点看预览并记住卡面、角色列表点滚动条翻页(认不出滚动条才用滚轮)。

在 coco-ww 根目录跑:  python\\python.exe -X utf8 -m unittest tests.test_endgame_tower_run
"""
import datetime
import json
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from src.char.BaseChar import Elements  # noqa: E402
from src.endgame.axis_catalog import KIND_WHEELCHAIR, MODE_MATRIX, MODE_TOWER, SOURCE_WORKSHOP, AxisEntry  # noqa: E402
from src.endgame.characters import ROVER, char_info  # noqa: E402
from src.endgame.formation import (  # noqa: E402
    ELEMENT_HUES, MODE_BUTTON, TOWER_LIST, Recognized, list_scrollbar, mode_icon_point, mode_label_box,
    scrollbar_page_down,
)
from src.endgame.planner import (  # noqa: E402
    COPY_NONE, COPY_TO_2, TOWER_LEFT, TOWER_MIDDLE, TOWER_RIGHT, Candidate, CopiedRow, EmptySlot, ModePlan, TeamPick,
    TowerFloor, tower_floors,
)
from src.endgame.axis_catalog import MODE_WASTES  # noqa: E402
from src.endgame.roster import Roster  # noqa: E402
from src.endgame.settings import (  # noqa: E402
    OPTIONS_DEFAULT, STYLE_AUTO, STYLE_PLAN, load_settings, mode_option, mode_style, plan_options, with_mode_option,
    with_mode_style,
)
from src.endgame.tower_run import (  # noqa: E402
    PAGE_FLOORS, PAGE_FORMATION, PAGE_OTHER_ZONE, PAGE_PERIODIC, PAGE_SELECT, PAGE_UNKNOWN, PAGE_WORLD, RESULT_FAILED,
    NEW_RECORD_MARKS, OLD_RECORD_MARKS, RESULT_MARKS, RESULT_SUCCESS, Enemy, FloorEffect, Page, effect_slot,
    floor_jobs, gold_marks, load_effects, parse_floor_effect, parse_reset, parse_title, read_enemies, read_floor,
    read_result, save_effects, towers_in,
)
from src.task.TowerTask import (  # noqa: E402
    EXIT_TEXT, FLOOR_ROW_YS, FULL_MARKS, LIST_SCROLLBAR_SPAN, LIST_SCROLLBAR_THUMB_XS, LIST_SCROLLBAR_TRACK_XS,
    LIST_SCROLLBAR_X, MARK_XS, RESULT_RETURN_POINT, RETRY_TEXT, RETURN_TEXT, TowerTask,
)


def pick(tower, floor, members, order=None, rover_form=None, char_modes=None):
    entry = AxisEntry(members=tuple(sorted(members, key=str.casefold)), source=SOURCE_WORKSHOP, kind=KIND_WHEELCHAIR,
                      rover_form=rover_form, char_modes=dict(char_modes or {}))
    return TeamPick(slot=f'{tower} {floor}', key=(MODE_TOWER, tower, floor),
                    candidate=Candidate(entry=entry, order=tuple(order or members)))


class ParseTitleTest(unittest.TestCase):
    def test_pages(self):
        cases = [
            ('深境之塔·第3层', '', Page(PAGE_FORMATION, TOWER_MIDDLE, 3)),
            ('残响之塔 - 第 一 层', '', Page(PAGE_FORMATION, TOWER_LEFT, 1)),
            ('回音之塔第4层', '', Page(PAGE_FORMATION, TOWER_RIGHT, 4)),
            ('深境区·深境之塔', '', Page(PAGE_FLOORS, TOWER_MIDDLE, zone='深境区')),
            ('深境区残响之塔', '', Page(PAGE_FLOORS, TOWER_LEFT, zone='深境区')),
            ('稳定区·回音之塔', '', Page(PAGE_OTHER_ZONE, TOWER_RIGHT, zone='稳定区')),
            ('逆境深塔', '', Page(PAGE_SELECT)),
            ('', '离开深境区', Page(PAGE_SELECT)),
            ('周期挑战', '', Page(PAGE_PERIODIC)),
            ('随便什么', '', Page(PAGE_UNKNOWN)),
            (None, None, Page(PAGE_UNKNOWN)),
        ]
        for text, extra, page in cases:
            with self.subTest(text=text):
                self.assertEqual(parse_title(text, extra), page)


class FloorEffectTest(unittest.TestCase):
    """层列表右边「深境干扰」(12-14 实机 OCR 原文, 带「挑战记录已复写」「推荐属性」和后面的挑战目标)。"""

    def test_parse(self):
        cases = [
            ('推荐属性深境干扰敌方导电抗性和湮灭抗性降低10%，冷凝抗性和气动抗性提升10%。暴击伤害提升25%。'
             '角色响应同奏时，自身造成导电伤害提升30%，持续20秒。挑战目标通关剩余时间90秒',
             FloorEffect((Elements.ELECTRIC, Elements.HAVOC), (Elements.ICE, Elements.WIND), ('同奏',))),
            ('深境干扰战斗开始60秒后，角色攻击命中敌人时会使敌人受到伤害最终提升5%，每经过5秒该效果值提升5％，'
             '最高提升至60％。敌方全属性抗性提升15%。敌方处于异常效应状态或谐度·偏移时移除。敌方受到伤害最终提升20%。'
             '角色造成震谐伤害最终提升100%。角色施放变奏技能时，普攻最终伤害提升50%，持续20秒。'
             '角色附加虚湮效应后，自身造成伤害最终提升45%，持续30秒。挑战目标通关剩余时间60秒',
             FloorEffect(systems=('异常效应', '谐度破坏'))),
            ('挑战记录已复写深境干扰推荐属性敌方气动抗性降低10％角色造成伤害时，无视目标25%防御。'
             '敌方拥有異常效应时，受到伤害加深20%。挑战目标通关挑战通关剩余时间90秒姚战对免',
             FloorEffect((Elements.WIND,), (), ('异常效应',))),
            ('深境干扰推荐属性敌方冷凝抗性降低10％角色施放变奏技能时，攻击提升20%，持续15秒；角色施放共鸣技能时，'
             '共鸣解放伤害加成提升30%，持续5秒，重复触发刷新持续时间挑战目标通关挑战',
             FloorEffect((Elements.ICE,))),
            ('', FloorEffect()),
        ]
        for text, effect in cases:
            with self.subTest(text=text[:20]):
                self.assertEqual(parse_floor_effect(text), effect)

    def test_fusion_burst_is_an_anomaly(self):
        """热熔的异常效应叫聚爆(以前词表里写成了「焚灼」, 只写聚爆的干扰认不出偏向异常效应)。"""
        self.assertEqual(parse_floor_effect('深境干扰角色附加聚爆效应后，自身造成伤害最终提升45%，持续30秒。挑战目标').systems,
                         ('异常效应',))

    def test_challenge_list_is_not_read(self):
        # 挑战目标、挑战对象那块的字不算(怪的名字、「气动」图标说明之类)
        self.assertEqual(parse_floor_effect('深境干扰暴击伤害提升25%。挑战目标通关剩余时间90秒挑战对象同奏导电伤害提升'),
                         FloorEffect())

    def test_describe(self):
        effect = FloorEffect((Elements.ELECTRIC, Elements.HAVOC), (Elements.ICE, Elements.WIND), ('同奏',))
        self.assertEqual(effect.describe(), '利导电、湮灭 抗冷凝、气动 同奏')
        self.assertEqual(FloorEffect().describe(), '没有属性、体系偏向')
        ice, plain = Enemy('霜鬃狼', Elements.ICE, 100), Enemy('坚岩斗士', None, 80)
        full = FloorEffect(effect.favored, enemies=(ice, plain, ice))
        self.assertEqual(full.describe_enemies(), '冷凝x2、物理')
        self.assertEqual(full.resisted, (Elements.ICE,))  # 物理怪什么都不抗
        self.assertEqual(full.summary(), '怪: 冷凝x2、物理; 干扰: 利导电、湮灭')
        self.assertEqual(FloorEffect().summary(), '怪: 没读到; 干扰: 没有属性、体系偏向')

    def test_reset(self):
        self.assertEqual(parse_reset('G距周期重置21天0小时'), datetime.timedelta(days=21))
        self.assertEqual(parse_reset('距周期重置 3 天 12 小时'), datetime.timedelta(days=3, hours=12))
        self.assertIsNone(parse_reset('逆境深塔'))

    def test_save_and_expire(self):
        effects = {effect_slot(TOWER_MIDDLE, 1): FloorEffect(
                       (Elements.ELECTRIC,), (Elements.ICE,), ('同奏',),
                       (Enemy('芙露德莉斯', Elements.WIND, 100), Enemy('坚岩斗士', None, 75)), '敌方导电抗性降低10%'),
                   effect_slot(TOWER_LEFT, 4): FloorEffect()}
        now = datetime.datetime(2026, 12, 14, 4, 30)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'tower_floors.json')
            self.assertEqual(load_effects(path, now), {})  # 没读过
            save_effects(effects, datetime.timedelta(days=21), path, now)
            loaded = load_effects(path, now + datetime.timedelta(days=20))
            self.assertEqual(loaded, effects)
            self.assertEqual(loaded[effect_slot(TOWER_MIDDLE, 1)].text, '敌方导电抗性降低10%')
            self.assertEqual(load_effects(path, now + datetime.timedelta(days=21)), {})  # 换期作废
            save_effects(effects, None, path, now)
            self.assertEqual(load_effects(path, now), {})  # 不知道哪天换期的不用
            with open(path, 'w', encoding='utf-8') as file:
                file.write('{坏')
            self.assertEqual(load_effects(path, now), {})
            old = {'slots': {effect_slot(TOWER_MIDDLE, 1): {'favored': ['ELECTRIC'], 'disfavored': [], 'systems': []}},
                   'expires': '2027-01-04T04:35'}
            with open(path, 'w', encoding='utf-8') as file:
                json.dump(old, file)
            self.assertEqual(load_effects(path, now), {})  # 12-17 以前存的没读怪: 重读


def text_box(name, x, y, width, height):
    return SimpleNamespace(name=name, x=x, y=y, width=width, height=height)


class ReadFloorTest(unittest.TestCase):
    """层列表右边: 每只怪「等级100」左边的属性图标(按实机的样子画: 50 见方、框线是属性的颜色、底色花)。"""
    GRAY = (176, 172, 168)

    def frame(self, icons, width):
        """icons = [(中心 x, 中心 y, 属性), …](2560 下)。"""
        rng = np.random.default_rng(7)
        frame = cv2.GaussianBlur(rng.integers(20, 90, (1440, 2560, 3), np.uint8), (31, 31), 0)
        for x, y, element in icons:
            color = self.GRAY if element is None else tuple(
                int(value) for value in cv2.cvtColor(np.uint8([[[ELEMENT_HUES[element], 190, 225]]]),
                                                     cv2.COLOR_HSV2BGR)[0, 0])
            cv2.rectangle(frame, (x - 24, y - 24), (x + 24, y + 24), color, 2)
            cv2.circle(frame, (x, y), 11, color, -1)
        return cv2.resize(frame, (width, width * 9 // 16), interpolation=cv2.INTER_AREA)

    def test_icons(self):
        for element in (*ELEMENT_HUES, None):
            for width in (2560, 1920, 1280):
                with self.subTest(element=element, width=width):
                    k = width / 2560
                    frame = self.frame([(1267, 958, element)], width)
                    # 「等级100」: 字左边 1301, 宽 131; 720p 时图标常被读进同一块, 只有右沿可靠
                    texts = [text_box('☆等级100', 1262 * k, 938 * k, 171 * k, 41 * k)]
                    self.assertEqual(read_enemies(texts, frame), (Enemy('', element, 100),))

    def test_panel(self):
        frame = self.frame([(1267, 1034, None), (1915, 1034, Elements.ELECTRIC)], 2560)
        texts = [
            text_box('深境干扰', 1056, 211, 150, 45), text_box('推荐属性', 1974, 209, 153, 46),
            text_box('敌方气动抗性降低10%', 1152, 295, 400, 38),
            text_box('攻击提升20%，持续15', 1153, 358, 400, 39), text_box('秒。', 1148, 401, 63, 46),
            text_box('挑战目标', 1056, 494, 150, 46), text_box('通关剩余时间90秒', 1154, 564, 279, 40),
            text_box('挑战对象', 1058, 790, 146, 40), text_box('坚岩斗士', 1243, 945, 150, 46),
            text_box('琉璃刀伶', 1891, 945, 150, 46), text_box('等级80', 1949, 1014, 115, 41),
            text_box('等级80', 1301, 1014, 115, 41), text_box('奏谕乐师', 1243, 1122, 150, 46),
        ]
        effect = read_floor(texts, frame)
        self.assertEqual(effect.enemies, (Enemy('坚岩斗士', None, 80), Enemy('琉璃刀伶', Elements.ELECTRIC, 80)))
        self.assertEqual(effect.favored, (Elements.WIND,))
        self.assertEqual(effect.text, '敌方气动抗性降低10%。攻击提升20%，持续15秒。')  # 按行拼, 「%」结尾补句号
        self.assertEqual(read_floor([], frame), FloorEffect())


class ReadResultTest(unittest.TestCase):
    def test_results(self):
        self.assertEqual(read_result('挑战成功'), RESULT_SUCCESS)
        self.assertEqual(read_result('挑 战 成 功 用时 80 秒'), RESULT_SUCCESS)
        self.assertEqual(read_result('挑战失败'), RESULT_FAILED)
        self.assertEqual(read_result('时间耗尽'), RESULT_FAILED)
        self.assertEqual(read_result('挑战成功 挑战失败'), RESULT_FAILED)  # 两样都读到时按失败算, 宁可重打
        self.assertIsNone(read_result('确认成绩'))
        self.assertIsNone(read_result(''))


class FloorJobsTest(unittest.TestCase):
    def test_order_notes_and_copies(self):
        plan = ModePlan(mode=MODE_TOWER, rows=[
            CopiedRow(slot='残响之塔 1~3 层', key=(MODE_TOWER, TOWER_LEFT, 'copy', 1), members=(), cost=6),
            pick(TOWER_MIDDLE, 2, ('Aemeath', 'Linnai', 'Mornye')),
            pick(TOWER_MIDDLE, 1, ('Hsin', 'Lily', 'Suoming'), char_modes={'Hsin': '同奏'}),
            EmptySlot(slot='回音之塔 4 层', key=(MODE_TOWER, TOWER_RIGHT, 4), reason='人不够'),
            pick(TOWER_LEFT, 4, ('Sanhua', 'Suoming', 'Verina')),
            pick(MODE_MATRIX, 1, ('Hsin', 'Lily', 'Suoming')),  # 别的玩法的行不算
        ])
        jobs, notes = floor_jobs(plan)
        self.assertEqual([(job.tower, job.floor) for job in jobs],
                         [(TOWER_LEFT, 4), (TOWER_MIDDLE, 1), (TOWER_MIDDLE, 2)])
        self.assertEqual(notes, ['回音之塔 4 层没排上队(人不够), 跳过'])
        self.assertEqual(towers_in(jobs), [TOWER_LEFT, TOWER_MIDDLE])
        self.assertEqual(jobs[1].label, '深境之塔 1 层')
        self.assertEqual(jobs[1].team_label, '心(同奏)/莉莉/锁暝')

    def test_order_and_rover_label(self):
        job_list, _notes = floor_jobs(ModePlan(mode=MODE_TOWER, rows=[
            pick(TOWER_MIDDLE, 3, ('Douling', 'Hsin', 'Rover'), order=('Hsin', 'Douling', 'Rover'),
                 rover_form=Elements.ELECTRIC)]))
        self.assertEqual(job_list[0].order, ('Hsin', 'Douling', 'Rover'))
        self.assertEqual(job_list[0].team_label, '心(电磁)/卜灵/雷主')  # 说明没写模态: 按队友定


class SettingsTest(unittest.TestCase):
    """任务开打前自己读「自动打本」页存的选项(只读), 排出来的配队要和页面上看到的一样。"""

    def write(self, folder, content):
        path = os.path.join(folder, 'EndgameTab.json')
        with open(path, 'w', encoding='utf-8') as file:
            file.write(content)
        return path

    def test_missing_or_broken_file_gives_defaults(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(load_settings(os.path.join(folder, 'none.json')), OPTIONS_DEFAULT)
            path = self.write(folder, '{broken')
            self.assertEqual(load_settings(path), OPTIONS_DEFAULT)
            with open(path, encoding='utf-8') as file:
                self.assertEqual(file.read(), '{broken')  # 只读, 坏文件也不改

    def test_auto_style_ignores_the_two_switches(self):
        """全自动分析不看「允许进阶/椰果轴」「按定位凑」(用户 12-31), 三个本一样; 按配队表照开关。"""
        off = {'allow_advanced': False, 'allow_generic': False}
        for mode in (MODE_TOWER, MODE_MATRIX, MODE_WASTES):
            for style, expected in ((STYLE_AUTO, True), (STYLE_PLAN, False)):
                with self.subTest(mode=mode, style=style):
                    stored = dict(OPTIONS_DEFAULT, mode_options={mode: dict(off, style=style)})
                    options = plan_options(stored, mode, wastes_gold=(), wastes_resist={}, tower_effects={},
                                           wastes_features={}, wastes_monsters={})
                    self.assertEqual((options.allow_advanced, options.allow_generic), (expected, expected))

    def test_stored_options_become_plan_options(self):
        stored = {'allow_advanced': True, 'tower_copy': COPY_TO_2, 'copy_per_floor': False,
                  'copy_teams': {TOWER_LEFT: {'1': ['Camellya', 'Sanhua', None]}},
                  'manual_picks': {'tower/middle/3': 'axis-1', 'bad': 3},
                  'manual_teams': {'tower|middle|3': 'Hsin+Lily+Suoming', 'tower|middle|4': 'Hsin+Lily',
                                   'tower|left|4': 'Hsin+Rover+Suisui'},
                  'matrix_teams': {'stable': 1, 'singularity': 0, 'other': 2}}
        with tempfile.TemporaryDirectory() as folder:
            options = plan_options(load_settings(self.write(folder, json.dumps(stored))), MODE_TOWER)
        # 挑的人: 不是三个不同的人、漂泊者没写形态的不要; 矩阵队数: 1~20 才算
        self.assertEqual(options.teams, {'tower|middle|3': 'Hsin+Lily+Suoming'})
        self.assertEqual(options.matrix_teams, {'stable': 1})
        self.assertTrue(options.allow_advanced)
        self.assertTrue(options.allow_generic)  # 没存的用默认
        self.assertEqual(options.tower_copy, COPY_TO_2)
        self.assertEqual(options.copy_teams[TOWER_LEFT], {1: ('Camellya', 'Sanhua'), 2: ('Camellya', 'Sanhua'),
                                                          3: ('Camellya', 'Sanhua')})
        self.assertEqual(options.manual, {'tower/middle/3': 'axis-1'})
        self.assertEqual(plan_options({'tower_copy': 'nonsense'}, MODE_TOWER).tower_copy, COPY_NONE)
        # 打不打稳态协议: 会复写, 没存过、存坏了都是不打
        self.assertFalse(options.matrix_stable)
        self.assertTrue(plan_options({'matrix_stable': True}, MODE_MATRIX).matrix_stable)
        self.assertFalse(plan_options({'matrix_stable': 'yes'}, MODE_MATRIX).matrix_stable)

    def test_switches_are_kept_per_mode(self):
        # 12-09 以前三个本共用顶层那两项; 哪个本单独改过就照它自己的
        stored = {'allow_advanced': True, 'allow_generic': True,
                  'mode_options': {MODE_MATRIX: {'allow_generic': False}, MODE_WASTES: {'allow_advanced': 'yes'}}}
        self.assertTrue(plan_options(stored, MODE_TOWER).allow_generic)
        matrix = plan_options(stored, MODE_MATRIX)
        self.assertEqual((matrix.allow_advanced, matrix.allow_generic), (True, False))
        self.assertTrue(mode_option(stored, MODE_WASTES, 'allow_advanced'))  # 存坏了的照共用值
        self.assertFalse(mode_option({'mode_options': 'broken'}, MODE_TOWER, 'allow_advanced'))  # 默认
        changed = with_mode_option(stored, MODE_TOWER, 'allow_advanced', False)
        self.assertEqual(changed[MODE_TOWER], {'allow_advanced': False})
        self.assertEqual(changed[MODE_MATRIX], {'allow_generic': False})
        self.assertNotIn(MODE_TOWER, stored['mode_options'])  # 给的是新字典, 赋回选项才存盘
        self.assertFalse(plan_options(dict(stored, mode_options=changed), MODE_TOWER).allow_advanced)
        self.assertTrue(plan_options(dict(stored, mode_options=changed), MODE_WASTES).allow_advanced)

    def test_style_per_mode(self):
        """打法每个本各存各的: 全自动分析不看手选(挑的人、轴、矩阵加删的队、海墟的信物), 深塔才按深境干扰排;
        按配队表照原来的(手选的照用, 深塔不按干扰排)。"""
        stored = {'manual_picks': {'tower/middle/3': 'axis-1'},
                  'manual_teams': {'tower|middle|3': 'Hsin+Lily+Suoming'},
                  'matrix_teams': {'stable': 1}, 'wastes_tokens': {'wastes|9|upper': '黄金信物1'},
                  'mode_options': {MODE_TOWER: {'style': STYLE_AUTO}, MODE_MATRIX: {'style': 'nonsense'}}}
        self.assertEqual(mode_style(stored, MODE_TOWER), STYLE_AUTO)
        self.assertEqual(mode_style(stored, MODE_MATRIX), STYLE_PLAN)  # 存坏了: 按配队表
        self.assertEqual(mode_style({}, MODE_WASTES), STYLE_PLAN)
        effect = object()
        tower = plan_options(stored, MODE_TOWER, tower_effects={'tower/middle/3': effect})
        self.assertEqual((tower.manual, tower.teams), ({}, {}))
        self.assertEqual((tower.tower_auto, tower.tower_effects), (True, {'tower/middle/3': effect}))
        planned = plan_options(dict(stored, mode_options={}), MODE_TOWER, tower_effects={'tower/middle/3': effect})
        self.assertEqual(planned.manual, {'tower/middle/3': 'axis-1'})
        self.assertEqual(planned.teams, {'tower|middle|3': 'Hsin+Lily+Suoming'})
        self.assertEqual((planned.tower_auto, planned.tower_effects), (False, {}))  # 按配队表: 原来的排法, 不看怪和干扰
        self.assertEqual(plan_options(stored, MODE_MATRIX).matrix_teams, {'stable': 1})
        auto_matrix = plan_options(dict(stored, mode_options={MODE_MATRIX: {'style': STYLE_AUTO}}), MODE_MATRIX)
        self.assertEqual((auto_matrix.matrix_teams, auto_matrix.manual, auto_matrix.teams), ({}, {}, {}))
        wastes = plan_options(stored, MODE_WASTES, wastes_gold=(), wastes_resist={})
        self.assertEqual(wastes.wastes_tokens, {'wastes|9|upper': '黄金信物1'})
        wastes = plan_options(dict(stored, mode_options={MODE_WASTES: {'style': STYLE_AUTO}}), MODE_WASTES,
                              wastes_gold=(), wastes_resist={})
        self.assertEqual(wastes.wastes_tokens, {})
        changed = with_mode_style(stored, MODE_MATRIX, STYLE_AUTO)
        self.assertEqual((changed[MODE_MATRIX], changed[MODE_TOWER]), ({'style': STYLE_AUTO}, {'style': STYLE_AUTO}))
        self.assertEqual(stored['mode_options'][MODE_MATRIX], {'style': 'nonsense'})  # 给的是新字典
        self.assertEqual(with_mode_style({}, MODE_WASTES, 'x')[MODE_WASTES], {'style': STYLE_PLAN})
        both = with_mode_option({'mode_options': changed}, MODE_MATRIX, 'allow_advanced', True)
        self.assertEqual(both[MODE_MATRIX], {'style': STYLE_AUTO, 'allow_advanced': True})  # 开关和打法互不覆盖


class TowerTaskHelpersTest(unittest.TestCase):
    def only(self, text):
        return TowerTask.only_floors(SimpleNamespace(config={TowerTask.CONFIG_ONLY: text},
                                                     CONFIG_ONLY=TowerTask.CONFIG_ONLY))

    def test_only_floors(self):
        self.assertEqual(self.only(''), set())
        self.assertEqual(self.only('深境3, 残响4'), {(TOWER_MIDDLE, 3), (TOWER_LEFT, 4)})
        self.assertEqual(self.only('回音之塔第2层 深境之塔 1'), {(TOWER_RIGHT, 2), (TOWER_MIDDLE, 1)})
        self.assertEqual(self.only('深境5 乱写'), set())

    def fake(self, page_kind, texts):
        clicks = []
        task = SimpleNamespace(
            read_page=lambda: Page(page_kind),
            ocr=lambda *args, **kwargs: texts,
            click_box=lambda box, after_sleep=0: clicks.append(('box', box)),
            click_relative=lambda x, y, after_sleep=0: clicks.append(('relative', x, y)),
        )
        return task, clicks

    def test_start_button_only_on_the_expected_page(self):
        task, clicks = self.fake(PAGE_FORMATION, [])
        # 以为在层列表(要点「挑战开始」), 其实已经在编队页: 同一个位置是「开启挑战」, 不能点
        self.assertFalse(TowerTask.click_start(task, None, (0.832, 0.912), PAGE_FLOORS))
        self.assertEqual(clicks, [])
        task, clicks = self.fake(PAGE_FLOORS, [])
        self.assertTrue(TowerTask.click_start(task, None, (0.832, 0.912), PAGE_FLOORS))
        self.assertEqual(clicks, [('relative', 0.832, 0.912)])
        task, clicks = self.fake(PAGE_FLOORS, ['挑战开始'])
        self.assertTrue(TowerTask.click_start(task, None, (0.832, 0.912), PAGE_FLOORS))
        self.assertEqual(clicks, [('box', '挑战开始')])

    def full(self, counts):
        """选塔页(2560 宽): 三座塔名中心 594 / 1280 / 1966, 各自的「12/12」在塔名中心往右 0.07 宽。"""
        labels = [text_box('残响之塔', 494, 150, 200, 40), text_box('深境之塔', 1180, 150, 200, 40),
                  text_box('回音之塔', 1866, 150, 200, 40)]
        task = SimpleNamespace(width=2560, read_page=lambda: Page(PAGE_SELECT), log_info=lambda message: None,
                               ocr=lambda *args, name='', **kwargs: labels if name == 'tower_labels' else counts)
        return TowerTask.tower_full(task, TOWER_MIDDLE)

    def test_tower_full_reads_its_own_count(self):
        """印记数归给左边最近的塔名; 这座塔的没读出来, 不拿隔壁塔的(以前隔壁满了就把没打完的这座跳过去)。"""
        left, right = text('12/12', 773, 820), text('12/12', 2145, 820)
        self.assertTrue(self.full([left, text('12/12', 1459, 820), right]))
        self.assertFalse(self.full([left, text('9/12', 1459, 820), right]))
        self.assertFalse(self.full([left, right]))


def text(name, x=100, y=100):
    return SimpleNamespace(name=name, x=x, y=y)


class ResultPageTest(unittest.TestCase):
    """12-08 的结算页: 左下「返回深塔」; 右下中间层是「继续挑战」(直接去下一层, 队不对, 不点),
    最后一层和打输了是「再次挑战」(旁边「调整阵容」开关)。esc 关不掉。12-17: 重打有成绩的层打完只有「确认成绩」。"""

    def test_button_words(self):
        self.assertTrue(RETURN_TEXT.match('返回深塔'))
        self.assertTrue(RETURN_TEXT.match('确认成绩'))
        for other in ('继续挑战', '再次挑战', '调整阵容'):
            self.assertIsNone(RETURN_TEXT.match(other))
        self.assertTrue(RETRY_TEXT.search('再次挑战'))
        self.assertIsNone(RETRY_TEXT.search('继续挑战'))
        self.assertTrue(EXIT_TEXT.match('返回'))
        self.assertIsNone(EXIT_TEXT.match('重新挑战'))

    def fake(self, button, texts):
        clicks = []
        task = SimpleNamespace(
            click_result_button=lambda match, time_out: button,
            ocr=lambda *args, **kwargs: texts,
            click_relative=lambda x, y, after_sleep=0: clicks.append(('relative', x, y)),
        )
        return task, clicks

    def test_click_return(self):
        task, clicks = self.fake(True, [])
        self.assertTrue(TowerTask.click_result_return(task))
        self.assertEqual(clicks, [])
        # 字没认到, 但还在结算页: 点它的位置
        task, clicks = self.fake(False, [text('挑战成功')])
        self.assertTrue(TowerTask.click_result_return(task))
        self.assertEqual(clicks, [('relative', *RESULT_RETURN_POINT)])
        # 不在结算页(还在场内): 不乱点
        task, clicks = self.fake(False, [text('剩余时间')])
        self.assertFalse(TowerTask.click_result_return(task))
        self.assertEqual(clicks, [])

    def test_click_waits_until_the_button_is_still(self):
        """按钮从 y 1260 滑到 1228 才停; 没停稳时点的不算, 停稳后前 lost 下也没点上。"""
        def run(ys, lost=0, time_out=5):
            state = {'frame': -1, 'left': False}
            clicks, now = [], [0.0]

            def ocr(*_args, **_kwargs):
                y = ys[min(state['frame'], len(ys) - 1)] if ys else None
                return [] if state['left'] or y is None else [text('再次挑战', 1500, y)]

            def click_box(box, after_sleep=0):
                clicks.append(box.y)
                now[0] += after_sleep
                state['left'] = box.y == ys[-1] and len(clicks) > lost

            def next_frame():
                state['frame'] += 1

            def sleep(seconds):
                now[0] += seconds

            task = SimpleNamespace(height=1440, next_frame=next_frame, ocr=ocr, click_box=click_box, sleep=sleep)
            with mock.patch('src.task.TowerTask.time.time', lambda: now[0]):
                return TowerTask.click_result_button(task, RETRY_TEXT, time_out), clicks, state['left']

        self.assertEqual(run([None, 1260, 1245, 1233, 1228, 1228]), (True, [1228], True))
        self.assertEqual(run([1228], lost=2), (True, [1228] * 3, True))  # 没点上: 按钮还在, 再点
        self.assertEqual(run([1228], lost=9), (True, [1228] * 3, False))  # 怎么点都没用: 不没完没了
        self.assertEqual(run([]), (False, [], False))

    def test_leave_dialog(self):
        def run(texts, overwrite=False):
            clicks = []
            task = SimpleNamespace(handle_overwrite_dialog=lambda: overwrite, ocr=lambda *args, **kwargs: texts,
                                   click_box=lambda box, after_sleep=0: clicks.append(box.name),
                                   log_info=lambda message: None)
            return TowerTask.handle_result_dialogs(task), clicks

        self.assertEqual(run([text('确定离开吗?', y=300), text('取消', 100, 500), text('确认', 300, 500)]),
                         (True, ['确认']))
        self.assertEqual(run([text('获得奖励', y=300), text('确认', 300, 500)]), (False, []))
        self.assertEqual(run([], overwrite=True), (True, []))

    def test_retry(self):
        def run(clicked, page_kind, start_ok=True):
            calls = []
            page = Page(page_kind)
            task = SimpleNamespace(
                click_result_button=lambda match, time_out: clicked,
                handle_result_dialogs=lambda: calls.append('dialog'),
                wait_page=lambda predicate, time_out=8.0, post_action=None: page if predicate(page) else None,
                log_info=lambda message: None,
                click_start=lambda match, fallback, expected: calls.append(('start', expected)) or start_ok)
            return TowerTask.click_retry(task), calls

        self.assertEqual(run(False, PAGE_WORLD), (False, []))
        self.assertEqual(run(True, PAGE_WORLD), (True, ['dialog']))
        # 「调整阵容」开着: 先进编队页, 队没变, 直接开打
        self.assertEqual(run(True, PAGE_FORMATION), (True, ['dialog', ('start', PAGE_FORMATION)]))
        self.assertFalse(run(True, PAGE_FORMATION, start_ok=False)[0])

    def test_leave_after_failure(self):
        def run(returned, page_kind):
            calls = []
            task = SimpleNamespace(click_result_return=lambda time_out=8: returned,
                                   read_page=lambda: Page(page_kind),
                                   leave_arena=lambda: calls.append('esc 菜单'),
                                   after_result=lambda job: calls.append('回层列表'))
            TowerTask.leave_after_failure(task, None)
            return calls

        self.assertEqual(run(True, PAGE_WORLD), ['回层列表'])
        self.assertEqual(run(False, PAGE_WORLD), ['esc 菜单', '回层列表'])  # 还在场内(没打起来)
        self.assertEqual(run(False, PAGE_FLOORS), ['回层列表'])

    def test_leave_arena(self):
        def run(buttons):
            calls = []
            task = SimpleNamespace(
                reset_to_false=lambda reason='': calls.append('脱战'),
                send_key=lambda key, after_sleep=0: calls.append(key),
                wait_ocr=lambda *args, **kwargs: buttons,
                capture=lambda name: calls.append(('capture', name)),
                log_info=lambda message: None,
                click_box=lambda box, after_sleep=0: calls.append(box.name),
                handle_result_dialogs=lambda: calls.append('dialog'))
            return TowerTask.leave_arena(task), calls

        # 按 esc 前先记成脱战: 菜单挡住 HUD, sleep_check 不再当脱战抛出来
        self.assertEqual(run([text('返回')]), (True, ['脱战', 'esc', '返回', 'dialog']))
        self.assertEqual(run([]), (False, ['脱战', 'esc', ('capture', 'unknown_pause_menu'), 'esc']))


class StartMarkerTest(unittest.TestCase):
    def test_box_reaches_a_near_marker(self):
        """出生点离开战标记近(12-17 残响之塔 4 层, 9 米)图标在画面 12% 上下: 框的上沿要比它高, 又不框进右上角的菜单图标。"""
        calls = []
        task = SimpleNamespace(dismiss_arena_details=lambda: calls.append('dismiss'),
                               box_of_screen=lambda x, y, to_x, to_y: (x, y, to_x, to_y),
                               find_abyss_start_marker=lambda box=None: calls.append(box) or 'marker')
        self.assertEqual(TowerTask.find_start_marker(task), 'marker')
        dismissed, (x, y, to_x, to_y) = calls
        self.assertEqual(dismissed, 'dismiss')
        self.assertLessEqual(y, 172 / 1440)  # 实机: 图标上沿 y=172(2560x1440)
        self.assertGreater(y, 101 / 1440)  # 右上角菜单图标下沿
        self.assertGreaterEqual(x, 0.15)  # 任务栏那个同样的图标


class FightOverTest(unittest.TestCase):
    def test_macro_asks_for_the_result_page(self):
        """宏来问打完没有(MacroKit): 看结算页那块字, 一秒最多读一次。"""
        texts, reads = iter(['挑战失败', '', '挑战成功']), []

        def ocr(*_args, **kwargs):
            reads.append(kwargs.get('name'))
            return [SimpleNamespace(name=next(texts), x=0, y=0)]

        task = SimpleNamespace(_over_checked=0.0, ocr=ocr)
        with mock.patch('src.task.TowerTask.time.time', side_effect=[100.0, 100.5, 101.2, 102.3]):
            self.assertEqual([TowerTask.fight_over(task) for _ in range(4)], [True, False, False, True])
        self.assertEqual(len(reads), 3)


class FightJobTest(unittest.TestCase):
    """只有认出「挑战失败」才按次数再次挑战; 没认出结算(不知道打没打)直接离开这层, 不重打。"""

    def run_job(self, results, retries, retry_ok=True, start_ok=True, marks=3, overwrote=None):
        calls = []
        outcomes = iter(results)

        def finish(_job):
            calls.append('返回深塔')
            task.overwrote = overwrote

        task = SimpleNamespace(
            info_set=lambda *args: None, log_info=lambda message: None, capture=lambda name: None,
            click_start=lambda *args: start_ok,
            fight_once=lambda job: next(outcomes),
            finish_success=finish, result_marks=lambda: marks,
            leave_after_failure=lambda job: calls.append('离开'),
            click_retry=lambda: calls.append('再次挑战') or retry_ok,
            record=lambda job, status, reason='': calls.append((status, reason)))
        TowerTask.fight_job(task, SimpleNamespace(label='深境之塔 3 层', tower=TOWER_MIDDLE, floor=3), retries)
        return calls

    def test_outcomes(self):
        self.assertEqual(self.run_job([RESULT_SUCCESS], 0), ['返回深塔', ('成功', '印记 3/3')])
        self.assertEqual(self.run_job([RESULT_FAILED, RESULT_SUCCESS], 1),
                         ['再次挑战', '返回深塔', ('成功', '第 2 次, 印记 3/3')])
        self.assertEqual(self.run_job([RESULT_SUCCESS], 0, marks=2, overwrote=True), ['返回深塔', ('成功', '印记 2/3')])
        self.assertEqual(self.run_job([RESULT_SUCCESS], 0, marks=1, overwrote=False),
                         ['返回深塔', ('成功', '印记 1/3, 没覆盖原纪录')])
        self.assertEqual(self.run_job([RESULT_FAILED, RESULT_FAILED], 1),
                         ['再次挑战', '离开', ('失败', '打了 2 次没过')])
        self.assertEqual(self.run_job([RESULT_FAILED], 2, retry_ok=False),
                         ['再次挑战', '离开', ('失败', '没找到再次挑战')])
        self.assertEqual(self.run_job(['没认出结算'], 3), ['离开', ('失败', '没认出结算')])
        self.assertEqual(self.run_job([], 3, start_ok=False), [('失败', '没点到开启挑战')])


class OverwriteDialogTest(unittest.TestCase):
    """重打有成绩的层, 结算后弹「确认纪录」(12-17 实机): 字上不写好坏, 数两边的印记, 新的不比原来少才覆盖。"""
    TEXTS = ('是否覆盖 深境区·回音之塔·第4层 的挑战成绩', '原纪录', '新纪录', '取消', '确认')

    @staticmethod
    def frame(*marks, width=2560):
        """marks = [(三个点, 几个是金的), …]; 没拿到的画灰的。"""
        frame = np.full((1440, 2560, 3), 235, np.uint8)
        for points, count in marks:
            for index, (x, y) in enumerate(points):
                triangle = np.array([(x, y - 18), (x - 20, y + 16), (x + 20, y + 16)])
                cv2.polylines(frame, [triangle], True, (50, 157, 208) if index < count else (150, 150, 150), 7)
        return cv2.resize(frame, (width, width * 9 // 16), interpolation=cv2.INTER_AREA)

    def test_count(self):
        for width in (2560, 1920, 1280):
            for count in range(4):
                with self.subTest(width=width, count=count):
                    self.assertEqual(gold_marks(self.frame((RESULT_MARKS, count), width=width), RESULT_MARKS), count)

    def answer(self, old, new, texts=TEXTS):
        """返回 (弹没弹框, 点了什么, 覆盖没有)。"""
        clicks = []
        frame = self.frame((OLD_RECORD_MARKS, old), (NEW_RECORD_MARKS, new))
        task = SimpleNamespace(
            ocr=lambda *args, **kwargs: [text_box(text, 100, 100 * index, 100, 40) for index, text in enumerate(texts)],
            sleep=lambda seconds: None, next_frame=lambda: frame, capture=lambda tag: None, log_info=lambda line: None,
            click_box=lambda box, after_sleep=0: clicks.append(box.name), overwrote=None,
            send_key=lambda key, after_sleep=0: clicks.append(key))
        task.keep_new_record = lambda text: TowerTask.keep_new_record(task, text)
        return TowerTask.handle_overwrite_dialog(task), clicks, task.overwrote

    def test_only_when_not_worse(self):
        self.assertEqual(self.answer(3, 3), (True, ['确认'], True))
        self.assertEqual(self.answer(1, 2), (True, ['确认'], True))
        self.assertEqual(self.answer(3, 2), (True, ['取消'], False))
        self.assertEqual(self.answer(0, 1), (True, ['确认'], True))  # 深境之塔过了也可能一个印记都没有
        self.assertEqual(self.answer(0, 0), (True, ['取消'], False))  # 没数出来: 留原来的
        self.assertEqual(self.answer(3, 0), (True, ['取消'], False))
        self.assertEqual(self.answer(2, 3, self.TEXTS[:3]), (True, ['esc'], False))  # 没认到按钮
        self.assertEqual(self.answer(2, 3, ('挑战成功',)), (False, [], None))

    def test_wastes_goes_by_the_words(self):
        from src.task.WastesTask import WastesTask
        self.assertTrue(WastesTask.keep_new_record(None, '是否覆盖原来的成绩'))
        self.assertFalse(WastesTask.keep_new_record(None, '本次积分低于原成绩, 是否覆盖'))


class FakeTower:
    """全自动分析开打前看的东西: 假的三座塔(每层几个印记、什么怪)和角色疲劳, 记下点了什么。"""
    CONFIG_FULL, CONFIG_ONLY = TowerTask.CONFIG_FULL, TowerTask.CONFIG_ONLY
    prepare_auto = TowerTask.prepare_auto
    scan_floors = TowerTask.scan_floors
    scan_fatigue = TowerTask.scan_fatigue
    record_teams = TowerTask.record_teams
    planned_jobs = TowerTask.planned_jobs
    only_floors = TowerTask.only_floors

    def __init__(self, marks, effects=None, fatigue=None, records=None, no_formation='', **config):
        self.marks = {tower: dict(enumerate(marks.get(tower, (3, 3, 3, 3)), 1))
                      for tower in (TOWER_LEFT, TOWER_RIGHT, TOWER_MIDDLE)}
        self.effects, self.fatigue, self.no_formation = effects or {}, fatigue, no_formation
        self.records = records or {}  # {(塔, 层): 这层现在的记录是谁打的}
        self.heads = SimpleNamespace(has=lambda name: True)
        self.config, self.calls, self.lines, self.at = config, [], [], None

    @property
    def frame(self):
        return self.at  # 假的层列表画面: 记着是哪座塔的, read_record 照它给

    def enter_tower(self, tower):
        self.at = tower
        self.calls.append(f'进{tower}')
        return True

    def tower_full(self, tower):
        return all(value == 3 for value in self.marks[tower].values())

    def floor_marks(self):
        return self.marks[self.at]

    def read_floor_panel(self, floor):
        self.calls.append(f'读{self.at}{floor}')
        return self.effects.get((self.at, floor), FloorEffect())

    def enter_formation(self, tower, floor, skip_full=False):
        self.calls.append(f'编队页{tower}{floor}')
        return self.no_formation

    def read_list(self, cost, roster):
        self.calls.append(f'读疲劳(扣{cost})')
        return self.fatigue, None

    def back_to_select(self):
        return True

    def go_to_tower_select(self):
        pass

    def ocr(self, *args, **kwargs):
        return []

    def info_set(self, *args):
        pass

    def log_info(self, line):
        self.lines.append(line)


class AutoPrepareTest(unittest.TestCase):
    """全自动分析开打前: 只看没满印记的层, 没读过的怪才读, 疲劳在扣得最少的那层编队页读, 读不到也照样排。"""
    HSIN, HIYUKI = ('Hsin', 'Lily', 'Suoming'), ('Hiyuki', 'Lucilla', 'Suisui')
    ICE = FloorEffect(enemies=(Enemy('霜鬃狼', Elements.ICE, 100),))
    THUNDER = FloorEffect(enemies=(Enemy('雷鬃狼', Elements.ELECTRIC, 90),))

    def prepare(self, task, cached=None):
        roster = Roster()
        for name in self.HSIN + self.HIYUKI:
            roster.set_owned(name)
        entries = [AxisEntry(members=tuple(sorted(team)), source=SOURCE_WORKSHOP, kind=KIND_WHEELCHAIR, name='Pack',
                             description='一条测试用的轴, 说明写得够长') for team in (self.HSIN, self.HIYUKI)]
        self.saved = []
        def read_record(frame, floor, names, _library):
            return tuple(name for name in task.records.get((frame, floor), ()) if name in names)

        with mock.patch.multiple('src.task.TowerTask', load_roster=lambda: roster, build_catalog=lambda: entries,
                                 load_effects=lambda: dict(cached or {}), read_record_team=read_record,
                                 save_effects=lambda effects, refresh: self.saved.append((effects, refresh))), \
                mock.patch.multiple('src.endgame.planner', generic_entries=lambda _roster: [],
                                    fill_teams=lambda *_args, **_kwargs: []):  # 只看这两支现成的队怎么排
            jobs = task.prepare_auto(dict(OPTIONS_DEFAULT, mode_options={MODE_TOWER: {'style': STYLE_AUTO}}))
        return {(job.tower, job.floor): job.pick.entry.members for job in jobs}

    def test_unfinished_floors(self):
        effects = {(TOWER_MIDDLE, 3): self.ICE, (TOWER_MIDDLE, 4): self.ICE, (TOWER_LEFT, 4): self.THUNDER}
        task = FakeTower({TOWER_LEFT: (3, 3, 3, 0), TOWER_MIDDLE: (3, 3, 2, 0)}, effects)
        self.assertEqual(self.prepare(task), {(TOWER_LEFT, 4): self.HIYUKI, (TOWER_MIDDLE, 3): self.HSIN,
                                              (TOWER_MIDDLE, 4): self.HSIN})
        self.assertEqual(task.calls, ['进left', '读left4', '进middle', '读middle3', '读middle4',
                                      '进left', '编队页left4', '读疲劳(扣4)'])  # 回音之塔 12/12: 不进
        self.assertEqual(set(self.saved[-1][0]), {effect_slot(*key) for key in effects})
        self.assertTrue(any('残响之塔 4 层 印记 0/3, 怪: 导电' in line for line in task.lines), task.lines)
        self.assertTrue(any('不逆抗性' in line for line in task.lines), task.lines)

    def test_read_floors_are_kept(self):
        cached = {effect_slot(TOWER_MIDDLE, 4): self.ICE}
        task = FakeTower({TOWER_MIDDLE: (3, 3, 3, 1)})
        self.assertEqual(self.prepare(task, cached), {(TOWER_MIDDLE, 4): self.HSIN})
        self.assertEqual(task.calls, ['进middle', '进middle', '编队页middle4', '读疲劳(扣5)'])
        self.assertEqual(self.saved, [])

    def test_fatigue_decides(self):
        effects = {effect_slot(TOWER_MIDDLE, 4): FloorEffect(enemies=(Enemy('怪', Elements.WIND, 100),))}
        task = FakeTower({TOWER_MIDDLE: (3, 3, 3, 0)}, fatigue=dict.fromkeys(self.HSIN, 0))
        self.assertEqual(self.prepare(task, effects), {(TOWER_MIDDLE, 4): self.HIYUKI})
        task = FakeTower({TOWER_MIDDLE: (3, 3, 3, 0)}, fatigue=dict.fromkeys(self.HSIN + self.HIYUKI, 4))
        self.assertEqual(self.prepare(task, effects), {})
        self.assertTrue(any('没排上队' in line for line in task.lines), task.lines)

    def test_record_team_again(self):
        """没拿满的层就是心锁莉打的: 他们疲劳用光了也能重打这层(不再扣), 别的层轮不到。"""
        effects = {effect_slot(TOWER_MIDDLE, floor): self.ICE for floor in (3, 4)}
        task = FakeTower({TOWER_MIDDLE: (3, 3, 3, 2)}, fatigue=dict.fromkeys(self.HSIN, 0),
                         records={(TOWER_MIDDLE, 4): self.HSIN})
        self.assertEqual(self.prepare(task, effects), {(TOWER_MIDDLE, 4): self.HSIN})
        self.assertTrue(any('深境之塔 4 层 现在的记录是' in line and '重打不再扣疲劳' in line for line in task.lines), task.lines)
        self.assertEqual(task.list_frames, {})  # 认完就放掉
        task = FakeTower({TOWER_MIDDLE: (3, 3, 2, 3)}, fatigue=dict.fromkeys(self.HSIN, 0),
                         records={(TOWER_MIDDLE, 4): self.HSIN})
        self.assertEqual(self.prepare(task, effects), {(TOWER_MIDDLE, 3): self.HIYUKI})

    def test_full_floors_only_when_asked(self):
        self.assertEqual(self.prepare(FakeTower({})), {})
        task = FakeTower({}, **{TowerTask.CONFIG_FULL: True})
        jobs = self.prepare(task)  # 复写的 1~3 层(默认选项)不重打
        self.assertEqual(sorted({call for call in task.calls if call.startswith('读') and '疲劳' not in call}),
                         ['读left4', '读middle1', '读middle2', '读middle3', '读middle4', '读right4'])
        self.assertLessEqual(set(jobs), {(TOWER_LEFT, 4), (TOWER_RIGHT, 4),
                                         *((TOWER_MIDDLE, floor) for floor in (1, 2, 3, 4))})
        task = FakeTower({TOWER_MIDDLE: (0, 0, 0, 0)}, **{TowerTask.CONFIG_ONLY: '深境2'})
        self.assertEqual(set(self.prepare(task)), {(TOWER_MIDDLE, 2)})
        self.assertNotIn('读middle1', task.calls)

    def test_goes_on_when_something_cannot_be_read(self):
        task = FakeTower({TOWER_MIDDLE: (3, 3, 3, 0)}, no_formation='进不了编队页')
        self.assertEqual(set(self.prepare(task)), {(TOWER_MIDDLE, 4)})  # 没读到疲劳: 当都是满的
        self.assertTrue(any('当每人都是满的' in line for line in task.lines), task.lines)
        task = FakeTower({TOWER_MIDDLE: (3, 3, 3, 0)})
        task.go_to_tower_select = mock.Mock(side_effect=RuntimeError('走不到深境区选塔页'))
        jobs = self.prepare(task)  # 一样都没读到: 照复写的选项排, 打的时候满印记的会跳过
        self.assertGreater(len(jobs), 1)
        self.assertTrue(any('没读全' in line for line in task.lines), task.lines)


class ReadListTest(unittest.TestCase):
    """编队页角色列表从头翻到尾读疲劳、等级、漂泊者的形态。"""

    def read(self, pages, owned, to_end=True, form=Elements.WIND):
        """pages = [[(类名, 卡上的疲劳 或 '不足' 或 None, 等级), …], …]; 认不出的卡类名写 ''。"""
        cards = [[SimpleNamespace(name=name, insufficient=value == '不足', selected=False, card_left=142, card_top=index,
                                  value=value, level=level) for index, (name, value, level) in enumerate(page)]
                 for page in pages]
        self.page, self.lines = 0, []
        current = lambda top: cards[self.page][int(top)]  # noqa: E731

        def page_down(_frame):
            self.page += 1
            return self.page < len(cards)

        def bar(_frame):
            return (272, 1239) if to_end and self.page == len(cards) - 1 else (272, 700)

        task = SimpleNamespace(
            heads=SimpleNamespace(all_names=lambda: []), width=2560, card_check=None, list_layout=TOWER_LIST,
            scrollbar_span=LIST_SCROLLBAR_SPAN, scroll_list_to_top=lambda: None, next_frame=lambda: None, list_bar=bar,
            page_list_down=page_down, read_fatigue=lambda frame, x, top, cost: current(top).value,
            read_level=lambda frame, x, top: current(top).level, log_info=self.lines.append,
            target_element=lambda name: Elements.FIRE)
        with mock.patch.multiple('src.task.TowerTask', scan_cards=lambda *args: cards[self.page],
                                 card_element=lambda frame, card: form if card.name == ROVER else Elements.FIRE):
            return TowerTask.read_list(task, 4, SimpleNamespace(owned_classes=lambda: set(owned)))

    def test_reads_everyone(self):
        fatigue, form = self.read([[('Hsin', 10, 90), ('Aemeath', 2, 90), (ROVER, 10, 90)],
                                   [(ROVER, 10, 90), ('Sanhua', 4, 70), ('Lupa', '不足', 90), ('Yinlin', None, 90)]],
                                  ['Hsin', 'Aemeath', ROVER, 'Sanhua', 'Lupa', 'Yinlin', 'Changli'])
        self.assertEqual(fatigue, {'Hsin': 10, 'Aemeath': 2, ROVER: 10, 'Sanhua': 0, 'Lupa': 0, 'Changli': 0})
        self.assertEqual(form, Elements.WIND)
        text = '\n'.join(self.lines)
        self.assertIn('疲劳不满的: 爱弥斯 2, 长离 0, 露帕 0; 满的 2 人', text)  # 没练的单独列
        self.assertIn('没练的(低于 80 级)不上场: 散华 70', text)
        self.assertIn('疲劳没读出来, 当是满的: 吟霖', text)

    def test_unknown_skin_is_not_settled(self):
        # 有张认不出的热熔卡(新皮肤): 没看到的热熔角色不下结论
        fatigue, _form = self.read([[('Hsin', 10, 90), ('', None, None)]], ['Hsin', 'Changli'])
        self.assertEqual(fatigue, {'Hsin': 10})

    def test_not_to_the_end(self):
        fatigue, _form = self.read([[('Hsin', 10, 90)]], ['Hsin', 'Changli'], to_end=False)
        self.assertEqual(fatigue, {'Hsin': 10})
        self.assertTrue(any('没翻到底' in line for line in self.lines))


class FloorMarksTest(unittest.TestCase):
    def test_marks_and_skip(self):
        frame = np.zeros((1440, 2560, 3), np.uint8)
        want = {1: 3, 2: 2, 3: 0, 4: 3}
        for floor, count in want.items():
            for x in MARK_XS[:count]:
                cv2.circle(frame, (int(x * 2560), int(FLOOR_ROW_YS[floor] * 1440)), 14, (235, 235, 235), -1)
        task = SimpleNamespace(next_frame=lambda: frame)
        self.assertEqual(TowerTask.floor_marks(task), want)

        def run(full, reason):
            calls = []
            task = SimpleNamespace(config={TowerTask.CONFIG_FULL: full}, CONFIG_FULL=TowerTask.CONFIG_FULL,
                                   enter_formation=lambda tower, floor, skip_full: calls.append(skip_full) or reason,
                                   record=lambda job, status, reason='': calls.append((status, reason)))
            return TowerTask.open_formation(task, SimpleNamespace(tower=TOWER_MIDDLE, floor=1)), calls

        self.assertEqual(run(False, FULL_MARKS), (False, [True, ('跳过', FULL_MARKS)]))
        self.assertEqual(run(True, '进不了编队页'), (False, [False, ('失败', '进不了编队页')]))
        self.assertEqual(run(False, ''), (True, [True]))


class FakeFormation:
    """假的编队页: 角色列表几页卡(每张卡背后是谁)和右下预览三个位。
    点卡和游戏一样: 不在队里就补进最前面的空位, 在队里就拿掉。"""
    width = 2560
    list_layout = TowerTask.list_layout
    preview_centers = TowerTask.preview_centers
    card_check = TowerTask.card_check
    set_formation = TowerTask.set_formation
    locate_card = TowerTask.locate_card
    target_element = TowerTask.target_element
    probe_unknown_cards = TowerTask.probe_unknown_cards
    probe_card = TowerTask.probe_card

    def __init__(self, pages, team=(None, None, None), margins=None, sticky=()):
        self.pages = pages  # [[(卡左上角 x, 卡顶 y, 背后是谁; None = 点了没反应)]]
        self.page = 0
        self.team = list(team)
        self.margins = margins or {}  # 预览认这个人时和第二名差多少(默认 0.4)
        self.sticky = set(sticky)  # 点进来就拿不掉的人(造「没还原」)
        self.clicks = []
        self.learned = []
        self.elements = []
        self.targets = []
        self.heads = SimpleNamespace(learn=self.learn, all_names=lambda: ['Hsin', 'Lily', 'Suoming', 'Verina'],
                                     has=lambda name: True)

    def learn(self, name, crop):
        self.learned.append((name, crop))
        return True

    def log_info(self, message):
        pass

    def next_frame(self):
        return self.page

    def scroll_list_to_top(self):
        self.page = 0

    def page_list_down(self, frame):
        if self.page >= len(self.pages) - 1:
            return False
        self.page += 1
        return True

    def who(self, left, top):
        return next(who for x, y, who in self.pages[self.page] if (x, y) == (left, top))

    def click(self, x, y, after_sleep=0):
        left, top = x - 90, y - 90
        self.clicks.append((self.page, left))
        who = self.who(left, top)
        if who is None:
            return
        if who in self.team:
            if who not in self.sticky:
                self.team[self.team.index(who)] = None
        elif None in self.team:
            self.team[self.team.index(None)] = who

    def unknown(self, frame, names, library, element=None, insufficient=None, layout=None, target=None):
        self.elements.append(element)
        self.targets.append(target)
        return [Recognized('?', 0.5, x=left + 90, y=top + 90, card_left=left, card_top=top)
                for left, top, _who in self.pages[frame]]

    def preview(self, frame, names, library, centers=None):
        return [None if name is None else Recognized(name, 0.9, runner_up_score=0.9 - self.margins.get(name, 0.4))
                for name in self.team]

    def selected(self, frame, column_x, top, layout=None):
        who = self.who(column_x, top)
        return who is not None and who in self.team

    def patched(self):
        return mock.patch.multiple(
            'src.task.TowerTask', unknown_cards=self.unknown, read_preview=self.preview, is_selected_card=self.selected,
            card_crop=lambda frame, card, layout=None: f'{frame}:{card.card_left:.0f}',
            list_signature=lambda frame, layout=None: frame, same_list=lambda before, after: before == after)


class FakeModePanel:
    """「共鸣模态临时切换」面板(12-16 实机): 卡上写着现在的模态, 点左右哪个图标都是换成另一个。"""
    ref_box = TowerTask.ref_box
    set_modes = TowerTask.set_modes
    switch_modes = TowerTask.switch_modes
    switch_mode = TowerTask.switch_mode
    read_mode = TowerTask.read_mode
    modes_not_set = TowerTask.modes_not_set

    def __init__(self, shown, opens=True, unread=(), stuck=False, pages=()):
        self.shown = dict(shown)  # 号位 -> [另一个, 现在的]
        self.opens, self.stuck = opens, stuck
        self.unread = list(unread)  # 第几次读字读不出来
        self.pages = list(pages)  # 关面板以后看到的画面(没给的就是编队页)
        self.reads = 0
        self.clicks, self.keys, self.logs = [], [], []

    def next_frame(self):
        return np.zeros((1440, 2560, 3), np.uint8)

    def ocr(self, *box, frame=None, name=None):
        slot = next(slot for slot in range(3) if box == self.ref_box(mode_label_box(slot)))
        self.reads += 1
        if slot not in self.shown or self.reads in self.unread:
            return []
        return [SimpleNamespace(name=f'共鸣模态·{self.shown[slot][1]}', x=0, y=0)]

    def wait_ocr(self, *box, **kwargs):
        return [SimpleNamespace(name='共鸣模态临时切换', x=0, y=0)] if self.opens else []

    def click_ref(self, x, y, after_sleep=0):
        self.clicks.append((x, y))
        if not self.stuck:
            for slot, modes in self.shown.items():
                if (x, y) in (mode_icon_point(slot, 0), mode_icon_point(slot, 1)):
                    modes.reverse()

    def send_key(self, key, after_sleep=0):
        self.keys.append(key)

    def sleep(self, seconds):
        pass

    def read_page(self):
        return Page(self.pages.pop(0) if self.pages else PAGE_FORMATION)

    def log_info(self, message):
        self.logs.append(message)


class SwitchModesTest(unittest.TestCase):
    """切模态: 用哪个照轴写的、没写的按队友定; 已经对了不点(再点会翻过去), 看不出来不乱点。"""

    @staticmethod
    def job(order, char_modes=None):
        return SimpleNamespace(order=order, pick=pick(TOWER_MIDDLE, 1, order, char_modes=char_modes))

    def test_already_right_is_not_clicked(self):
        panel = FakeModePanel({2: ['电磁', '同奏']})
        self.assertEqual(panel.set_modes(self.job(('Lily', 'Suoming', 'Hsin'))), (True, ''))
        self.assertEqual((panel.clicks, panel.keys), ([MODE_BUTTON], ['esc']))
        self.assertEqual(panel.logs, ['心用同奏模态(锁暝能获得同奏, 心才响应得了)'])

    def test_switches_every_dual_member(self):
        panel = FakeModePanel({1: ['聚爆', '集谐'], 2: ['聚爆', '震谐']})
        self.assertEqual(panel.set_modes(self.job(('Chisa', 'Denia', 'Aemeath'))), (True, ''))
        self.assertEqual([modes[1] for modes in panel.shown.values()], ['聚爆', '聚爆'])
        self.assertEqual(panel.clicks, [MODE_BUTTON, mode_icon_point(1, 0), mode_icon_point(2, 1)])
        panel = FakeModePanel({2: ['电磁', '同奏']})  # 轴写明的照写的
        self.assertEqual(panel.set_modes(self.job(('Lily', 'Suoming', 'Hsin'), {'Hsin': '电磁'})), (True, ''))
        self.assertEqual((panel.shown[2][1], panel.logs), ('电磁', ['心用电磁模态(轴里写的)']))

    def test_unread_label_is_read_again_not_clicked(self):
        panel = FakeModePanel({2: ['电磁', '同奏']}, unread=(1, 2))
        self.assertEqual(panel.set_modes(self.job(('Lily', 'Suoming', 'Hsin'))), (True, ''))
        self.assertEqual((panel.reads, panel.clicks), (3, [MODE_BUTTON]))

    def test_side_tells_when_the_label_does_not(self):
        panel = FakeModePanel({2: ['电磁', '同奏']}, unread=range(1, 9))
        for side, mode in ((0, '同奏'), (1, '电磁'), (None, None)):
            with mock.patch('src.task.TowerTask.mode_selected_side', return_value=side):
                self.assertEqual(panel.read_mode(2, 'Hsin'), mode)

    def test_not_switched(self):
        """切不到: 轴写明的算没成(手法是照那个模态写的); 按队友定的提一句接着打。"""
        order = ('Lily', 'Suoming', 'Hsin')
        for char_modes, ok in (({'Hsin': '电磁'}, False), (None, True)):
            mode = '电磁' if char_modes else '同奏'
            panel = FakeModePanel({2: ['电磁', '电磁'] if mode == '同奏' else ['同奏', '同奏']}, stuck=True)
            self.assertEqual(panel.set_modes(self.job(order, char_modes)), (ok, '' if ok else '心没切到电磁模态'))
            self.assertEqual((len(panel.clicks), panel.keys), (4, ['esc']))  # ✦ + 点三次
            panel = FakeModePanel({}, opens=False)
            self.assertEqual(panel.set_modes(self.job(order, char_modes)),
                             (ok, '' if ok else '没打开共鸣模态切换面板'))
            self.assertEqual(panel.logs, ['没打开共鸣模态切换面板, 照游戏里现在的模态打'] if ok else [])

    def test_panel_is_closed(self):
        job = self.job(('Lily', 'Suoming', 'Hsin'))
        panel = FakeModePanel({2: ['电磁', '同奏']}, pages=(PAGE_UNKNOWN,))  # 一下 esc 没关掉: 再按一下
        self.assertEqual((panel.set_modes(job), panel.keys), ((True, ''), ['esc', 'esc']))
        panel = FakeModePanel({}, opens=False, pages=(PAGE_UNKNOWN,))  # 其实开着, 标题没认出来: 关掉再往下走
        self.assertEqual((panel.set_modes(job), panel.keys), ((True, ''), ['esc']))
        panel = FakeModePanel({}, opens=False)  # 真没开: 还在编队页, 不按 esc
        self.assertEqual((panel.set_modes(job), panel.keys), ((True, ''), []))

    def test_teams_without_dual_members(self):
        panel = FakeModePanel({})
        for order in (('Sanhua', 'Suoming', 'Verina'), ('Baizhi', 'Augusta', 'Aemeath')):  # 没有 / 定不下来
            self.assertEqual(panel.set_modes(self.job(order)), (True, ''))
        self.assertEqual(panel.clicks, [])


class ProbeUnknownCardsTest(unittest.TestCase):
    """穿着素材里没有的新皮肤: 列表里认不出, 把认不出的同元素卡挨个点一下, 看预览(一直是默认头像)进来的是谁。"""

    def test_miss_then_hit_and_learn(self):
        game = FakeFormation([[(142, 522, 'Verina'), (354, 522, 'Hsin')]])
        with game.patched():
            self.assertTrue(game.probe_unknown_cards('Hsin', (None, None, None), []))
        self.assertEqual(game.team, ['Hsin', None, None])
        self.assertEqual(game.clicks, [(0, 142), (0, 142), (0, 354)])  # 维里奈点进来又拿掉
        self.assertEqual(game.learned, [('Verina', '0:142'), ('Hsin', '0:354')])
        self.assertEqual(game.elements, [char_info('Hsin').element])
        self.assertEqual(game.targets, ['Hsin'])  # 告诉 unknown_cards 在找谁: 像他的卡不跳过

    def test_skips_dead_cards_and_pages_down(self):
        game = FakeFormation([[(142, 522, None), (354, 522, 'Lily')], [(566, 776, 'Hsin')]],
                             team=(None, None, 'Suoming'), margins={'Lily': 0.1})
        with game.patched():
            self.assertTrue(game.probe_unknown_cards('Hsin', (None, None, 'Suoming'), []))
        self.assertEqual(game.team, ['Hsin', None, 'Suoming'])
        self.assertEqual(game.clicks, [(0, 142), (0, 354), (0, 354), (1, 566)])
        self.assertEqual(game.learned, [('Hsin', '1:566')])  # 预览认莉莉不够准(只差 0.1), 不记

    def test_gives_up(self):
        # 点进来的人拿不掉: 不再往下点, 交回 set_formation 重读预览
        game = FakeFormation([[(142, 522, 'Verina'), (354, 522, 'Hsin')]], sticky={'Verina'})
        with game.patched():
            self.assertFalse(game.probe_unknown_cards('Hsin', (None, None, None), []))
        self.assertEqual(game.clicks, [(0, 142), (0, 142)])
        # 队满了: 没空位可试
        game = FakeFormation([[(142, 522, 'Hsin')]], team=('Lily', 'Suoming', 'Verina'))
        with game.patched():
            self.assertFalse(game.probe_unknown_cards('Hsin', ('Lily', 'Suoming', 'Verina'), []))
        self.assertEqual(game.clicks, [])
        # 最多点 PROBE_MAX 张
        game = FakeFormation([[(142, 522, 'Verina'), (354, 522, 'Lily'), (566, 522, 'Suoming')]])
        with game.patched(), mock.patch('src.task.TowerTask.PROBE_MAX', 2):
            self.assertFalse(game.probe_unknown_cards('Hsin', (None, None, None), []))
        self.assertEqual(len(game.clicks), 4)
        self.assertEqual(game.team, [None, None, None])

    def test_element_filter(self):
        self.assertEqual(TowerTask.target_element(None, ROVER, Elements.ELECTRIC), Elements.ELECTRIC)
        self.assertIsNone(TowerTask.target_element(None, ROVER))
        self.assertIsNotNone(TowerTask.target_element(None, 'Hsin'))
        self.assertEqual(TowerTask.target_element(None, 'Hsin'), char_info('Hsin').element)
        self.assertIsNone(TowerTask.target_element(None, 'NoSuchCharacter'))


class LocateCardTest(unittest.TestCase):
    def test_probe_fills_the_slot_then_done(self):
        game = FakeFormation([[(142, 522, 'Verina'), (354, 522, 'Hsin')]], team=(None, 'Lily', 'Suoming'))
        game.find_card_scrolling = lambda target, names: (None, None)
        with game.patched():
            self.assertEqual(game.set_formation(('Hsin', 'Lily', 'Suoming')), (True, ''))
        self.assertEqual(game.team, ['Hsin', 'Lily', 'Suoming'])

    def test_other_paths(self):
        current = ('Hsin', 'Lily', None)
        game = FakeFormation([[]], team=current)
        game.find_card_scrolling = lambda target, names: (None, None)
        # 要拿掉的人卡面认不出: 按号码牌找他那张金框卡
        game.find_selected_by_slot = lambda slot, current=None: (700, 800) if slot == 1 else None
        self.assertEqual(game.locate_card('Lily', True, current, []), (700, 800))
        self.assertIn('没找到', game.locate_card('Hsin', True, current, []))
        with game.patched():
            self.assertIn('没有这个角色', game.locate_card('Verina', False, current, []))
        game.find_card_scrolling = lambda target, names: (
            Recognized(target, 0.9, x=10, y=20, insufficient=True), None)
        self.assertIn('疲劳不够', game.locate_card('Verina', False, current, []))
        game.find_card_scrolling = lambda target, names: (Recognized(target, 0.9, x=10, y=20), None)
        self.assertEqual(game.locate_card('Verina', False, current, []), (10, 20))


class TowerScrollbarTest(unittest.TestCase):
    """深塔编队页右边的滚动条(12-08 原图量的): 细线 x 989~994、y 272~1239, 滑块 x 987~996, 和矩阵的不在一个地方。"""

    def frame(self, thumb=(599, 910), width=2560, interpolation=cv2.INTER_AREA):
        frame = np.full((1440, 2560, 3), 35, np.uint8)
        frame[:, 980:1004] = 108  # 滑块两边那条暗灰底(原图 106~108)
        cv2.rectangle(frame, (989, 272), (994, 1239), (226, 226, 226), -1)  # 细线
        if thumb is not None:
            cv2.rectangle(frame, (987, thumb[0]), (996, thumb[1]), (190, 190, 190), -1)
        if width != 2560:
            frame = cv2.resize(frame, (width, width * 9 // 16), interpolation=interpolation)
        return frame

    def test_thumb(self):
        def bar(frame):
            return TowerTask.list_bar(TowerTask, frame)
        self.assertEqual(bar(self.frame()), (599, 910))
        self.assertEqual(bar(self.frame((272, 584))), (272, 584))  # 列表顶
        self.assertEqual(bar(self.frame((927, 1239))), (927, 1239))  # 列表底
        self.assertIsNone(bar(self.frame(None)))  # 只有细线、没有滑块
        self.assertIsNone(list_scrollbar(self.frame()))  # 矩阵的位置上看不到
        top, bottom = bar(self.frame(width=1920))
        self.assertAlmostEqual(top, 599, delta=3)
        self.assertAlmostEqual(bottom, 910, delta=3)

    def test_small_windows(self):
        # 1080p 及更小: 细线、滑块的边落在半个像素上(最近邻缩的最糟), 细线不能当成滑块(以前整条轨道认成滑块, 翻不了页)
        def bar(frame):
            return TowerTask.list_bar(TowerTask, frame)
        for width in (1920, 1600, 1280):
            for interpolation in (cv2.INTER_AREA, cv2.INTER_LINEAR, cv2.INTER_NEAREST):
                with self.subTest(width=width, interpolation=interpolation):
                    top, bottom = bar(self.frame(width=width, interpolation=interpolation))
                    self.assertAlmostEqual(top, 599, delta=4)
                    self.assertAlmostEqual(bottom, 910, delta=4)
                    self.assertIsNone(bar(self.frame(None, width=width, interpolation=interpolation)))
                    top, bottom = bar(self.frame((927, 1239), width=width, interpolation=interpolation))
                    self.assertIsNone(scrollbar_page_down((top, bottom), LIST_SCROLLBAR_SPAN))  # 到底了还认得出

    def test_page_down(self):
        self.assertAlmostEqual(scrollbar_page_down((272, 584), LIST_SCROLLBAR_SPAN), 584 + 312 * 0.6)
        self.assertAlmostEqual(scrollbar_page_down((850, 1162), LIST_SCROLLBAR_SPAN), 1239)  # 不超过轨道底
        self.assertIsNone(scrollbar_page_down((927, 1239), LIST_SCROLLBAR_SPAN))  # 到底了


class ListPagingTest(unittest.TestCase):
    """角色列表翻页: 点滚动条最上头回到顶、点滑块下面一页页往下翻, 滑块到底/点了没动就停; 认不出滚动条才用滚轮。"""
    PAGES = [  # (这页有谁, 滑块上下沿)
        (['Changli', 'Mortefi'], (272, 584)),
        (['Mortefi', 'Verina'], (459, 771)),
        (['Verina', 'Carlotta'], (646, 958)),
        (['Carlotta', 'Zhezhi'], (927, 1239)),  # 到底了
    ]
    TOP = ('click', LIST_SCROLLBAR_X, LIST_SCROLLBAR_SPAN[0] + 1)

    def make(self, pages, start=0, click_moves=True):
        state = {'page': start}
        log = []

        def click_ref(x, y, after_sleep=0):
            log.append(('click', x, round(y)))
            bar = pages[state['page']][1]
            if not click_moves or bar is None:
                return
            if y <= LIST_SCROLLBAR_SPAN[0] + 2:
                state['page'] = 0
            elif y > bar[1]:
                state['page'] = min(len(pages) - 1, state['page'] + 1)

        def wheel_list(notches, settle=0.6):
            log.append(('wheel', notches))
            state['page'] = 0 if notches > 0 else min(len(pages) - 1, state['page'] + 1)

        task = SimpleNamespace(width=2560, heads=None, next_frame=lambda: state['page'], click_ref=click_ref,
                               wheel_list=wheel_list, **{name: getattr(TowerTask, name) for name in (
                                   'list_layout', 'scrollbar_x', 'scrollbar_thumb_xs', 'scrollbar_track_xs',
                                   'scrollbar_span', 'card_check')})
        task.list_bar = lambda frame: TowerTask.list_bar(task, frame)
        task.scroll_list_to_top = lambda: TowerTask.scroll_list_to_top(task)
        task.page_list_down = lambda frame: TowerTask.page_list_down(task, frame)
        return task, state, log

    def patched(self, pages):
        def find(frame, target, names, heads, insufficient=None, layout=None):
            return Recognized(target, 0.9, x=500, y=600) if target in pages[frame][0] else None

        def scrollbar(frame, thumb_xs, span, track_xs):
            self.assertEqual((thumb_xs, span, track_xs),
                             (LIST_SCROLLBAR_THUMB_XS, LIST_SCROLLBAR_SPAN, LIST_SCROLLBAR_TRACK_XS))  # 深塔自己的位置
            return pages[frame][1]
        return mock.patch.multiple('src.task.TowerTask', find_card=find, list_scrollbar=scrollbar,
                                   list_signature=lambda frame, layout=None: frame,
                                   same_list=lambda before, after: before == after)

    def find(self, target, pages=None, **kwargs):
        pages = pages or self.PAGES
        task, state, log = self.make(pages, **kwargs)
        with self.patched(pages):
            hit, frame = TowerTask.find_card_scrolling(task, target, [])
        return (hit.name if hit else None), frame, log

    def test_card_far_down(self):
        name, frame, log = self.find('Zhezhi', start=2)
        self.assertEqual((name, frame), ('Zhezhi', 3))
        page = 312 * 0.6
        self.assertEqual(log, [self.TOP, ('click', LIST_SCROLLBAR_X, round(584 + page)),
                               ('click', LIST_SCROLLBAR_X, round(771 + page)),
                               ('click', LIST_SCROLLBAR_X, round(958 + page))])

    def test_on_screen_and_missing(self):
        self.assertEqual(self.find('Verina', start=2), ('Verina', 2, []))  # 这屏就有: 不翻
        name, frame, log = self.find('Jinhsi', start=3)  # 没有这个人: 回到顶翻到滑块到底为止
        self.assertEqual((name, frame), (None, 3))
        self.assertEqual([item[0] for item in log], ['click'] * 4)

    def test_click_does_nothing(self):
        # 点了滚动条没反应: 回到顶退回滚轮, 往下翻点了滑块没动就停
        name, frame, log = self.find('Zhezhi', start=2, click_moves=False)
        self.assertEqual((name, frame), (None, 0))
        self.assertEqual(log, [self.TOP, ('wheel', 30), ('wheel', 30), ('click', LIST_SCROLLBAR_X, round(584 + 312 * 0.6))])

    def test_no_scrollbar_uses_wheel(self):
        pages = [(['Changli'], None), (['Verina'], None), (['Zhezhi'], None)]
        name, frame, log = self.find('Zhezhi', pages, start=1)
        self.assertEqual((name, frame), ('Zhezhi', 2))
        self.assertEqual(log, [('wheel', 30), ('wheel', 30), ('wheel', -15), ('wheel', -15)])

    def test_badge_search_pages_down(self):
        # 按号码牌找金框卡(穿着认不出的皮肤): 先看这屏, 再回到顶一页页往下翻
        pages = [([], (272, 584)), ([], (459, 771)), (['badge'], (646, 958))]
        task, state, log = self.make(pages, start=1)
        task.read_badge = lambda frame, column_x, top: 2
        with self.patched(pages), mock.patch.multiple(
                'src.task.TowerTask', selected_cards=lambda frame: [(778, 280)] if pages[frame][0] else [],
                card_click_point=lambda frame, column_x, top: (frame, column_x, top)):
            self.assertEqual(TowerTask.find_selected_by_slot(task, 1), (2, 778, 280))
        self.assertEqual(log, [self.TOP, ('click', LIST_SCROLLBAR_X, 771), ('click', LIST_SCROLLBAR_X, 958)])

    def test_read_badge_upscales(self):
        # 号码牌那一小块放大到 2560 下的三倍、四周垫黑边再读(1080p 下整块读常漏掉细的「1」)
        for width, answer, expected in ((2560, ' 1 ', 1), (1920, '3', 3), (1920, '12', None), (1920, None, None)):
            seen = []

            def ocr(*box, frame=None, match=None, name=None):
                seen.append(frame.shape[:2])
                return [] if answer is None or not match.match(answer) else [SimpleNamespace(name=answer)]
            task = SimpleNamespace(width=width, ocr=ocr)
            frame = np.zeros((width * 9 // 16, width, 3), np.uint8)
            with self.subTest(width=width, answer=answer):
                self.assertEqual(TowerTask.read_badge(task, frame, 354, 522), expected)
                self.assertEqual(seen, [(52 * 3 + 60, 56 * 3 + 60)])  # 号码牌 56x52(2560 下)


if __name__ == '__main__':
    unittest.main()
