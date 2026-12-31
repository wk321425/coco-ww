"""自动海墟(和深塔共用的)任务里不碰游戏也能测的几段: 切不上的人这一局不再切, 第一层先看这期的金色, 漂泊者形态,
按 F 没开起来, 结算页的分读稳, 进层以后重排只记变了的那半。

在 coco-ww 根目录跑:  python\\python.exe -X utf8 -m unittest tests.test_wastes_task
"""
import json
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.char.BaseChar import Elements, SwitchPriority  # noqa: E402
from src.endgame import wastes_run as run  # noqa: E402
from src.endgame import wastes_tokens as tokens  # noqa: E402
from src.endgame.planner import WASTES_ENDLESS, WASTES_LOWER, WASTES_UPPER, PlanOptions  # noqa: E402
from src.task.BaseCombatTask import CharDeadException, NotInCombatException  # noqa: E402
from src.task.TowerTask import TowerTask  # noqa: E402
from src.endgame.tower_run import PAGE_WORLD, Page  # noqa: E402
from src.task.WastesTask import WastesTask, exit_button, merge_cards  # noqa: E402
from src.task.arena_common import FAILED_SWITCH, StartCheck  # noqa: E402

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'wastes_pages_2560x1440.json')
with open(DATA, encoding='utf-8') as f:
    PAGES = json.load(f)


def rows(name):
    return [run.Text(x, y, text) for text, x, y in PAGES[name]]


def bind(task, cls, *names):
    """把 cls 的方法挂到假的 task 上(SimpleNamespace)。"""
    for name in names:
        setattr(task, name, getattr(cls, name).__get__(task))
    return task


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
    """框架切人 10 秒没切上 / 看到复苏道具框: 那个人多半倒了(海墟、深塔里不会复活), 这一局不再切他。"""

    def make(self, cls):
        task = object.__new__(cls)
        task.chars = [FakeChar(0, 'healer'), FakeChar(1, 'sub'), FakeChar(2, 'main')]
        task.logs = []
        task.log_info = task.logs.append
        task.reset_fallen()
        return task

    def test_failed_switch(self):
        for cls in (WastesTask, TowerTask):
            task = self.make(cls)
            current = task.chars[0]
            self.assertIs(task._choose_switch_target(current, True), task.chars[2])  # 有入场技: 先主C
            self.assertIsNone(task.note_fallen(NotInCombatException('combat check not in combat')))
            self.assertIs(task.note_fallen(NotInCombatException(FAILED_SWITCH)), task.chars[2])
            self.assertEqual((task.fallen, task.logs), ({2}, ['切不到相里要(多半倒了), 这一局不再切他']))
            self.assertIsNone(task.note_fallen(NotInCombatException(FAILED_SWITCH)))  # 记过了不再说
            self.assertIs(task._choose_switch_target(current, True), task.chars[1])
            self.assertIs(task.note_fallen(CharDeadException('dead'), dead=True), task.chars[1])  # 复苏道具框
            self.assertIs(task._choose_switch_target(current, True), current)  # 没人能切: 留在场上
            task.reset_fallen()  # 下一局 / 换了一队
            self.assertIs(task._choose_switch_target(current, True), task.chars[2])

    def test_old_target_is_not_blamed(self):
        task = self.make(WastesTask)
        task.switch_target = (task.chars[2], 0.0)  # 很久以前挑的
        self.assertIsNone(task.note_fallen(NotInCombatException(FAILED_SWITCH)))
        self.assertEqual(task.fallen, set())


class GoldCheckTest(unittest.TestCase):
    """第一层编队以前打开信物一览看这期的金色: 对不上就挨个点开读名字和说明, 存起来再排。"""

    COUNTS = {'gold': (2, 1, 2), 'purple': (99, 1, 1, 0, 2, 1)}  # 12-09 实机: 金 2/1/2, 紫 ∞(没解锁)/1/1/0/2/1

    def make(self, known):
        calls = []
        picker = run.parse_picker(rows('picker_top'))
        task = SimpleNamespace(
            name='自动海墟', tokens=tokens.catalog(known), gold_checked=False, gold_learned=False, map_refresh=None,
            options=PlanOptions(wastes_gold=known), info_set=lambda *args: None, log_info=calls.append,
            open_picker=lambda half: calls.append(('打开', half)) or (picker, None),
            show_gold_row=lambda item: (item, None), send_key=lambda key, after_sleep=0: calls.append(key),
            wait_kind=lambda kinds, time_out=0: run.PAGE_DETAIL, read_page=lambda: SimpleNamespace(kind=run.PAGE_DETAIL),
            learn_gold=lambda item: calls.append('读金色'), next_frame=lambda: None,
            read_texts=lambda frame: rows('picker_top'),
            read_count=lambda cell, frame: (self.COUNTS.get(cell.tier) or ())[cell.column])
        bind(task, WastesTask, 'check_gold', 'read_uses')
        return task, calls

    def test_reads_when_stale(self):
        task, calls = self.make(())
        task.check_gold()
        self.assertEqual([call for call in calls if not str(call).startswith('这期信物还剩')],
                         [('打开', 'upper'), '读金色', 'esc'])
        self.assertTrue(task.gold_checked)
        task, calls = self.make(tokens.GOLD_DEFAULT)  # 记着的就是这期的: 看一眼就关
        task.check_gold()
        self.assertEqual([call for call in calls if not str(call).startswith('这期信物还剩')], [('打开', 'upper'), 'esc'])

    def test_reads_uses_left(self):
        """看金色时顺便读金色、紫色这期还剩几次(每格放大单读), 排配队按这个算; 不限次的(眷属)、蓝绿不记。"""
        task, _calls = self.make(tokens.GOLD_DEFAULT)
        task.check_gold()
        gold = [token.name for token in task.tokens if token.tier == tokens.GOLD]
        self.assertEqual(task.options.wastes_uses, {
            gold[0]: 2, gold[1]: 1, gold[2]: 2, '狂欢者—船长印章': 1, '镌刻者—长夜孤灯': 1, '希冀者—长夜孤灯': 0,
            '编造者—长夜孤灯': 2, '慰藉者—长夜孤灯': 1})

    def test_learn_reads_title_and_description(self):
        pages = iter([
            [run.Text(1960, 220, '那熔铸万象的熔炉'), run.Text(1812, 282, '信物'),
             run.Text(1964, 614, '热熔伤害最终提升40%'), run.Text(2044, 728, '该信物在冥歌海墟中最多使用2次'),
             run.Text(2100, 823, '故事')],
            [run.Text(1960, 220, '那灵感涌现的巧技'), run.Text(1964, 614, '读错的说明')],  # 内置里有的: 用内置的原文
            [run.Text(1960, 220, '那熔铸万象的熔炉')],  # 没点中(还是上一个): 不记
        ])
        saved, logs = [], []
        task = SimpleNamespace(tokens=tokens.catalog(), gold_learned=False, map_refresh=None, options=PlanOptions(),
                               click_ref=lambda *args, **kwargs: None, next_frame=lambda: None,
                               read_texts=lambda frame: next(pages), log_info=logs.append)
        bind(task, WastesTask, 'learn_gold')
        with mock.patch('src.task.WastesTask.save_gold', side_effect=lambda gold, refresh: saved.append(gold)):
            task.learn_gold(run.parse_picker(rows('picker_top')))
        expected = [('那熔铸万象的熔炉', '热熔伤害最终提升40%'), ('那灵感涌现的巧技', tokens.GOLD_DEFAULT[1][1]), ('', '')]
        self.assertEqual((saved, task.options.wastes_gold, task.gold_learned), ([expected], tuple(expected), True))
        self.assertEqual([token.name for token in task.tokens[:3]], ['那熔铸万象的熔炉', '那灵感涌现的巧技', '黄金信物3'])
        self.assertEqual(task.tokens[0].element, Elements.FIRE)


class ModePanelTest(unittest.TestCase):
    """「共鸣模态临时切换」面板的标题比左上角标题那块低(12-20 实机: 认不出, 面板一直开着挡住信物格, 9 层失败);
    放大镜开的「怪物详情」标题也在那一块。"""

    def make(self, title_rows, panel_title):
        panel = [SimpleNamespace(name=panel_title, x=250, y=166)] if panel_title else []
        task = SimpleNamespace(next_frame=lambda: None, in_team_and_world=lambda: False,
                               ref_box=lambda box: TowerTask.ref_box(None, box),
                               ocr=lambda *args, name='', match=None: (
                                   panel if name == 'wastes_panel_title' else title_rows if name == 'wastes_title' else []))
        return bind(task, WastesTask, 'read_page', 'panel_title')

    def test_read_page(self):
        detail = [SimpleNamespace(name='海域详情', x=200, y=88)]
        self.assertEqual(self.make([], '共鸣模态临时切换').read_page().kind, run.PAGE_MODES)
        self.assertEqual(self.make(detail, '共鸣模态临时切换').read_page().kind, run.PAGE_MODES)  # 后面糊着的海域详情
        self.assertEqual(self.make(detail, '').read_page().kind, run.PAGE_DETAIL)
        self.assertEqual(self.make([], '怪物详情').read_page().kind, run.PAGE_MONSTERS)
        self.assertEqual(self.make(detail, '怪物详情').read_page().kind, run.PAGE_MONSTERS)

    def run_modes(self, opened, pages):
        calls, pages = [], iter(pages)
        pick = SimpleNamespace(entry=SimpleNamespace(play_modes={'Aemeath': 'x'}), order=('Aemeath',))
        task = SimpleNamespace(
            click_ref=lambda *args, **kwargs: calls.append(('点', args)), send_key=lambda key, after_sleep=0: calls.append(key),
            wait_kind=lambda kinds, time_out=0: run.PAGE_MODES if opened else None,
            read_page=lambda: SimpleNamespace(kind=next(pages)),
            switch_modes=lambda entry, order, label='': calls.append('切模态') or (True, ''),
            modes_not_set=lambda entry, order, reason: calls.append(reason) or (True, ''))
        bind(task, WastesTask, 'set_modes_for')
        task.set_modes_for(WASTES_LOWER, pick)
        return [call if isinstance(call, str) else call[0] for call in calls]

    def test_panel_closed(self):
        self.assertEqual(self.run_modes(True, [run.PAGE_DETAIL]), ['点', '点', '切模态', 'esc'])
        self.assertEqual(self.run_modes(True, [run.PAGE_MODES]), ['点', '点', '切模态', 'esc', 'esc'])  # 一次没关上
        # 开着但没认出来: 也关掉
        self.assertEqual(self.run_modes(False, [run.PAGE_MODES, run.PAGE_DETAIL]),
                         ['点', '没打开共鸣模态切换面板', 'esc'])
        self.assertEqual(self.run_modes(False, [run.PAGE_DETAIL]), ['点', '没打开共鸣模态切换面板'])


class LookMonstersTest(unittest.TestCase):
    """无尽湍渊「怪物特性」写「无」: 点那行右头的放大镜开「怪物详情」, 两个页签都读, esc 关掉(12-21 用户)。"""
    FOUND = {WASTES_UPPER: (run.Monster('破霜猎手', Elements.ICE),), WASTES_LOWER: (run.Monster('矿岩熊蜂', Elements.HAVOC),)}

    def look(self, opened=True, switches=True, pages=(run.PAGE_DETAIL,), detail='detail_endless'):
        calls, logs, pages = [], [], iter(pages)
        tab = {'now': WASTES_UPPER}  # 点上半的放大镜: 开着上半场

        def click(*point, **_kwargs):
            calls.append(('点', point))
            for half, spot in run.MONSTER_TABS.items():
                if point == spot and switches:
                    tab['now'] = half
        task = SimpleNamespace(click_ref=click, send_key=lambda key, after_sleep=0: calls.append(key),
                               wait_kind=lambda kinds, time_out=0: run.PAGE_MONSTERS if opened else None,
                               read_page=lambda: SimpleNamespace(kind=next(pages)),
                               capture=lambda name: calls.append('截图'), log_info=logs.append,
                               next_frame=lambda: None, read_texts=lambda frame: [])
        bind(task, WastesTask, 'look_monsters')
        job = SimpleNamespace(level=WASTES_ENDLESS, label='无尽湍渊')
        with mock.patch('src.task.WastesTask.monster_tab', side_effect=lambda frame: tab['now']), \
                mock.patch('src.task.WastesTask.read_monsters',
                           side_effect=lambda texts, frame: self.FOUND[tab['now']]):
            found = task.look_monsters(job, run.parse_detail(rows(detail)))
        return found, calls, logs

    def test_reads_both_tabs(self):
        found, calls, logs = self.look()
        self.assertEqual(found, self.FOUND)
        self.assertEqual(calls, [('点', (2366, 336)), ('点', run.MONSTER_TABS[WASTES_LOWER]), 'esc'])
        self.assertEqual(logs, ['无尽湍渊 怪物详情: 上半 冷凝 1/1; 下半 湮灭 1/1'])

    def test_not_opened_or_not_switched(self):
        found, calls, logs = self.look(opened=False)
        self.assertEqual((found, calls), ({}, [('点', (2366, 336)), '截图']))
        self.assertIn('怪物详情没打开', logs[0])
        _found, calls, _logs = self.look(opened=False, pages=(run.PAGE_MONSTERS, run.PAGE_DETAIL))  # 慢了才开: 也关掉
        self.assertEqual(calls[-1], 'esc')
        found, calls, logs = self.look(switches=False)  # 切不到下半场: 只用上半的
        self.assertEqual(found, {WASTES_UPPER: self.FOUND[WASTES_UPPER]})
        self.assertEqual(calls.count(('点', run.MONSTER_TABS[WASTES_LOWER])), 2)
        self.assertEqual(logs, ['无尽湍渊 怪物详情: 上半 冷凝 1/1; 下半 没读到'])
        _found, calls, _logs = self.look(pages=(run.PAGE_MONSTERS,))  # esc 一次没关上
        self.assertEqual(calls[-2:], ['esc', 'esc'])

    def test_featured_resist_needs_no_look(self):
        self.assertEqual(self.look(detail='detail_level9')[:2], ({}, []))  # 写了导电抗性: 不点放大镜


class RoverFormTest(unittest.TestCase):
    def test_full_auto_adopts_the_form_it_saw(self):
        task = bind(SimpleNamespace(options=PlanOptions(tower_auto=True), rover_seen=Elements.WIND), WastesTask,
                    'adopt_rover_form')
        self.assertTrue(task.adopt_rover_form())
        self.assertEqual(task.options.rover_form, Elements.WIND)
        self.assertFalse(task.adopt_rover_form())  # 已经按这个排了: 不再重排
        task.options, task.rover_seen = PlanOptions(), Elements.WIND  # 按配队表: 照旧报错, 用户自己换形态
        self.assertFalse(task.adopt_rover_form())
        task.options, task.rover_seen = PlanOptions(tower_auto=True), None
        self.assertFalse(task.adopt_rover_form())


class ReplanTest(unittest.TestCase):
    def test_logs_only_changed_halves(self):
        logs, plans = [], iter([
            [SimpleNamespace(key=('wastes', 9, 'upper'), name='A'), SimpleNamespace(key=('wastes', 9, 'lower'), name='B'),
             SimpleNamespace(key=('wastes', 10, 'upper'), name='C')],
            [SimpleNamespace(key=('wastes', 9, 'upper'), name='A')],  # 这层没排全: 不换
        ])
        task = SimpleNamespace(catalog=None, roster=None, options=None, log_info=logs.append,
                               pick_line=lambda half, pick: f'{half} {pick.name}')
        bind(task, WastesTask, 'replan')
        job = SimpleNamespace(level=9, label='9 层', picks={'upper': SimpleNamespace(name='A'),
                                                           'lower': SimpleNamespace(name='X')})
        with mock.patch('src.task.WastesTask.plan_wastes', side_effect=lambda *args: SimpleNamespace(picks=next(plans))):
            task.replan(job, '按这层的怪重排')
            self.assertEqual(logs, ['9 层 按这层的怪重排: lower B'])
            self.assertEqual({half: pick.name for half, pick in job.picks.items()}, {'upper': 'A', 'lower': 'B'})
            task.replan(job)
            self.assertEqual({half: pick.name for half, pick in job.picks.items()}, {'upper': 'A', 'lower': 'B'})


class SettleResultTest(unittest.TestCase):
    """结算页的分有往上滚的动画: 两次读到的一样才算; 等不到用最后读到的。"""

    def settle(self, totals):
        clock = [1000.0]
        base = rows('result_level7')  # 2900 分(上半 1410 / 下半 1490)

        def page(total):
            if total is None:
                return []  # 结算页没了
            return [run.Text(row.x, row.y, str(total)) if row.text == '2900' else row for row in base]

        reads = iter([page(total) for total in totals])
        task = SimpleNamespace(sleep=lambda seconds: clock.__setitem__(0, clock[0] + seconds), next_frame=lambda: None,
                               read_texts=lambda frame: next(reads))
        bind(task, WastesTask, 'settle_result')
        first = run.parse_result(page(1200))
        with mock.patch('src.task.WastesTask.time', SimpleNamespace(time=lambda: clock[0])):
            return task.settle_result(first).total

    def test_waits_for_two_same_reads(self):
        self.assertEqual(self.settle([2500, 2900, 2900]), 2900)
        self.assertEqual(self.settle([1200]), 1200)  # 第一次就是停了的
        self.assertEqual(self.settle([1500, 1800, 2100, 2400, 2600, 2700, 2800, 2850, 2900]), 2700)  # 2 秒没停
        self.assertEqual(self.settle([2500, None]), 2500)  # 读着读着被按过去了


class FightStartTest(unittest.TestCase):
    """按了 F 看挑战开起来了没有(StartCheck.press_start): 没开起来不对着空气打, 截图、报原因。"""

    def make(self, pressed_at, states):
        calls = []
        states = iter(states)
        task = SimpleNamespace(
            name='自动海墟', info_set=lambda *args: None, log_info=lambda *args: None, click_start=lambda: True,
            reset_combat_state=lambda *args: None, reset_fallen=lambda: calls.append('reset'),
            wait_arena_or_result=lambda: next(states), walk_to_marker=lambda *args, **kwargs: True,
            load_chars=lambda: True, chars=[],
            press_start=lambda: calls.append('F') or pressed_at, capture=lambda tag, always=False: calls.append(tag),
            force_abyss_combat=lambda: None, lock_first_target=lambda: None, combat_loop=lambda: calls.append('打'))
        bind(task, WastesTask, 'fight_level')
        return task, calls

    def run_level(self, pressed_at, states):
        task, calls = self.make(pressed_at, states)
        noted = []
        with mock.patch('src.task.WastesTask.put_opener_on_field'), \
                mock.patch('src.task.WastesTask.note_program_f_press',
                           side_effect=lambda task, now=None, pressed=True: noted.append((now, pressed))):
            outcome = task.fight_level(SimpleNamespace(label='9 层', level=9))
        return outcome, calls, noted

    def test_not_started(self):
        outcome, calls, noted = self.run_level(None, ['marker'])
        self.assertEqual((outcome, calls, noted), ('按了 F 挑战没开始', ['reset', 'reset', 'F', '9_not_started'], []))

    def test_started_and_lower_half_without_marker(self):
        outcome, calls, noted = self.run_level(1000.0, ['marker', 'running', 'result'])
        self.assertIs(outcome, True)
        self.assertEqual(calls, ['reset', 'reset', 'F', '打', 'reset', '打'])  # 每一段谁都能切
        self.assertEqual(noted, [(1000.0, True), (None, False)])  # F 之后等待从开起来的那一下 F 算; 下半没按 F 不等

    def test_tower(self):
        def fight(pressed_at):
            calls, noted = [], []
            task = SimpleNamespace(
                reset_combat_state=lambda *args: None, reset_fallen=lambda: calls.append('reset'),
                wait_until=lambda *args, **kwargs: True, find_start_marker=None, find_f_with_text=None,
                walk_to_box=lambda *args, **kwargs: True, load_chars=lambda: True, chars=[], log_info=lambda *args: None,
                press_start=lambda: calls.append('F') or pressed_at, capture=calls.append,
                force_abyss_combat=lambda: None, lock_first_target=lambda: None, combat_loop=lambda: calls.append('打'),
                wait_result=lambda: '结果')
            bind(task, TowerTask, 'fight_once')
            with mock.patch('src.task.TowerTask.put_opener_on_field'), \
                    mock.patch('src.task.TowerTask.note_program_f_press',
                               side_effect=lambda task, now=None, pressed=True: noted.append(now)):
                outcome = task.fight_once(SimpleNamespace(label='深境之塔 4 层', tower='middle', floor=4))
            return outcome, calls, noted
        self.assertEqual(fight(None), ('按了 F 挑战没开始', ['reset', 'F', 'middle4_not_started'], []))
        self.assertEqual(fight(1000.0), ('结果', ['reset', 'F', '打'], [1000.0]))


class WalkToMarkerTest(unittest.TestCase):
    """走到标记跟前(StartCheck.walk_to_marker)。标记位置是 12-21 两段录屏逐帧量的(2560x1440 的比例)。"""

    def walk(self, timeline, time_out=30):
        """timeline: [(从第几秒起, 标记中心 (x, y) 或 None, 出没出 F)], 一帧 0.1 秒。返回 (结果, [(第几秒, ±键)])。"""
        clock, keys = [0.0], []

        def now():
            return [item for item in timeline if item[0] <= clock[0]][-1]

        def marker():
            point = now()[1]
            return point and SimpleNamespace(center=lambda: (point[0] * 2560, point[1] * 1440))

        task = SimpleNamespace(
            next_frame=lambda: clock.__setitem__(0, round(clock[0] + 0.1, 3)),
            find_f_with_text=lambda: now()[2], find_start_marker=marker,
            width_of_screen=lambda percent: int(percent * 2560), height_of_screen=lambda percent: int(percent * 1440),
            send_key_down=lambda key: keys.append((clock[0], '+' + key)),
            send_key_up=lambda key: keys.append((clock[0], '-' + key)))
        bind(task, StartCheck, 'walk_to_marker')
        with mock.patch('src.task.arena_common.time', SimpleNamespace(time=lambda: clock[0])):
            return task.walk_to_marker(time_out=time_out), keys

    def test_portal_behind_keeps_backing_after_camera_crosses_it(self):
        # 12-21 无尽湍渊上半打完: 漩涡在背后(标记挂在底下), 退着走; 镜头穿过漩涡标记跳到上面, 人离 3 米, 接着退, 2 米出 F
        outcome, keys = self.walk([(0, (0.55, 0.78), False), (1.0, (0.54, 0.33), False), (1.6, (0.54, 0.33), True)])
        self.assertEqual((outcome, keys), (True, [(0.1, '+s'), (1.6, '-s')]))  # 框架的 walk_to_box 在 1.0 秒改 W 往回走

    def test_walked_past_turns_back_facing_it(self):
        # 退过头了(没出 F): 再退 1.5 秒后目标在前面, 按 W 正对着走回去
        outcome, keys = self.walk([(0, (0.5, 0.78), False), (1.0, (0.5, 0.33), False), (3.0, (0.5, 0.40), True)])
        self.assertEqual((outcome, keys), (True, [(0.1, '+s'), (2.5, '-s'), (2.5, '+w'), (3.0, '-w')]))

    def test_ahead_corrects_sideways_all_the_way(self):
        # 12-20 那回成功的: 漩涡在前面偏右, W 加 D 斜着走, 对正了撤 D
        outcome, keys = self.walk([(0, (0.62, 0.35), False), (0.5, (0.52, 0.34), False), (1.2, (0.5, 0.33), True)])
        self.assertEqual((outcome, keys), (True, [(0.1, '+w'), (0.1, '+d'), (0.5, '-d'), (1.2, '-w')]))

    def test_side_strafes_first(self):
        # 12-21 那回卡住以后的画面: 漩涡在左边, 标记挂在屏幕左边上(带「<」); 先只按 A, 转到前面了再按 W
        outcome, keys = self.walk([(0, (0.20, 0.49), False), (1.0, (0.30, 0.45), False), (1.5, (0.48, 0.40), False),
                                   (2.0, (0.5, 0.35), True)])
        self.assertEqual((outcome, keys), (True, [(0.1, '+a'), (1.0, '+w'), (1.5, '-a'), (2.0, '-w')]))

    def test_time_out_releases_keys(self):
        self.assertEqual(self.walk([(0, None, False), (0.3, (0.5, 0.33), False)], time_out=2),
                         (False, [(0.3, '+w'), (2.0, '-w')]))


def ocr_box(text, x, y):
    return SimpleNamespace(name=text, x=x, y=y)


# 12-21 实机「退出确认」截图(screenshots/wastes/20261221_011913_unknown_pause_menu.png)在 coco 里跑 OCR 读到的
EXIT_DIALOG = [ocr_box('退出确认', 595, 440),
               ocr_box('【返回海墟】将清空当前进度并结束挑战，【重新挑战】将重新开启本轮挑', 635, 641),
               ocr_box('返回海墟', 773, 874), ocr_box('重新挑战', 1600, 876)]


class MergeCardsTest(unittest.TestCase):
    def test_selected_card_counted_once(self):
        """列表最前面是两队现在的人(探卡时不点): 金框那张 list_cards 也可能数到, 只算一张, 不然按人数取前几张会少护住人。"""
        selected = [(207, 500.0), (395, 503.0)]
        listed = [(207, 506.0), (395, 506.0), (583, 506.0), (771, 506.0), (207, 820.0)]
        grid = merge_cards(selected, listed)
        self.assertEqual(grid, [(207, 500.0), (395, 503.0), (583, 506.0), (771, 506.0), (207, 820.0)])
        # 两队 3 个人(2 个金框 + 另一队 1 个灰框)护住的就是前 3 张
        self.assertEqual({(x, round(top / 40)) for x, top in grid[:3]}, {(207, 12), (395, 13), (583, 13)})
        self.assertEqual(merge_cards([], listed[:2]), [(207, 506.0), (395, 506.0)])


class LeaveArenaTest(unittest.TestCase):
    """场内没打成: esc 弹「退出确认」点「返回海墟」, 回地图重打这一层(一共 LEVEL_TRIES 次)。"""

    def test_exit_button(self):
        self.assertEqual(exit_button(EXIT_DIALOG).y, 874)
        # 说明那行要是被拆开读出个「返回海墟」, 也点下面的按钮
        split = EXIT_DIALOG[:1] + [ocr_box('返回海墟', 640, 641)] + EXIT_DIALOG[2:]
        self.assertEqual(exit_button(split).y, 874)
        self.assertEqual(exit_button(EXIT_DIALOG[2:]).y, 874)  # 标题没读到, 有「重新挑战」也认
        self.assertIsNone(exit_button([ocr_box('返回海墟', 773, 874)]))  # 光一个「返回海墟」不算这个框
        self.assertIsNone(exit_button(EXIT_DIALOG[:2]))  # 没读到按钮
        self.assertIsNone(exit_button([]))

    def leave(self, screens):
        """screens: 每按一下 esc 以后屏幕上是什么: OCR 读到的字(弹了框), 'world'(游戏没理, 还在场内), 没了就是别的画面。"""
        calls, screens, screen = [], iter(screens), {}

        def press(key, after_sleep=0):
            calls.append(key)
            screen['now'] = next(screens, 'other')

        task = SimpleNamespace(
            reset_to_false=lambda reason='': calls.append('脱战'),
            send_key=press, wait_until=lambda condition, time_out=0: condition(),
            ocr=lambda *args, **kwargs: screen['now'] if isinstance(screen['now'], list) else [],
            in_team_and_world=lambda: screen['now'] == 'world', capture=lambda tag, always=False: calls.append(tag),
            click_box=lambda box, after_sleep=0: calls.append(('click', box.name, box.y)),
            log_info=lambda *args, **kwargs: None)
        bind(task, WastesTask, 'leave_arena')
        return task.leave_arena(), calls

    def test_leave_arena(self):
        # 按 esc 前先记成脱战: 框挡住 HUD, sleep_check 不再当脱战抛出来
        self.assertEqual(self.leave([EXIT_DIALOG]), (True, ['脱战', 'esc', ('click', '返回海墟', 874)]))
        # 12-21 实机: 刚进场按的 esc 游戏不理, 还在场内: 再按
        self.assertEqual(self.leave(['world', EXIT_DIALOG]),
                         (True, ['脱战', 'esc', 'esc', ('click', '返回海墟', 874)]))
        self.assertEqual(self.leave([EXIT_DIALOG[:2]]),  # 没读到按钮: 关掉
                         (False, ['脱战', 'esc', 'unknown_exit_dialog', 'esc']))
        self.assertEqual(self.leave([[]]), (False, ['脱战', 'esc', 'unknown_exit_dialog', 'esc']))  # 弹了别的: 关掉, 不乱点
        # 按了 3 下都还在场内: 不再按(再按弹出来的框就留在那了)
        self.assertEqual(self.leave(['world'] * 3), (False, ['脱战', 'esc', 'esc', 'esc', 'unknown_exit_dialog']))

    def finish(self, outcome, kind, left, retry):
        calls = []
        task = SimpleNamespace(
            read_page=lambda: Page(kind), capture=lambda tag, always=False: None,
            leave_arena=lambda: calls.append('leave') or left, back_to_map=lambda job: calls.append('map'),
            record=lambda job, status, reason='': calls.append((status, reason)), log_info=lambda *args: None)
        bind(task, WastesTask, 'finish_level')
        return task.finish_level(SimpleNamespace(label='无尽湍渊', level='endless'), outcome, retry), calls

    def test_finish_level(self):
        self.assertEqual(self.finish(True, run.PAGE_DETAIL, False, True), (False, ['map', ('打完', '')]))
        self.assertEqual(self.finish('走不到开战标记', PAGE_WORLD, True, True), (True, ['leave', 'map']))  # 重打, 不记
        self.assertEqual(self.finish('走不到开战标记', PAGE_WORLD, True, False),  # 最后一次了
                         (False, ['leave', 'map', ('失败', '走不到开战标记')]))
        self.assertEqual(self.finish('走不到开战标记', PAGE_WORLD, False, True),  # 没离开场内: 重打不了
                         (False, ['leave', 'map', ('失败', '走不到开战标记')]))
        self.assertEqual(self.finish('没点到开始挑战', run.PAGE_DETAIL, False, True),  # 不在场内: 照旧记失败
                         (False, ['map', ('失败', '没点到开始挑战')]))

    def run_levels(self, wants_retry):
        calls, synced, wants_retry = [], [], iter(wants_retry)
        task = SimpleNamespace(
            name='自动海墟', info_set=lambda *args: None, log_info=lambda message, **kwargs: calls.append(message),
            check_screen=lambda: None,
            prepare_jobs=lambda: synced.append('配队') or [SimpleNamespace(label='9 层', zone='gap')],
            go_to_map=lambda zone: calls.append('map'),
            run_level=lambda job, retry=False: calls.append(('level', retry)) or next(wants_retry),
            report=lambda: calls.append('report'))
        bind(task, WastesTask, 'run')
        with mock.patch('src.task.WastesTask.WWOneTimeTask.run'), \
                mock.patch('src.task.WastesTask.follow_workshop', lambda _task: synced.append('更新索引')):
            task.run()
        self.assertEqual(synced, ['更新索引', '配队'])
        return calls

    def test_run_retries_the_level(self):
        self.assertEqual(self.run_levels([True, False]),
                         ['map', ('level', True), '9 层 重打(第 2 次)', 'map', ('level', True), 'report'])
        self.assertEqual(self.run_levels([True, True, True]),  # 最多打 3 次, 最后一次没打成就记失败
                         ['map', ('level', True), '9 层 重打(第 2 次)', 'map', ('level', True),
                          '9 层 重打(第 3 次)', 'map', ('level', False), 'report'])
        self.assertEqual(self.run_levels([None]), ['map', ('level', True), 'report'])  # 打完/记了失败: 不重打


if __name__ == '__main__':
    unittest.main()
