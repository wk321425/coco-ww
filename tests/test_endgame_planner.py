"""自动打本的配队: 打分和排除、同一支队只留一份、深塔疲劳、矩阵不重人、海墟分层分半和信物。

在 coco-ww 根目录跑:  python\\python.exe -X utf8 -m unittest tests.test_endgame_planner
"""
import os
import sys
import unittest
from collections import Counter
from dataclasses import replace
from unittest import mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.endgame.axis_catalog import (  # noqa: E402
    KIND_ADVANCED, KIND_FARM, KIND_FILL, KIND_GENERIC, KIND_NATIVE, KIND_NORMAL, KIND_WASTES_UPPER, KIND_WHEELCHAIR,
    MODE_MATRIX, MODE_TOWER, MODE_WASTES, SOURCE_LOCAL, SOURCE_NATIVE, SOURCE_WORKSHOP, AxisEntry,
)
from src.char.BaseChar import CharType, Elements  # noqa: E402
from src.endgame import planner  # noqa: E402
from src.endgame.planner import (  # noqa: E402
    COPY_NONE, COPY_TO_2, COPY_TO_3, TOWER_FATIGUE, Candidate, CopiedRow, PlanOptions, axis_id, best_per_team,
    evaluate, generic_entries, plan_matrix, plan_tower, plan_wastes, rank_candidates, slot_id, team_element,
    tower_floors,
)
from src.endgame import wastes_tokens  # noqa: E402
from src.endgame.wastes_run import Monster  # noqa: E402
from src.endgame.characters import ROVER, ROVER_FORMS, all_characters  # noqa: E402
from src.endgame.tower_run import Enemy, FloorEffect  # noqa: E402
from src.endgame.roster import Roster  # noqa: E402

NO_GENERIC = PlanOptions(allow_generic=False)
GOLD = replace(NO_GENERIC, wastes_gold=wastes_tokens.GOLD_DEFAULT)  # 12-09 这期的金色: 明镜(虚湮) 巧技(电磁/导电) 炬火(气动)
SKILL = '那灵感涌现的巧技'


def axis(members, kind=KIND_WHEELCHAIR, source=SOURCE_WORKSHOP, **extra):
    extra.setdefault('description', '一条测试用的轴, 说明写得够长')
    extra.setdefault('name', 'Pack')
    extra.setdefault('author', '楽山')
    extra.setdefault('version', '1.0.0')
    return AxisEntry(members=tuple(sorted(members, key=str.casefold)), source=source, kind=kind, **extra)


def native(members):
    return AxisEntry(members=tuple(sorted(members, key=str.casefold)), source=SOURCE_NATIVE, kind=KIND_NATIVE,
                     name='内置代码', modes=frozenset({MODE_TOWER, MODE_MATRIX, MODE_WASTES}))


def roster_of(*names, chains=None):
    roster = Roster()
    for name in names:
        roster.set_owned(name)
    for name, chain in (chains or {}).items():
        roster.set_chain(name, chain)
    return roster


HSIN = ('Hsin', 'Lily', 'Suoming')
AEMEATH = ('Aemeath', 'Linnai', 'Mornye')
HIYUKI = ('Chisa', 'Hiyuki', 'Lucilla')
LUCY = ('Douling', 'Lucy', 'Rebecca')
ALL_OWNED = HSIN + AEMEATH + HIYUKI + LUCY


class EvaluateTest(unittest.TestCase):
    def test_missing_member_is_excluded(self):
        candidate = evaluate(axis(HSIN), roster_of('Hsin', 'Lily'), MODE_TOWER)
        self.assertIn('锁暝', candidate.excluded)

    def test_chain_requirement(self):
        entry = axis(HSIN, chain_reqs={'Hsin': 2}, positions=('Lily',))
        low = evaluate(entry, roster_of(*HSIN, chains={'Hsin': 1}), MODE_TOWER)
        self.assertFalse(low.usable)
        self.assertIn('需2链心', low.excluded)
        unknown = evaluate(entry, roster_of(*HSIN), MODE_TOWER)
        self.assertTrue(unknown.usable)
        self.assertTrue(any('没填命座' in warning for warning in unknown.warnings))
        enough = evaluate(entry, roster_of(*HSIN, chains={'Hsin': 6}), MODE_TOWER)
        self.assertLess(unknown.score, enough.score)
        self.assertEqual(enough.warnings, ())

    def test_author_sample_only_lowers_score(self):
        entry = axis(HSIN, chain_samples={'Hsin': 6})
        short = evaluate(entry, roster_of(*HSIN, chains={'Hsin': 0}), MODE_TOWER)
        self.assertTrue(short.usable)
        self.assertTrue(any('作者样本6链心' in hint for hint in short.hints))
        self.assertLess(short.score, evaluate(entry, roster_of(*HSIN), MODE_TOWER).score)

    def test_kinds_that_are_not_used(self):
        roster = roster_of(*HSIN)
        self.assertFalse(evaluate(axis(HSIN, kind=KIND_FARM), roster, MODE_TOWER).usable)
        self.assertFalse(evaluate(axis(HSIN, kind=KIND_ADVANCED), roster, MODE_TOWER).usable)
        self.assertTrue(evaluate(axis(HSIN, kind=KIND_ADVANCED), roster, MODE_TOWER,
                                 PlanOptions(allow_advanced=True)).usable)
        # 工坊里只写了个数字的测试包
        self.assertFalse(evaluate(axis(HSIN, description='3'), roster, MODE_TOWER).usable)

    def test_wastes_takes_axes_too(self):
        # 海墟下半和深塔一样共鸣能量满, 轴能用(上半只排内置代码, 在 plan_wastes 里分)
        roster = roster_of(*HSIN)
        self.assertTrue(evaluate(axis(HSIN), roster, MODE_WASTES).usable)
        self.assertTrue(evaluate(native(HSIN), roster, MODE_WASTES).usable)

    def test_order_and_missing_positions_warning(self):
        roster = roster_of(*HSIN)
        placed = evaluate(axis(HSIN, positions=('Lily', 'Suoming', 'Hsin')), roster, MODE_TOWER)
        self.assertEqual(placed.order, ('Lily', 'Suoming', 'Hsin'))
        unplaced = evaluate(axis(HSIN), roster, MODE_TOWER)
        self.assertEqual(sorted(unplaced.order), sorted(HSIN))
        self.assertTrue(any('号位' in warning for warning in unplaced.warnings))
        # 内置代码切人自己管, 不用提示
        self.assertEqual(evaluate(native(HSIN), roster, MODE_TOWER).warnings, ())

    def test_score_ladder(self):
        roster = roster_of(*HSIN)
        scores = {kind: evaluate(axis(HSIN, kind=kind), roster, MODE_TOWER, PlanOptions(allow_advanced=True)).score
                  for kind in (KIND_WHEELCHAIR, KIND_NORMAL, KIND_ADVANCED)}
        scores['native'] = evaluate(native(HSIN), roster, MODE_TOWER).score
        scores['local normal'] = evaluate(axis(HSIN, kind=KIND_NORMAL, source=SOURCE_LOCAL, local_folder='x'),
                                          roster, MODE_TOWER).score
        self.assertGreater(scores[KIND_WHEELCHAIR], scores['local normal'])
        self.assertGreater(scores['local normal'], scores[KIND_NORMAL])
        self.assertGreater(scores[KIND_NORMAL], scores[KIND_ADVANCED])
        self.assertGreater(scores[KIND_ADVANCED], scores['native'])


class BestPerTeamTest(unittest.TestCase):
    def test_best_kind_wins_and_newest_version(self):
        roster = roster_of(*HSIN)
        entries = [
            native(HSIN),
            axis(HSIN, kind=KIND_NORMAL, name='Other', author='别人'),
            axis(HSIN, version='1.0.0', source=SOURCE_LOCAL, local_folder='old'),
            axis(HSIN, version='1.0.3'),
        ]
        candidates = [evaluate(entry, roster, MODE_TOWER) for entry in entries]
        [best] = best_per_team(candidates)
        self.assertEqual(best.entry.kind, KIND_WHEELCHAIR)
        self.assertEqual(best.entry.version, '1.0.3')

    def test_rover_forms_are_different_teams(self):
        """同样三个人、漂泊者形态不一样的轴各留一份(同一作者同一个包名也是): 以前只看三个人, 只剩分高的那个形态,
        打本时漂泊者是另一个形态这队就没了。没有漂泊者的照旧一队一份。"""
        team = ('Hsin', 'Rover', 'Suisui')
        roster = roster_of('Hsin', 'Suisui')
        entries = [axis(team, rover_form=Elements.ELECTRIC, version='1.0.3'),
                   axis(team, rover_form=Elements.SPECTRO, version='1.0.0'),
                   axis(team, rover_form=Elements.ELECTRIC, version='1.0.1')]
        best = best_per_team([evaluate(entry, roster, MODE_TOWER) for entry in entries])
        self.assertEqual(sorted((candidate.entry.rover_form.name, candidate.entry.version) for candidate in best),
                         [('ELECTRIC', '1.0.3'), ('SPECTRO', '1.0.0')])
        self.assertEqual(planner.team_form_key(axis(HSIN, rover_form=Elements.ELECTRIC)),
                         planner.team_form_key(axis(HSIN)))

    def test_local_copy_breaks_ties_between_authors(self):
        roster = roster_of(*HSIN)
        entries = [axis(HSIN, author='甲', timestamp=5), axis(HSIN, author='乙', local_folder='here', timestamp=1)]
        [best] = best_per_team([evaluate(entry, roster, MODE_TOWER) for entry in entries])
        self.assertEqual(best.entry.author, '乙')

    def test_rank_candidates_reports_excluded_once(self):
        roster = roster_of(*HSIN)
        entries = [axis(HSIN, kind=KIND_FARM), axis(HSIN, kind=KIND_FARM), axis(AEMEATH)]
        ranked, excluded = rank_candidates(entries, roster, MODE_TOWER, NO_GENERIC)
        self.assertEqual(ranked, [])
        self.assertEqual(len(excluded), 2)

    def test_wheelchair_first_whatever_the_bonuses(self):
        """配好了队优先用轮椅轴(12-15 用户定): 普通轴说明写了这个本(+10)、本地有(+5), 轮椅轴作者样本命座不够、
        要求的命座没填, 分比普通的低也挑轮椅; 进阶/椰果轴分再高也排在普通后面。"""
        roster = roster_of(*HSIN, chains={'Hsin': 0, 'Lily': 0})  # 锁暝没填命座
        wheel = axis(HSIN, kind=KIND_WHEELCHAIR, name='W', chain_samples={'Hsin': 6, 'Lily': 6},
                     chain_reqs={'Suoming': 2})
        normal = axis(HSIN, kind=KIND_NORMAL, name='N', modes=frozenset({MODE_TOWER}), local_folder='here')
        plain = axis(HSIN, kind=KIND_NORMAL, name='P')
        advanced = axis(HSIN, kind=KIND_ADVANCED, name='A', modes=frozenset({MODE_TOWER}), local_folder='there')
        options = PlanOptions(allow_advanced=True)
        scored = {entry.name: evaluate(entry, roster, MODE_TOWER, options) for entry in (wheel, normal, plain, advanced)}
        self.assertLess(scored['W'].score, scored['N'].score)  # 只比分的话挑普通的
        self.assertLess(scored['P'].score, scored['A'].score)  # 只比分的话进阶的比普通的高
        [best] = best_per_team(list(scored.values()))
        self.assertEqual(best.entry.name, 'W')
        [best] = best_per_team([scored['P'], scored['A']])
        self.assertEqual(best.entry.name, 'P')

    def test_pools_carry_advanced_axes(self):
        """打本当场挑队的候选另外带着能用的椰果(进阶)轴(矩阵全自动分析拿来先凹分): 同一队的几份只留最新版、分高的在前;
        没开「允许进阶轴」就没有。挑队用的还是轮椅轴。"""
        roster = roster_of(*ALL_OWNED, chains={'Hsin': 0, 'Lily': 0})
        wheel = axis(HSIN, kind=KIND_WHEELCHAIR, name='W')
        old = axis(HSIN, kind=KIND_ADVANCED, name='A', version='1.0.0', timestamp=1)
        new = axis(HSIN, kind=KIND_ADVANCED, name='A', version='1.1.0', timestamp=2)
        other = axis(HSIN, kind=KIND_ADVANCED, name='B', modes=frozenset({MODE_MATRIX}))
        entries = [wheel, old, new, other, axis(AEMEATH)]
        pools = planner.candidate_pools(entries, roster, MODE_MATRIX,
                                        PlanOptions(allow_advanced=True, allow_generic=False))
        self.assertEqual([(c.entry.name, c.entry.version) for c in pools.advanced], [('B', '1.0.0'), ('A', '1.1.0')])
        self.assertEqual(pools.middle, [])
        # 定位是进阶的另放一堆, 不管类别是普通还是进阶(说明里自己写了进阶的)
        styled = [axis(HSIN, kind=kind, name=f'M{kind}', style='advanced') for kind in (KIND_NORMAL, KIND_ADVANCED)]
        mixed = planner.candidate_pools([wheel, new, *styled], roster, MODE_MATRIX,
                                        PlanOptions(allow_advanced=True, allow_generic=False))
        self.assertEqual([c.entry.name for c in mixed.advanced], ['A'])
        self.assertEqual({c.entry.name for c in mixed.middle}, {'Mnormal', 'Madvanced'})
        self.assertEqual(next(c for c in pools.ranked if c.entry.members == HSIN).entry.name, 'W')
        pools = planner.candidate_pools(entries, roster, MODE_MATRIX, PlanOptions(allow_generic=False))
        self.assertEqual(pools.advanced, [])

    def test_picked_team_uses_its_wheelchair_axis(self):
        """只挑了人的格子、手选列表里这队的顺序: 也是轮椅轴优先。"""
        roster = roster_of(*ALL_OWNED, chains={'Hsin': 0, 'Lily': 0})
        wheel = axis(HSIN, kind=KIND_WHEELCHAIR, name='W', chain_samples={'Hsin': 6, 'Lily': 6},
                     chain_reqs={'Suoming': 2})
        normal = axis(HSIN, kind=KIND_NORMAL, name='N', modes=frozenset({MODE_MATRIX}), local_folder='here')
        slot = 'matrix|stable|1'
        plan = plan_matrix([normal, wheel, axis(AEMEATH)], roster,
                           PlanOptions(allow_generic=False, teams={slot: planner.team_value(HSIN)}))
        self.assertEqual([candidate.entry.name for candidate in plan.choices if candidate.entry.members == HSIN],
                         ['W', 'N'])
        first = next(row for row in plan.rows if row.key == (MODE_MATRIX, planner.MATRIX_STABLE, 1))
        self.assertEqual((first.entry.name, first.manual), ('W', True))


class GenericTest(unittest.TestCase):
    def test_one_of_each_role(self):
        roster = roster_of('Hsin', 'Aemeath', 'Suoming', 'ShoreKeeper')
        entries = generic_entries(roster)
        # 主C 心/爱弥斯/光主/风主/暗主 x 副C 锁暝/雷主 x 辅助 守岸人; 两种漂泊者不同队: 5x2 - 3 = 7
        self.assertEqual(len(entries), 7)
        for entry in entries:
            self.assertEqual(entry.kind, KIND_GENERIC)
            self.assertIn('ShoreKeeper', entry.members)
            self.assertEqual(entry.rover_form is not None, 'Rover' in entry.members)
        electric = [entry for entry in entries if entry.rover_form == Elements.ELECTRIC]
        self.assertEqual(len(electric), 2)  # 雷主当副C, 配心或爱弥斯
        self.assertTrue(all('Suoming' not in entry.members for entry in electric))

    def test_missing_rover_forms_are_not_used(self):
        roster = roster_of('Hsin', 'Aemeath', 'Suoming', 'ShoreKeeper')
        roster.rover_forms = {}
        self.assertEqual(len(generic_entries(roster)), 2)
        roster.set_rover_form(Elements.WIND)
        forms = {entry.rover_form for entry in generic_entries(roster)}
        self.assertEqual(forms, {None, Elements.WIND})

    def test_generic_fills_in_when_nothing_else(self):
        roster = roster_of('Hsin', 'Suoming', 'ShoreKeeper')
        ranked, _excluded = rank_candidates([], roster, MODE_TOWER)
        self.assertTrue(ranked)
        self.assertTrue(all(candidate.entry.kind == KIND_GENERIC for candidate in ranked))
        self.assertEqual(rank_candidates([], roster, MODE_TOWER, NO_GENERIC)[0], [])


class TowerTest(unittest.TestCase):
    def setUp(self):
        self.entries = [axis(HSIN, version='2.0'), axis(AEMEATH), axis(HIYUKI, kind=KIND_NORMAL), native(LUCY)]
        self.roster = roster_of(*ALL_OWNED)

    def spent(self, plan):
        spent = Counter()
        for pick in plan.picks:
            for name in pick.entry.members:
                spent[name] += pick.cost
        return spent

    def test_every_floor_filled_within_fatigue(self):
        plan = plan_tower(self.entries, self.roster, NO_GENERIC)
        self.assertEqual(len(plan.rows), len(tower_floors()))
        self.assertEqual(plan.unfilled, [])
        for name, total in self.spent(plan).items():
            self.assertLessEqual(total, TOWER_FATIGUE, name)

    def test_hardest_floor_gets_the_best_team(self):
        plan = plan_tower(self.entries, self.roster, NO_GENERIC)
        by_slot = {pick.key: pick for pick in plan.picks}
        best = max(plan.candidates, key=lambda candidate: candidate.score)
        self.assertEqual(by_slot[(MODE_TOWER, planner.TOWER_MIDDLE, 4)].entry.team_key, best.team_key)
        self.assertEqual([row.slot for row in plan.rows][:2], ['残响之塔 1 层', '残响之塔 2 层'])

    def test_read_fatigue_is_respected(self):
        tired = {name: 0 for name in HSIN}
        plan = plan_tower(self.entries, self.roster, NO_GENERIC, fatigue=tired)
        for pick in plan.picks:
            self.assertNotEqual(pick.entry.members, HSIN)

    def test_not_enough_people_leaves_floors_empty(self):
        plan = plan_tower([axis(HSIN)], roster_of(*HSIN), NO_GENERIC)
        self.assertTrue(plan.unfilled)
        self.assertLessEqual(max(self.spent(plan).values()), TOWER_FATIGUE)
        self.assertIn('疲劳', plan.unfilled[0].reason)

    def test_only_selected_floors(self):
        floors = [floor for floor in tower_floors() if floor.tower == planner.TOWER_MIDDLE]
        plan = plan_tower(self.entries, self.roster, NO_GENERIC, floors=floors)
        self.assertEqual([row.key[1] for row in plan.rows], [planner.TOWER_MIDDLE] * 4)


class TowerEffectTest(unittest.TestCase):
    """全自动分析(tower_auto): 每层的怪和干扰交给 tower_model 排(规矩在 test_endgame_tower_model 里测); 按配队表不看。"""
    ICE = FloorEffect(enemies=(Enemy('雪鬃狼', Elements.ICE, 100), Enemy('霜鬃狼', Elements.ICE, 100)))
    FIRE = FloorEffect(enemies=(Enemy('怪', Elements.FIRE, 100),))

    def setUp(self):
        self.entries = [axis(HIYUKI), axis(AEMEATH)]
        self.roster = roster_of(*HSIN, *AEMEATH, *HIYUKI)
        self.floors = [floor for floor in tower_floors() if floor.tower == planner.TOWER_MIDDLE]

    def options(self, first, second, **extra):
        effects = {slot_id((MODE_TOWER, planner.TOWER_MIDDLE, floor)): first if floor <= 2 else second
                   for floor in (1, 2, 3, 4)}
        return replace(NO_GENERIC, **{'tower_auto': True, 'tower_effects': effects, **extra})

    def teams(self, plan):
        return {pick.key[2]: pick.entry.members for pick in plan.picks}

    def test_teams_go_where_they_fit(self):
        plan = plan_tower(self.entries, self.roster, self.options(self.ICE, self.FIRE), floors=self.floors)
        self.assertEqual(self.teams(plan), {1: AEMEATH, 2: AEMEATH, 3: HIYUKI, 4: HIYUKI})
        plan = plan_tower(self.entries, self.roster, self.options(self.FIRE, self.ICE), floors=self.floors)
        self.assertEqual(self.teams(plan), {1: HIYUKI, 2: HIYUKI, 3: AEMEATH, 4: AEMEATH})

    def test_by_the_table_ignores_them(self):
        plain = self.teams(plan_tower(self.entries, self.roster, NO_GENERIC, floors=self.floors))
        for first, second in ((self.ICE, self.FIRE), (self.FIRE, self.ICE)):
            options = self.options(first, second, tower_auto=False)
            self.assertEqual(self.teams(plan_tower(self.entries, self.roster, options, floors=self.floors)), plain)

    def test_manual_pick_against_resist_is_flagged(self):
        slot = slot_id((MODE_TOWER, planner.TOWER_MIDDLE, 1))
        options = self.options(self.ICE, self.FIRE, teams={slot: planner.team_value(HIYUKI)})
        plan = plan_tower(self.entries + [axis(HSIN)], self.roster, options, floors=self.floors)
        row = next(pick for pick in plan.picks if pick.key[2] == 1)
        self.assertEqual(row.entry.members, HIYUKI)  # 手选的照用
        self.assertIn('这层的怪抗冷凝', row.all_hints)
        self.assertFalse(any('抗' in hint for pick in plan.picks if pick.key[2] != 1 for hint in pick.all_hints))


class TowerCopyTest(unittest.TestCase):
    """残响、回音之塔复写: 复写的层不用打, 但那几层用的人照样扣疲劳。"""
    LEFT, RIGHT, MIDDLE = planner.TOWER_LEFT, planner.TOWER_RIGHT, planner.TOWER_MIDDLE
    FIVE = ('Galbrena', 'Qiuyuan', 'ShoreKeeper')

    def setUp(self):
        self.entries = [axis(HSIN, version='2.0'), axis(AEMEATH), axis(HIYUKI, kind=KIND_NORMAL), native(LUCY),
                        native(self.FIVE)]
        self.roster = roster_of(*ALL_OWNED, *self.FIVE)

    def options(self, depth, copy_teams=None):
        return PlanOptions(allow_generic=False, tower_copy=depth, copy_teams=copy_teams or {})

    @staticmethod
    def spent(plan):
        spent = Counter()
        for row in plan.rows:
            if isinstance(row, CopiedRow):
                for name in row.members:
                    spent[name] += row.cost
            elif hasattr(row, 'candidate'):
                for name in row.entry.members:
                    spent[name] += row.cost
        return spent

    def fight_keys(self, plan):
        return [(row.key[1], row.key[2]) for row in plan.rows if not isinstance(row, CopiedRow)]

    def test_copy_to_3_fights_only_floor_4_and_middle(self):
        plan = plan_tower(self.entries, self.roster, self.options(COPY_TO_3))
        self.assertEqual(self.fight_keys(plan), [(self.LEFT, 4), (self.RIGHT, 4)] + [(self.MIDDLE, f) for f in range(1, 5)])
        self.assertEqual([row.slot for row in plan.copied], ['残响之塔 1~3 层', '回音之塔 1~3 层'])
        self.assertEqual(plan.unfilled, [])
        for row in plan.copied:
            # 没填复写的队: 不猜是谁(实机复写的队常是另外的一两个人), 写明那几层的疲劳没算
            self.assertEqual((row.members, row.cost), ((), 6))
            self.assertEqual(row.note, '没填复写的队, 这几层的疲劳没算')
        self.assertEqual(sorted({pick.cost for pick in plan.picks}), [4, 5])
        for name, total in self.spent(plan).items():
            self.assertLessEqual(total, TOWER_FATIGUE, name)

    def test_known_copy_team_is_charged(self):
        teams = {self.LEFT: {1: AEMEATH, 2: AEMEATH, 3: AEMEATH}}
        plan = plan_tower(self.entries, self.roster, self.options(COPY_TO_3, teams))
        left_row = plan.copied[0]
        self.assertEqual((left_row.members, left_row.cost, left_row.note), (AEMEATH, 6, ''))
        # 爱琳莫只剩 4 点: 中塔(每层 5 点)用不上
        for pick in plan.picks:
            if pick.key[1] == self.MIDDLE:
                self.assertNotEqual(pick.entry.members, AEMEATH)
        for name, total in self.spent(plan).items():
            self.assertLessEqual(total, TOWER_FATIGUE, name)

    def test_copy_teams_per_floor(self):
        teams = {self.RIGHT: {'1': LUCY, '2': HIYUKI}}  # 界面存的层号是字符串; 第 3 层没填
        plan = plan_tower(self.entries, self.roster, self.options(COPY_TO_3, teams))
        right_rows = [row for row in plan.copied if row.key[1] == self.RIGHT]
        self.assertEqual([(row.slot, row.members, row.cost) for row in right_rows],
                         [('回音之塔 1 层', LUCY, 1), ('回音之塔 2 层', HIYUKI, 2), ('回音之塔 3 层', (), 3)])
        self.assertEqual(right_rows[2].note, '没填复写的队, 这层的疲劳没算')

    def test_copy_to_2_fights_floor_3_and_4(self):
        plan = plan_tower(self.entries, self.roster, self.options(COPY_TO_2))
        self.assertEqual([row.slot for row in plan.copied], ['残响之塔 1~2 层', '回音之塔 1~2 层'])
        self.assertIn((self.LEFT, 3), self.fight_keys(plan))
        self.assertEqual(len(self.fight_keys(plan)), 8)
        for name, total in self.spent(plan).items():
            self.assertLessEqual(total, TOWER_FATIGUE, name)

    def test_no_copy_fights_all_twelve(self):
        plan = plan_tower(self.entries, self.roster, self.options(COPY_NONE))
        self.assertEqual(plan.copied, [])
        self.assertEqual(len(plan.rows), 12)

    def test_read_fatigue_already_includes_copy(self):
        # 游戏里读到的剩余疲劳已经扣过复写: 不再多扣, 第 4 层只要 4 点
        fatigue = {name: 4 for name in ALL_OWNED + self.FIVE}
        plan = plan_tower(self.entries, self.roster, self.options(COPY_TO_3), fatigue=fatigue)
        by_key = {pick.key[1:]: pick for pick in plan.picks}
        self.assertIn((self.LEFT, 4), by_key)
        self.assertIn((self.RIGHT, 4), by_key)
        self.assertFalse(any(key[0] == self.MIDDLE for key in by_key))  # 深境之塔每层 5 点, 都只剩 4
        self.assertEqual({row.note for row in plan.copied}, {'没填复写的队(读到的疲劳已经扣过)'})


class RoverFormTest(unittest.TestCase):
    ELECTRIC_TEAM = ('Hsin', 'Rover', 'Suisui')

    def test_needs_the_right_form(self):
        entry = axis(self.ELECTRIC_TEAM, rover_form=Elements.ELECTRIC)
        roster = roster_of('Hsin', 'Suisui')
        self.assertTrue(evaluate(entry, roster, MODE_TOWER).usable)
        roster.set_rover_form(Elements.ELECTRIC, False)
        self.assertEqual(evaluate(entry, roster, MODE_TOWER).excluded, '没有雷主')

    def test_chain_is_per_form(self):
        entry = axis(self.ELECTRIC_TEAM, rover_form=Elements.ELECTRIC, chain_reqs={'Rover': 2})
        roster = roster_of('Hsin', 'Suisui')
        roster.set_chain('Rover', 6, Elements.SPECTRO)
        unknown = evaluate(entry, roster, MODE_TOWER)
        self.assertTrue(unknown.usable)
        self.assertIn('需2链雷主(没填命座)', unknown.warnings)
        roster.set_chain('Rover', 1, Elements.ELECTRIC)
        self.assertEqual(evaluate(entry, roster, MODE_TOWER).excluded, '需2链雷主, 你是1链')

    def test_unknown_form_warns_for_custom_code(self):
        candidate = evaluate(axis(self.ELECTRIC_TEAM), roster_of('Hsin', 'Suisui'), MODE_TOWER)
        self.assertTrue(any('形态' in warning for warning in candidate.warnings))

    def test_only_an_undecided_mode_is_a_hint(self):
        """说明没写模态的按队友定(锁暝在 → 心用同奏); 队友也定不下来才提示。"""
        roster = roster_of('Hsin', 'Lily', 'Suoming', 'Yinlin', 'Verina')
        for entry in (axis(HSIN), axis(HSIN, char_modes={'Hsin': '电磁'}), native(HSIN)):
            self.assertFalse(any('模态' in hint for hint in evaluate(entry, roster, MODE_TOWER).hints))
        undecided = ('Hsin', 'Verina', 'Yinlin')
        for entry in (axis(undecided), native(undecided)):
            self.assertIn('心用哪个模态定不下来, 自动编队不切(按游戏里现在的)', evaluate(entry, roster, MODE_TOWER).hints)
        written = evaluate(axis(undecided, char_modes={'Hsin': '同奏'}), roster, MODE_TOWER)
        self.assertFalse(any('模态' in hint for hint in written.hints))

    def test_team_element_follows_form(self):
        team = ('Sanhua', 'Verina', 'Rover')  # 漂泊者当主C: 队伍属性跟着形态走
        self.assertEqual(team_element(team, Elements.HAVOC), Elements.HAVOC)
        self.assertNotEqual(team_element(team), Elements.HAVOC)  # 不知道形态就不算它
        # 信物按伤害构成挑, 也跟着形态走: 气动漂泊者带炬火(气动最终伤害), 湮灭的不带(不上虚湮效应, 明镜也用不上)
        from src.endgame.characters import team_modes
        from src.endgame.damage_profile import team_damage
        tokens = wastes_tokens.catalog(wastes_tokens.GOLD_DEFAULT)

        def best(form):
            return wastes_tokens.preference(team_damage(team, form, team_modes(team, None, form)), tokens)[0].name
        self.assertEqual(best(Elements.WIND), '那点燃永夜的炬火')
        self.assertNotIn(best(Elements.HAVOC), ('那点燃永夜的炬火', '那倒映彼方的明镜'))


class DisjointTest(unittest.TestCase):
    @staticmethod
    def fake(names, score):
        return Candidate(entry=AxisEntry(members=tuple(names), source=SOURCE_WORKSHOP, kind=KIND_WHEELCHAIR),
                         score=score, order=tuple(names))

    @staticmethod
    def people(*candidates, twice=()):
        return {name: 2 if name in twice else 1 for candidate in candidates for name in candidate.members}

    def test_best_sum_not_greedy(self):
        a = self.fake(('a1', 'a2', 'a3'), 100)
        b = self.fake(('a1', 'b2', 'b3'), 99)
        c = self.fake(('a2', 'c2', 'c3'), 98)
        d = self.fake(('a3', 'd2', 'd3'), 97)
        e = self.fake(('e1', 'e2', 'e3'), 10)
        everyone = self.people(a, b, c, d, e)
        self.assertEqual(planner.best_packing([a, b, c, d, e], everyone, cap=3), [b, c, d])
        self.assertEqual(planner.best_packing([a, b, c, d, e], everyone), [b, c, d, e])  # 不限队数

    def test_more_teams_first_when_asked(self):
        a = self.fake(('a1', 'a2', 'a3'), 150)
        b = self.fake(('a1', 'b2', 'b3'), 60)
        c = self.fake(('a2', 'c2', 'c3'), 60)
        everyone = self.people(a, b, c)
        self.assertEqual(planner.best_packing([a, b, c], everyone), [a])  # 只比分: 150 > 120
        self.assertCountEqual(planner.best_packing([a, b, c], everyone, count_first=True), [b, c])
        self.assertEqual(planner.best_packing([b, c], everyone, offset=60), [])  # 减完不剩分的不挑

    def test_ready_teams_kept(self):
        """全自动分析(keep_ready): 先比能上几支现成的队(标准队而且有轴), 再比分; 轴的类型不算。按配队表照旧只比分。"""
        def team(names, score, kind=KIND_WHEELCHAIR, standard=True):
            made = self.fake(names, score)
            made.entry.kind, made.standard = kind, standard
            if kind == KIND_NATIVE:
                made.entry.source = SOURCE_NATIVE
            return made
        fire = team(('Brant', 'Changli', 'Lupa'), 3089, KIND_NORMAL)  # 长露船: 普通轴
        dragon = team(('Changli', 'Jinhsi', 'Verina'), 3116)  # 龙凤维: 轮椅轴
        flower = team(('Camellya', 'Sanhua', 'Verina'), 3077, KIND_NORMAL)
        anna = team(('Anna', 'Lupa', 'Mornye'), 3400, KIND_NATIVE)  # 标准队, 只有内置代码
        teams = [anna, dragon, fire, flower]
        everyone = self.people(*teams)
        for keep, expected in ((False, [anna, dragon]), (True, [fire, flower])):
            options = replace(NO_GENERIC, keep_ready=keep)
            self.assertCountEqual(planner.auto_teams(teams, everyone, options=options), expected)
        self.assertEqual([made.ready for made in teams], [False, True, True, True])
        self.assertFalse(team(('Brant', 'Changli', 'Lupa'), 89, standard=False).ready)  # 下位替代队不算
        # 现成的一样多: 不因为一支是轮椅轴就选它
        fire.score = 3090
        for keep, expected in ((False, [dragon]), (True, [fire])):
            options = replace(NO_GENERIC, keep_ready=keep)
            self.assertEqual(planner.auto_teams([dragon, fire], everyone, options=options), expected)

    def test_people_who_can_go_twice(self):
        a = self.fake(('a1', 'a2', 'a3'), 100)
        b = self.fake(('a1', 'b2', 'b3'), 90)
        self.assertEqual(planner.best_packing([a, b], self.people(a, b)), [a])
        self.assertEqual(planner.best_packing([a, b], self.people(a, b, twice=('a1',))), [a, b])

    def test_fills_beyond_pool(self):
        a = self.fake(('a1', 'a2', 'a3'), 100)
        b = self.fake(('a1', 'b2', 'b3'), 99)
        c = self.fake(('c1', 'c2', 'c3'), 1)
        with mock.patch.object(planner, 'PACK_POOL', 2):
            self.assertEqual(planner.auto_teams([a, b, c], self.people(a, b, c), 2, options=NO_GENERIC), [a, c])


def members_of(picks):
    return [name for pick in picks for name in pick.entry.members]


class MatrixTest(unittest.TestCase):
    def test_stable_and_singularity_are_planned_separately(self):
        # 稳态、奇点的疲劳分开算: 各自里面不重人, 两边可以用同一批人
        entries = [axis(HSIN), axis(AEMEATH), axis(HIYUKI), axis(LUCY), axis(('Hsin', 'Lucy', 'Verina'))]
        plan = plan_matrix(entries, roster_of(*ALL_OWNED, 'Verina'), NO_GENERIC)
        stable = [pick for pick in plan.picks if pick.key[1] == planner.MATRIX_STABLE]
        single = [pick for pick in plan.picks if pick.key[1] == planner.MATRIX_SINGULARITY]
        self.assertEqual(len(stable), 3)
        self.assertEqual(len(members_of(stable)), len(set(members_of(stable))))
        self.assertEqual(len(single), 4)
        self.assertEqual(len(members_of(single)), len(set(members_of(single))))
        self.assertEqual(single[-1].entry.members, HSIN)  # 最强的放最后(都没填命座, 心队角色最新)
        self.assertTrue(set(members_of(stable)) & set(members_of(single)))

    def test_healers_have_two_stamina(self):
        """矩阵里奶位(白芷、维里奈、守岸人、莫宁、穗穗、莉莉)两点疲劳, 能上两队; 别人一点(用户 12-11)。"""
        other = ('Hiyuki', 'Lily', 'Lucilla')  # 和心锁莉共用莉莉
        plan = plan_matrix([axis(HSIN), axis(other)], roster_of(*HSIN, 'Hiyuki', 'Lucilla'), NO_GENERIC)
        for sub in (planner.MATRIX_STABLE, planner.MATRIX_SINGULARITY):
            self.assertEqual({pick.entry.members for pick in plan.picks if pick.key[1] == sub}, {HSIN, other})
        shared = ('Hsin', 'Lucilla', 'Verina')  # 和心锁莉共用心: 只上得了一队
        plan = plan_matrix([axis(HSIN), axis(shared)], roster_of(*HSIN, 'Lucilla', 'Verina'), NO_GENERIC)
        self.assertEqual(len([pick for pick in plan.picks if pick.key[1] == planner.MATRIX_SINGULARITY]), 1)
        # 手选三队都用莉莉: 前两队没事, 第三队标重人
        teams = (HSIN, other, ('Lily', 'Lucy', 'Rebecca'))
        manual = {f'matrix|stable|{index}': axis_id(axis(members)) for index, members in enumerate(teams, 1)}
        plan = plan_matrix([axis(members) for members in teams], roster_of(*HSIN, *other, 'Lucy', 'Rebecca'),
                           PlanOptions(allow_generic=False, manual=manual))
        issues = {pick.key[2]: pick.issues for pick in plan.picks if pick.key[1] == planner.MATRIX_STABLE}
        self.assertEqual(issues, {1: (), 2: (), 3: ('和稳态协议 第 1 队重人: 莉莉',)})

    def test_missing_stable_slots_are_listed(self):
        plan = plan_matrix([axis(HSIN)], roster_of(*HSIN), NO_GENERIC)
        self.assertEqual([pick.slot for pick in plan.picks], ['稳态协议 第 1 队', '奇点扩张 第 1 队'])
        self.assertEqual([row.slot for row in plan.unfilled], ['稳态协议 第 2 队', '稳态协议 第 3 队'])

    def test_stable_can_be_skipped(self):
        # 稳态协议会复写: 不打就一行都不排(存着的稳态挑人、队数不管), 奇点照样排
        entries = [axis(HSIN), axis(AEMEATH), axis(HIYUKI), axis(LUCY)]
        roster = roster_of(*ALL_OWNED)
        options = replace(NO_GENERIC, matrix_stable=False, matrix_teams={planner.MATRIX_STABLE: 2},
                          teams={'matrix|stable|1': planner.team_value(HSIN)})
        plan = plan_matrix(entries, roster, options)
        self.assertEqual({row.key[1] for row in plan.rows}, {planner.MATRIX_SINGULARITY})
        full = plan_matrix(entries, roster, replace(options, matrix_stable=True))
        self.assertEqual(len([row for row in full.rows if row.key[1] == planner.MATRIX_STABLE]), 2)
        self.assertEqual([(row.key, row.entry.members) for row in plan.picks],
                         [(row.key, row.entry.members) for row in full.picks
                          if row.key[1] == planner.MATRIX_SINGULARITY])


def wastes_level(plan, level=9):
    """海墟一层的上下半两行。"""
    return [row for row in plan.rows if row.key[1] == level]


class WastesTest(unittest.TestCase):
    """海墟: 勾了的层(默认 9、10、11 层和无尽湍渊)每层上下半两支不重人的队; 上半自动只排内置代码, 下半轴能用;
    信物难的层先挑, 金色、紫色每个一期 2 次(无尽不限), 手选的先留次数; 怪抗主C 属性的队往后排。"""

    def test_levels_and_halves(self):
        entries = [axis(HSIN), native(HSIN), native(AEMEATH), native(('Hsin', 'Linnai', 'Lily'))]
        plan = plan_wastes(entries, roster_of(*HSIN, *AEMEATH), NO_GENERIC)
        self.assertEqual([row.slot for row in plan.rows],
                         [f'{level} {half}' for level in ('9 层', '10 层', '11 层', '无尽湍渊') for half in ('上半', '下半')])
        self.assertEqual(plan.unfilled, [])
        for level in (9, 10, 11, planner.WASTES_ENDLESS):
            upper, lower = wastes_level(plan, level)
            self.assertTrue(set(upper.entry.members).isdisjoint(lower.entry.members))
            self.assertFalse(upper.entry.runs_custom_code)  # 上半协奏满: 只排内置代码
            self.assertEqual((lower.entry.members, lower.entry.runs_custom_code), (HSIN, True))  # 下半轮椅轴
        no_endless = plan_wastes(entries, roster_of(*HSIN, *AEMEATH), replace(NO_GENERIC, wastes_levels=(9, 10, 11)))
        self.assertEqual(len(no_endless.rows), 6)

    def test_chosen_levels(self):
        # 前 8 层勾了才排; 打的顺序 1 → 11 → 无尽湍渊, 和勾的先后无关
        entries = [axis(HSIN), native(AEMEATH)]
        options = replace(NO_GENERIC, wastes_levels=(planner.WASTES_ENDLESS, 7, 1))
        plan = plan_wastes(entries, roster_of(*HSIN, *AEMEATH), options)
        self.assertEqual([row.slot for row in plan.rows],
                         [f'{level} {half}' for level in ('1 层', '7 层', '无尽湍渊') for half in ('上半', '下半')])
        self.assertEqual(planner.wastes_levels(replace(NO_GENERIC, wastes_levels=())), [])
        self.assertEqual(planner.wastes_levels(), [9, 10, 11, planner.WASTES_ENDLESS])

    def test_all_levels_share_limited_tokens(self):
        # 1~11 层全打: 金色、紫色还是一期每个 2 次, 难的层先拿
        entries = [axis(HSIN), native(AEMEATH)]
        options = replace(GOLD, wastes_levels=planner.WASTES_ALL_LEVELS)
        plan = plan_wastes(entries, roster_of(*HSIN, *AEMEATH), options)
        self.assertEqual(len(plan.rows), 24)
        used = Counter(row.token.name for row in plan.picks if row.key[1] != planner.WASTES_ENDLESS
                       and row.token is not None and row.token.limited)
        self.assertTrue(used and all(count <= 2 for count in used.values()), used)
        lower = {row.key[1]: row.token.name for row in plan.picks if row.key[2] == planner.WASTES_LOWER}
        self.assertEqual((lower[11], lower[10]), (SKILL, SKILL))
        self.assertNotEqual(lower[1], SKILL)

    def test_limited_tokens_go_to_hard_levels_first(self):
        entries = [axis(HSIN), native(AEMEATH)]
        plan = plan_wastes(entries, roster_of(*HSIN, *AEMEATH), GOLD)
        lower = {row.key[1]: row.token.name for row in plan.picks if row.key[2] == planner.WASTES_LOWER}
        upper = {row.key[1]: row.token.name for row in plan.picks if row.key[2] == planner.WASTES_UPPER}
        # 心队上电磁、打导电: 巧技只有 2 次, 给 11、10 层; 9 层换紫色; 无尽湍渊不限次数照带它
        self.assertEqual((lower[11], lower[10], lower[planner.WASTES_ENDLESS]), (SKILL,) * 3)
        self.assertNotIn(lower[9], [title for title, _desc in wastes_tokens.GOLD_DEFAULT])
        used = Counter(row.token.name for row in plan.picks if row.key[1] != planner.WASTES_ENDLESS
                       and row.token is not None and row.token.limited)
        self.assertTrue(all(count <= 2 for count in used.values()), used)
        self.assertEqual(upper[11], '希冀者—长夜孤灯')  # 爱弥斯队上偏移: 这期的金色都用不上, 带对集谐的那个
        # 这期的金色还没读过(不知道对哪个属性): 自动不挑金色
        unknown = plan_wastes(entries, roster_of(*HSIN, *AEMEATH), NO_GENERIC)
        self.assertFalse(any(row.token is not None and row.token.tier == wastes_tokens.GOLD for row in unknown.picks))

    def test_manual_token_reserved_first(self):
        entries = [axis(HSIN), native(AEMEATH)]
        captain = '狂欢者—船长印章'
        options = replace(NO_GENERIC, wastes_tokens={'wastes|9|lower': captain, 'wastes|9|upper': captain})
        plan = plan_wastes(entries, roster_of(*HSIN, *AEMEATH), options)
        tokens = {slot_id(row.key): row.token.name for row in plan.picks}
        self.assertEqual((tokens['wastes|9|lower'], tokens['wastes|9|upper']), (captain, captain))
        self.assertNotIn(captain, [tokens[f'wastes|{level}|{half}'] for level in (10, 11) for half in ('upper', 'lower')])
        # 挑了三格同一个紫色: 第三格(最容易的层)没次数了, 换别的并提示
        options = replace(NO_GENERIC, wastes_tokens={f'wastes|{level}|lower': captain for level in (9, 10, 11)})
        plan = plan_wastes(entries, roster_of(*HSIN, *AEMEATH), options)
        nine = wastes_level(plan, 9)[1]
        self.assertNotEqual(nine.token.name, captain)
        self.assertTrue(any('两次用完了' in hint for hint in nine.all_hints), nine.all_hints)

    def test_manual_axis_on_upper_half(self):
        # 上半手选了轴: 照用, 不提示(有的轴打得了上半, 用户 12-09 要两半都能选)
        entries = [axis(HSIN), native(HSIN), native(AEMEATH)]
        roster = roster_of(*HSIN, *AEMEATH)
        options = PlanOptions(allow_generic=False, manual={'wastes|9|upper': axis_id(axis(HSIN))})
        upper, lower = wastes_level(plan_wastes(entries, roster, options))
        self.assertEqual((upper.entry.runs_custom_code, upper.manual), (True, True))
        self.assertEqual([hint for hint in upper.all_hints if '协奏' in hint], [])
        self.assertEqual(lower.entry.members, AEMEATH)

    def test_upper_only_axis_is_only_for_hand_picks_on_the_upper_half(self):
        roster = roster_of(*HSIN, *AEMEATH)
        only_upper = axis(HSIN, kind=KIND_WASTES_UPPER, name='Upper')
        entries = [only_upper, axis(AEMEATH, name='Fire'), native(HSIN), native(AEMEATH)]
        for mode in (MODE_MATRIX, MODE_TOWER):
            self.assertIn('海墟上半', evaluate(only_upper, roster, mode, NO_GENERIC).excluded)
        for pick in plan_wastes(entries, roster, NO_GENERIC).picks:  # 自动排: 上半下半都不挑它
            self.assertNotEqual(pick.entry.name, 'Upper')
        options = PlanOptions(allow_generic=False, manual={'wastes|9|upper': axis_id(only_upper)})
        upper, _lower = wastes_level(plan_wastes(entries, roster, options))
        self.assertEqual((upper.entry.name, upper.manual), ('Upper', True))

    def test_upper_team_pick_defaults_to_builtin(self):
        # 上半挑了人、轴还是「自动」: 用这队内置代码(启动轴对不上满协奏); 没有内置标准队的也内置代码打
        entries = [axis(HSIN), native(HSIN), native(AEMEATH)]
        roster = roster_of(*HSIN, *AEMEATH)
        options = PlanOptions(allow_generic=False, teams={'wastes|9|upper': planner.team_value(HSIN)})
        upper, lower = wastes_level(plan_wastes(entries, roster, options))
        self.assertEqual((upper.entry.members, upper.manual, upper.entry.runs_custom_code), (HSIN, True, False))
        self.assertEqual(lower.entry.members, AEMEATH)
        options = PlanOptions(allow_generic=False, teams={'wastes|9|upper': planner.team_value(HSIN)},
                              manual={'wastes|9|upper': axis_id(axis(HSIN))})  # 自己指定了轴: 照用, 不提示
        upper, _lower = wastes_level(plan_wastes(entries, roster, options))
        self.assertTrue(upper.entry.runs_custom_code)
        self.assertEqual([hint for hint in upper.all_hints if '协奏' in hint], [])
        # 上下半都能选「原代码」: 挑了人的用这队内置代码打, 下半也一样
        options = PlanOptions(allow_generic=False,
                              teams={'wastes|9|upper': planner.team_value(HSIN),
                                     'wastes|9|lower': planner.team_value(AEMEATH)},
                              manual={'wastes|9|upper': planner.NATIVE_PICK, 'wastes|9|lower': planner.NATIVE_PICK})
        upper, lower = wastes_level(plan_wastes([axis(HSIN), axis(AEMEATH, name='Fire'), native(HSIN),
                                                 native(AEMEATH)], roster, options))
        self.assertEqual([(pick.entry.members, pick.entry.runs_custom_code) for pick in (upper, lower)],
                         [(HSIN, False), (AEMEATH, False)])
        own = ('Hsin', 'Aemeath', 'Lily')
        options = PlanOptions(allow_generic=False, teams={'wastes|9|upper': planner.team_value(own)})
        upper, _lower = wastes_level(plan_wastes(entries, roster, options))
        self.assertEqual((set(upper.entry.members), upper.entry.kind), (set(own), planner.KIND_OWN))

    def test_resisted_element_moves_down(self):
        # 两支轮椅轴差不多强: 11 层下半的怪抗导电, 换上另一支; 别的层照旧心队。差得多(只剩内置代码的队)就不换
        entries = [axis(HSIN), axis(AEMEATH, name='Fire'), native(LUCY), native(HIYUKI)]
        roster = roster_of(*HSIN, *AEMEATH, *LUCY, *HIYUKI)
        options = replace(NO_GENERIC, wastes_resist={'wastes|11|lower': (Elements.ELECTRIC,)})
        plan = plan_wastes(entries, roster, options)
        eleven = wastes_level(plan, 11)[1]
        self.assertEqual(eleven.entry.members, AEMEATH)
        self.assertFalse(any('抗导电' in hint for hint in eleven.all_hints))
        self.assertEqual(wastes_level(plan, 10)[1].entry.members, HSIN)
        plan = plan_wastes([axis(HSIN), native(LUCY), native(HIYUKI)], roster, options)
        stay = wastes_level(plan, 11)[1]
        self.assertEqual(stay.entry.members, HSIN)
        self.assertIn('这半场的怪抗导电', stay.all_hints)


class WastesAutoTest(unittest.TestCase):
    """全自动分析的海墟(wastes_model, 照深塔 12-17 的规矩): 主C不逆这半场怪的抗性 > 主C命座高 > 新角色;
    信物、海域特性按伤害构成算, 跟「什么都不沾」的队比, 链越高越不要紧。"""
    ENTRIES = [native(HSIN), native(AEMEATH), native(HIYUKI), native(LUCY)]
    RESIST = {f'wastes|11|{half}': (Elements.ELECTRIC,) for half in ('upper', 'lower')}

    def level(self, roster, auto=True, **extra):
        options = replace(GOLD, tower_auto=auto, wastes_levels=(11,), **extra)
        return {row.key[2]: row for row in plan_wastes(self.ENTRIES, roster, options).picks}

    def test_resisted_lead_goes_first(self):
        roster = roster_of(*ALL_OWNED, chains={'Hsin': 6})

        def used(rows):
            return {row.entry.members for row in rows.values()}
        self.assertIn(HSIN, used(self.level(roster)))  # 6 链的心先上
        self.assertNotIn(HSIN, used(self.level(roster, wastes_resist=self.RESIST)))  # 怪抗导电: 满链也换下
        self.assertIn(HSIN, used(self.level(roster, auto=False, wastes_resist=self.RESIST)))  # 按配队表照旧(扣一点分)

    @staticmethod
    def endless(*monsters):
        """无尽湍渊上下半放大镜里读到的怪。"""
        return {slot_id((MODE_WASTES, planner.WASTES_ENDLESS, half)): monsters for half in planner.WASTES_HALVES}

    def test_monsters_by_majority(self):
        """无尽湍渊「怪物特性」写「无」, 怪各是各的属性(12-21 用户): 抗冰的怪多就别上冰队, 抗暗的只有一只上暗队问题不大。"""
        ice, havoc = Monster('冰怪', Elements.ICE), Monster('暗怪', Elements.HAVOC)
        roster = roster_of(*ALL_OWNED, chains={'Hiyuki': 6})

        def used(*monsters):
            options = replace(GOLD, tower_auto=True, wastes_levels=(planner.WASTES_ENDLESS,),
                              wastes_monsters=self.endless(*monsters))
            return {row.entry.members for row in plan_wastes(self.ENTRIES, roster, options).picks}
        self.assertIn(HIYUKI, used())  # 6 链的绯雪先上
        self.assertNotIn(HIYUKI, used(ice, ice, ice, havoc))  # 3/4 抗冷凝: 满链也换下
        self.assertIn(HIYUKI, used(ice, havoc, havoc, havoc))  # 只有 1 只抗冷凝: 照上

    def test_monster_share_values(self):
        from src.endgame.wastes_model import WastesModel
        ice, havoc = Monster('冰怪', Elements.ICE), Monster('暗怪', Elements.HAVOC)
        options = replace(GOLD, tower_auto=True, wastes_resist={'featured': (Elements.ICE,)},
                          wastes_monsters={'majority': (ice, ice, ice, havoc), 'minority': (ice, havoc, havoc, havoc)})
        share = planner.wastes_resist_share
        self.assertEqual([share(options, slot, Elements.ICE) for slot in ('featured', 'majority', 'minority', 'none')],
                         [1.0, 0.75, 0.25, 0.0])
        self.assertEqual(share(options, 'majority', None), 0.0)
        roster = roster_of(*ALL_OWNED)
        candidates = plan_wastes(self.ENTRIES, roster, options).candidates
        hiyuki = next(candidate for candidate in candidates if candidate.entry.members == HIYUKI)
        slots = ('none', 'minority', 'majority', 'featured')
        model = WastesModel(candidates, roster, options, wastes_tokens.catalog(options.wastes_gold))
        clean, minority, majority, featured = (model.value(hiyuki, slot) for slot in slots)
        self.assertLess(minority, clean)
        self.assertLess(clean - minority, planner.CORE_CHAIN_WEIGHT)  # 少数几只抗: 只算少打的那点伤害, 不到一链
        self.assertLess(majority, minority - 7 * planner.CORE_CHAIN_WEIGHT)  # 过半: 照逆抗性扣
        self.assertLess(featured, minority - 7 * planner.CORE_CHAIN_WEIGHT)
        # 按配队表: 过半的扣 WASTES_RESIST_PENALTY, 少数的不扣
        table = WastesModel(candidates, roster, replace(options, tower_auto=False), model.tokens)
        penalty = planner.WASTES_RESIST_PENALTY
        self.assertEqual([table.value(hiyuki, slot) for slot in slots],
                         [hiyuki.score, hiyuki.score, hiyuki.score - penalty, hiyuki.score - penalty])

    def test_majority_hint(self):
        ice, havoc = Monster('冰怪', Elements.ICE), Monster('暗怪', Elements.HAVOC)
        options = replace(GOLD, wastes_levels=(planner.WASTES_ENDLESS,),
                          wastes_monsters=self.endless(ice, ice, ice, havoc))
        plan = plan_wastes([native(HIYUKI)], roster_of(*HIYUKI), options)
        self.assertIn('这半场多数怪抗冷凝', [hint for row in plan.picks for hint in row.all_hints])

    def test_tokens_follow_damage(self):
        tokens = {row.entry.members: row.token.name for row in self.level(roster_of(*ALL_OWNED)).values()}
        self.assertEqual((tokens.get(HSIN), tokens.get(HIYUKI)), (SKILL, '慰藉者—长夜孤灯'))

    def test_tokens_left_this_period(self):
        """打本时读到的这期还剩几次(wastes_uses): 用完的不排, 只剩 1 次的只给难的那层; 没读到的按 2 次。"""
        def tokens(**uses):
            options = replace(GOLD, tower_auto=True, wastes_levels=(10, 11), wastes_uses=uses)
            return {row.key[1:]: row.token.name for row in plan_wastes(self.ENTRIES, roster_of(*ALL_OWNED), options).picks
                    if row.entry.members == HSIN}
        full = tokens()
        self.assertEqual(set(full.values()), {SKILL})  # 两层的心都带巧技
        one = tokens(**{SKILL: 1})
        self.assertEqual([name for name in one.values()].count(SKILL), 1)
        self.assertEqual(one[next(key for key in one if key[0] == 11)], SKILL)  # 难的层先
        self.assertNotIn(SKILL, tokens(**{SKILL: 0}).values())

    def test_model_values(self):
        from src.endgame.wastes_model import WastesModel
        options = replace(GOLD, tower_auto=True, wastes_features={'wastes|11|lower': '冷凝伤害提升30%。'})

        def model_of(roster):
            candidates = plan_wastes(self.ENTRIES, roster, options).candidates
            model = WastesModel(candidates, roster, options, wastes_tokens.catalog(options.wastes_gold))
            return model, {candidate.entry.members: candidate for candidate in candidates}
        model, teams = model_of(roster_of(*ALL_OWNED))
        hiyuki, hsin = teams[HIYUKI], teams[HSIN]
        # 海域特性: 冷凝队多打, 别的队不变
        self.assertGreater(model.value(hiyuki, 'wastes|11|lower'), model.value(hiyuki, 'wastes|11|upper'))
        self.assertAlmostEqual(model.value(hsin, 'wastes|11|lower'), model.value(hsin, 'wastes|11|upper'))
        # 信物: 谁带都一样的(船长印章)不加分, 对得上的加
        captain, skill = (wastes_tokens.find_token(name, model.tokens) for name in ('狂欢者', SKILL))
        self.assertAlmostEqual(model.token_bonus(hsin, captain), 0.0)
        self.assertGreater(model.token_bonus(hsin, skill), 0.0)
        self.assertLess(model.token_bonus(hsin, None), 0.0)  # 一个都不带: 比带船长印章差
        self.assertGreaterEqual(model.ceiling(hsin), model.token_bonus(hsin, skill))
        rich, rich_teams = model_of(roster_of(*ALL_OWNED, chains={'Hsin': 6}))
        self.assertLess(rich.token_bonus(rich_teams[HSIN], skill), model.token_bonus(hsin, skill) / 5)  # 满链: 不要紧
        # 按配队表: 队的分照旧, 带上金色加 WASTES_GOLD_BONUS
        table = WastesModel(list(teams.values()), roster_of(*ALL_OWNED), replace(options, tower_auto=False), model.tokens)
        self.assertEqual(table.value(hsin, 'wastes|11|lower'), hsin.score)
        self.assertEqual((table.token_bonus(hsin, skill), table.token_bonus(hsin, captain)),
                         (planner.WASTES_GOLD_BONUS, 0))


class ChainPriorityTest(unittest.TestCase):
    """高链角色的队优先: 每人每一链加分, 主C 的链比辅助值钱; 没填命座按 0 链。"""

    @staticmethod
    def first_of_role(role):
        return next(name for name, info in sorted(all_characters().items()) if info.role == role and name != ROVER)

    def test_high_chain_team_moves_up(self):
        entries = [axis(HSIN), axis(AEMEATH)]
        before, _ = rank_candidates(entries, roster_of(*HSIN, *AEMEATH), MODE_TOWER, NO_GENERIC)
        loser = before[-1].entry.members
        roster = roster_of(*HSIN, *AEMEATH, chains={name: 6 for name in loser})
        after, _ = rank_candidates(entries, roster, MODE_TOWER, NO_GENERIC)
        self.assertEqual(after[0].entry.members, loser)

    def test_main_dps_chains_count_most(self):
        main, healer = self.first_of_role(CharType.MAIN_DPS), self.first_of_role(CharType.HEALER)
        roster = roster_of(main, healer, chains={main: 2, healer: 2})
        self.assertGreater(planner.chain_bonus((main,), roster), planner.chain_bonus((healer,), roster))
        self.assertEqual(planner.chain_bonus((main, healer), roster_of(main, healer)), 0)  # 没填按 0 链


class CheapChainTest(unittest.TestCase):
    """四星、常驻五星、漂泊者几链都不算高命座(12-11): 队伍命座看主C, 6 链四星主C的队算 0 链。"""

    def test_core_chain(self):
        team = ('Chixia', 'Hiyuki', 'Youhu')  # 绯炽釉: 炽霞、绯雪都是主C
        roster = roster_of(*team, chains={'Chixia': 6, 'Youhu': 6})
        self.assertEqual(planner.core_chain(team, roster), 0)
        roster.set_chain('Hiyuki', 6)
        self.assertEqual(planner.core_chain(team, roster), 6)
        encore = ('Baizhi', 'Encore', 'Sanhua')  # 常驻五星主C
        self.assertEqual(planner.core_chain(encore, roster_of(*encore, chains={name: 6 for name in encore})), 0)
        no_main = ('Iuno', 'Linnai', 'Verina')  # 没有主C: 看副C
        self.assertEqual(planner.core_chain(no_main, roster_of(*no_main, chains={'Linnai': 2})), 2)
        rover = ('Phoebe', 'Rover', 'Zani')
        roster = roster_of('Phoebe', 'Zani')
        roster.set_chain(ROVER, 6, Elements.SPECTRO)
        self.assertEqual(planner.core_chain(rover, roster, Elements.SPECTRO), 0)

    def test_support_chains(self):
        roster = roster_of('Verina', 'ShoreKeeper', chains={'Verina': 6, 'ShoreKeeper': 2})
        self.assertEqual(planner.chain_bonus(('Verina',), roster), 0)
        self.assertEqual(planner.chain_bonus(('ShoreKeeper',), roster), 3)


class StandardTeamTest(unittest.TestCase):
    """标准队先上, 再看主C命座(12-11): 一个主C有能用的标准队(有轴或内置代码)时, 换了人的替代队排到所有标准队后面;
    标准队用不了时替代队不往后压; 按定位凑的、凑数的不算标准队。"""
    SUB = ('Hsin', 'Suoming', 'Verina')  # 心锁维: 心锁莉、心锁守的替代队

    def test_standard_first_then_chain(self):
        entries = [axis(HSIN, kind=KIND_NORMAL), axis(self.SUB), axis(AEMEATH, kind=KIND_NORMAL)]
        roster = roster_of(*HSIN, *AEMEATH, 'Verina', chains={'Hsin': 6})
        ranked, _ = rank_candidates(entries, roster, MODE_TOWER, NO_GENERIC)
        self.assertEqual([(c.entry.members, c.standard, c.core_chain) for c in ranked],
                         [(HSIN, True, 6), (AEMEATH, True, 0), (self.SUB, False, 6)])

    def test_substitute_is_fine_without_the_standard_team(self):
        entries = [axis(HSIN, kind=KIND_NORMAL), axis(self.SUB), axis(AEMEATH, kind=KIND_NORMAL)]
        roster = roster_of('Hsin', 'Suoming', 'Verina', *AEMEATH, chains={'Hsin': 6})  # 没勾莉莉: 心锁莉用不了
        ranked, _ = rank_candidates(entries, roster, MODE_TOWER, NO_GENERIC)
        self.assertEqual([(c.entry.members, c.standard) for c in ranked], [(self.SUB, True), (AEMEATH, True)])
        # 标准队只凑得出按定位凑的(没有轴、没有内置代码): 不算有, 替代队照样不压; 按定位凑的不算标准队
        roster.set_owned('Lily')
        ranked, _ = rank_candidates([axis(self.SUB), axis(AEMEATH)], roster, MODE_TOWER)
        by_team = {c.entry.members: c for c in ranked}
        self.assertEqual((by_team[HSIN].entry.kind, by_team[HSIN].standard), (KIND_GENERIC, False))
        self.assertTrue(by_team[self.SUB].standard)
        self.assertFalse(any(c.standard for c in ranked if c.entry.kind == KIND_GENERIC))

    def test_tower_hardest_floors(self):
        # 标准队里主C命座高的打最难的层: 6 链心队、2 链爱弥斯队、0 链绯雪队
        entries = [axis(HSIN, kind=KIND_NORMAL), axis(self.SUB), axis(AEMEATH), native(HIYUKI)]
        roster = roster_of(*ALL_OWNED, 'Verina', chains={'Hsin': 6, 'Aemeath': 2})
        floors = [floor for floor in tower_floors() if floor.tower == planner.TOWER_MIDDLE]
        plan = plan_tower(entries, roster, NO_GENERIC, floors=floors)
        self.assertEqual({pick.key[2]: pick.entry.members for pick in plan.picks},
                         {4: HSIN, 3: HSIN, 2: AEMEATH, 1: AEMEATH})

    def test_wastes_upper_takes_the_standard_native(self):
        # 绯炽釉(内置标准队, 炽霞、釉瑚是 6 链四星)以前靠命座加分压过绯洛穗; 现在绯洛穗是标准队, 四星的链不算
        lucilla = ('Hiyuki', 'Lucilla', 'Suisui')
        chixia = ('Chixia', 'Hiyuki', 'Youhu')
        entries = [native(lucilla), native(chixia), axis(AEMEATH)]
        roster = roster_of(*lucilla, *chixia, *AEMEATH, chains={'Hiyuki': 6, 'Chixia': 6, 'Youhu': 6, 'Aemeath': 6})
        for level in (9, 10, 11, planner.WASTES_ENDLESS):
            upper, lower = wastes_level(plan_wastes(entries, roster, NO_GENERIC), level)
            self.assertEqual((upper.entry.members, lower.entry.members), (lucilla, AEMEATH))


class MatrixOrderTest(unittest.TestCase):
    """矩阵出场顺序(12-11): 奇点扩张主C 命座低的先上垫分, 高命座的放后面; 定了队数的先挑最强的那几队, 再这样排。
    稳态协议强的先上(强队一队就能全通, 不用垫分)。"""

    def setUp(self):
        self.entries = [axis(HSIN), axis(AEMEATH), axis(HIYUKI), axis(LUCY)]
        self.roster = roster_of(*ALL_OWNED, chains={'Hsin': 6, 'Aemeath': 2, 'Lucy': 1})

    @staticmethod
    def teams(plan, sub):
        return [row.entry.members for row in plan.rows if row.key[1] == sub]

    def test_low_chain_first(self):
        plan = plan_matrix(self.entries, self.roster, replace(NO_GENERIC, matrix_stable=True))
        self.assertEqual(self.teams(plan, planner.MATRIX_SINGULARITY), [HIYUKI, LUCY, AEMEATH, HSIN])
        self.assertEqual(self.teams(plan, planner.MATRIX_STABLE), [HSIN, AEMEATH, LUCY])  # 最强的 3 队, 强的先上

    def test_team_count_keeps_the_strongest(self):
        options = replace(NO_GENERIC, matrix_teams={planner.MATRIX_SINGULARITY: 2})
        plan = plan_matrix(self.entries, self.roster, options)
        self.assertEqual(self.teams(plan, planner.MATRIX_SINGULARITY), [AEMEATH, HSIN])


class ManualPickTest(unittest.TestCase):
    """用户自己挑哪队打哪个位置: 挑的先放(有问题也照放, 只标出来), 其余位置自动排、避开挑走的人和疲劳。"""

    def setUp(self):
        self.entries = [axis(HSIN, version='2.0'), axis(AEMEATH), axis(HIYUKI, kind=KIND_NORMAL), native(LUCY)]
        self.roster = roster_of(*ALL_OWNED)

    @staticmethod
    def pick(manual):
        return PlanOptions(allow_generic=False, manual=manual)

    def test_ids(self):
        self.assertEqual(axis_id(axis(HSIN, version='1.0')), axis_id(axis(HSIN, version='2.0')))  # 工坊更新了照样认
        self.assertNotEqual(axis_id(axis(HSIN)), axis_id(axis(HSIN, author='别人')))
        rover = ('Hsin', 'Rover', 'Suisui')
        self.assertNotEqual(axis_id(axis(rover, rover_form=Elements.ELECTRIC)),
                            axis_id(axis(rover, rover_form=Elements.WIND)))
        self.assertEqual(slot_id((MODE_TOWER, planner.TOWER_LEFT, 4)), 'tower|left|4')

    def test_choices_list_every_usable_axis(self):
        other = axis(HSIN, author='别人')
        plan = plan_tower(self.entries + [other], self.roster, self.pick({}))
        ids = [axis_id(candidate.entry) for candidate in plan.choices]
        self.assertIn(axis_id(other), ids)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(sum(1 for candidate in plan.candidates if candidate.entry.members == HSIN), 1)  # 自动排每队一份

    def test_tower_pick_takes_fatigue_first(self):
        plan = plan_tower(self.entries, self.roster, self.pick({'tower|middle|4': axis_id(native(LUCY))}))
        by_key = {pick.key: pick for pick in plan.picks}
        chosen = by_key[(MODE_TOWER, planner.TOWER_MIDDLE, 4)]
        self.assertEqual((chosen.entry.members, chosen.manual, chosen.issues), (LUCY, True, ()))
        self.assertFalse(any(pick.manual for pick in plan.picks if pick is not chosen))
        spent = Counter()
        for pick in plan.picks:
            for name in pick.entry.members:
                spent[name] += pick.cost
        self.assertLessEqual(max(spent.values()), TOWER_FATIGUE)

    def test_tower_pick_over_fatigue_is_flagged(self):
        hsin = axis_id(axis(HSIN))  # 版本不同也认: 列表里是 2.0
        plan = plan_tower(self.entries, self.roster, self.pick({f'tower|middle|{floor}': hsin for floor in (1, 2, 3)}))
        by_key = {pick.key: pick for pick in plan.picks}
        middle = [by_key[(MODE_TOWER, planner.TOWER_MIDDLE, floor)] for floor in (1, 2, 3)]
        self.assertTrue(all(pick.manual and pick.entry.members == HSIN for pick in middle))
        self.assertEqual([bool(pick.issues) for pick in middle], [False, False, True])
        self.assertEqual(middle[2].issues[0], '疲劳不够: 莉莉、锁暝、心只剩 0 点')  # 按号位, 剩一样多的并一起
        self.assertFalse(any(pick.entry.members == HSIN for pick in plan.picks if not pick.manual))

    def test_matrix_pick_and_clash(self):
        mixed_team = ('Hsin', 'Lucy', 'Verina')
        entries = [axis(HSIN), axis(AEMEATH), axis(HIYUKI), axis(LUCY), axis(mixed_team)]
        roster = roster_of(*ALL_OWNED, 'Verina')
        plan = plan_matrix(entries, roster, self.pick({'matrix|stable|2': axis_id(axis(LUCY))}))
        second = next(pick for pick in plan.picks if pick.key == (MODE_MATRIX, planner.MATRIX_STABLE, 2))
        self.assertEqual((second.entry.members, second.manual), (LUCY, True))
        stable = members_of(pick for pick in plan.picks if pick.key[1] == planner.MATRIX_STABLE)
        self.assertEqual(len(stable), len(set(stable)))  # 自动排的避开了挑走的人
        # 两格挑了重人的队: 照放, 后一格标出来
        manual = {'matrix|stable|1': axis_id(axis(HSIN)), 'matrix|stable|3': axis_id(axis(mixed_team))}
        plan = plan_matrix(entries, roster, self.pick(manual))
        by_key = {pick.key: pick for pick in plan.picks}
        self.assertEqual(by_key[(MODE_MATRIX, planner.MATRIX_STABLE, 1)].issues, ())
        third = by_key[(MODE_MATRIX, planner.MATRIX_STABLE, 3)]
        self.assertEqual((third.entry.members, third.issues), (mixed_team, ('和稳态协议 第 1 队重人: 心',)))

    def test_matrix_singularity_pick_keeps_its_slot(self):
        entries = [axis(HSIN), axis(AEMEATH), axis(HIYUKI), axis(LUCY)]
        plan = plan_matrix(entries, roster_of(*ALL_OWNED), self.pick({'matrix|singularity|3': axis_id(axis(HSIN))}))
        # 稳态那 3 队不占奇点的人: 奇点 1、2、4 用别的三队自动排, 第 3 队是挑的心队
        self.assertEqual([row.slot for row in plan.rows][3:], [f'奇点扩张 第 {index} 队' for index in (1, 2, 3, 4)])
        self.assertEqual(plan.unfilled, [])
        third = plan.rows[5]
        self.assertEqual((third.entry.members, third.manual), (HSIN, True))
        single = members_of(plan.rows[3:])
        self.assertEqual(len(single), len(set(single)))

    def test_matrix_aid_group_stays_out(self):
        """奇点扩张指定的队用算力支援: 献祭的人不排进别的队, 别的指定的队用了他们就标出来; 没指定队的位置存的不算;
        稳态协议照常用他们。"""
        entries = [axis(HSIN), axis(AEMEATH), axis(HIYUKI), axis(LUCY)]
        slots = {'matrix|singularity|2': axis_id(axis(HSIN))}
        options = replace(self.pick(slots), matrix_aids={'matrix|singularity|2': AEMEATH, 'matrix|singularity|3': LUCY})
        plan = plan_matrix(entries, roster_of(*ALL_OWNED), options)
        key = (MODE_MATRIX, planner.MATRIX_SINGULARITY, 2)
        self.assertEqual(plan.aids, {key: AEMEATH})
        single = [pick for pick in plan.picks if pick.key[1] == planner.MATRIX_SINGULARITY]
        self.assertTrue(set(AEMEATH).isdisjoint(members_of(single)))
        self.assertTrue(set(LUCY) <= set(members_of(single)))
        usual = plan_matrix(entries, roster_of(*ALL_OWNED), self.pick(slots))
        self.assertEqual(members_of(plan.rows[:3]), members_of(usual.rows[:3]))
        self.assertEqual(next(pick for pick in single if pick.key == key).issues, ())
        plan = plan_matrix(entries, roster_of(*ALL_OWNED), replace(
            options, manual={**slots, 'matrix|singularity|1': axis_id(axis(AEMEATH))}))
        first = next(pick for pick in plan.picks if pick.key == (MODE_MATRIX, planner.MATRIX_SINGULARITY, 1))
        self.assertTrue(first.issues[0].endswith('要给第 2 队献祭'), first.issues)

    def test_wastes_pick(self):
        entries = [native(HSIN), native(AEMEATH), native(LUCY)]
        roster = roster_of(*HSIN, *AEMEATH, *LUCY)
        plan = plan_wastes(entries, roster, self.pick({'wastes|9|lower': axis_id(native(HSIN))}))
        upper, lower = wastes_level(plan)
        self.assertEqual((lower.entry.members, lower.manual, upper.manual), (HSIN, True, False))
        self.assertTrue(set(upper.entry.members).isdisjoint(HSIN))
        self.assertIsNotNone(lower.token)
        self.assertFalse(any(row.manual for row in wastes_level(plan, 10)))  # 别的层不管
        same = axis_id(native(HSIN))
        plan = plan_wastes(entries, roster, self.pick({'wastes|9|upper': same, 'wastes|9|lower': same}))
        clash = wastes_level(plan)[1].issues[0]
        self.assertTrue(clash.startswith('和上半重人: '), clash)
        self.assertEqual(set(clash.split(': ')[1].split('、')), {'心', '莉莉', '锁暝'})

    def test_axis_gone_falls_back_to_auto(self):
        plan = plan_wastes([native(HSIN), native(AEMEATH)], roster_of(*HSIN, *AEMEATH),
                           self.pick({'wastes|9|upper': 'code|gone'}))
        self.assertEqual((plan.picks[0].manual, plan.picks[0].issues), (False, (planner.MISSING_PICK,)))
        plan = plan_tower(self.entries, self.roster, self.pick({'tower|left|4': 'code|gone'}))
        left4 = next(pick for pick in plan.picks if pick.key == (MODE_TOWER, planner.TOWER_LEFT, 4))
        self.assertEqual((left4.manual, left4.issues), (False, (planner.MISSING_PICK,)))


class NativePickTest(unittest.TestCase):
    """选了「原代码」的位置: 不用轴, 内置代码打; 用谁程序在内置代码的队里挑, 照样避开别的位置用掉的人和疲劳。"""

    def setUp(self):
        self.roster = roster_of(*ALL_OWNED)
        self.entries = [axis(HSIN), axis(AEMEATH), native(HSIN), native(LUCY), native(HIYUKI)]

    def test_tower(self):
        middle4 = (MODE_TOWER, planner.TOWER_MIDDLE, 4)
        options = PlanOptions(allow_generic=False, manual={slot_id(middle4): planner.NATIVE_PICK})
        plan = plan_tower(self.entries, self.roster, options, floors=[floor for floor in tower_floors()
                                                                      if floor.tower == planner.TOWER_MIDDLE])
        by_key = {pick.key: pick for pick in plan.picks}
        chosen = by_key[middle4]
        self.assertFalse(chosen.entry.runs_custom_code)
        self.assertEqual((chosen.native_pick, chosen.manual), (True, False))
        self.assertFalse(any(pick.native_pick for pick in plan.picks if pick is not chosen))
        # 深境之塔一层扣 5 点: 原代码那层挑走的人, 别的层最多再上一次
        spent = Counter(name for pick in plan.picks for name in pick.entry.members for _ in range(pick.cost))
        self.assertLessEqual(max(spent.values()), TOWER_FATIGUE)
        # 内置代码的队都用不了(疲劳不够)时这层空着, 写明是内置代码的队
        roster = roster_of(*HSIN, *AEMEATH)
        options = PlanOptions(allow_generic=False, manual={f'tower|middle|{floor}': planner.NATIVE_PICK
                                                           for floor in (1, 2, 3)})
        plan = plan_tower([axis(AEMEATH), native(HSIN)], roster, options,
                          floors=[floor for floor in tower_floors() if floor.tower == planner.TOWER_MIDDLE])
        self.assertTrue(any('内置代码的队' in row.reason for row in plan.unfilled))
        self.assertTrue(all(pick.entry.members == AEMEATH for pick in plan.picks if not pick.native_pick))

    def test_generic_only_when_allowed(self):
        roster = roster_of('Hsin', 'Changli', 'Verina', *AEMEATH)
        manual = {'tower|middle|4': planner.NATIVE_PICK}
        floors = [floor for floor in tower_floors() if floor.key == (MODE_TOWER, planner.TOWER_MIDDLE, 4)]
        plan = plan_tower([axis(AEMEATH)], roster, PlanOptions(allow_generic=False, manual=manual), floors=floors)
        self.assertEqual(len(plan.unfilled), 1)  # 没有内置标准队, 又没开按定位凑
        plan = plan_tower([axis(AEMEATH)], roster, PlanOptions(allow_generic=True, manual=manual), floors=floors)
        self.assertEqual(plan.picks[0].entry.kind, KIND_GENERIC)

    def test_matrix(self):
        options = PlanOptions(allow_generic=False, manual={'matrix|stable|1': planner.NATIVE_PICK,
                                                           'matrix|singularity|2': planner.NATIVE_PICK})
        plan = plan_matrix(self.entries + [axis(LUCY), axis(HIYUKI)], self.roster, options)
        by_key = {pick.key: pick for pick in plan.picks}
        first = by_key[(MODE_MATRIX, planner.MATRIX_STABLE, 1)]
        self.assertTrue(first.native_pick and not first.entry.runs_custom_code)
        for sub in (planner.MATRIX_STABLE, planner.MATRIX_SINGULARITY):
            used = members_of(pick for pick in plan.picks if pick.key[1] == sub)
            self.assertEqual(len(used), len(set(used)))
        # 奇点 2 原代码: 避开奇点 1 用的人, 在内置代码的队里挑(稳态用过的人奇点照样能上)
        second = by_key[(MODE_MATRIX, planner.MATRIX_SINGULARITY, 2)]
        self.assertTrue(second.native_pick and not second.entry.runs_custom_code)
        self.assertEqual(plan.unfilled, [])
        # 选了「原代码」的位置先在内置代码的队里挑, 自动的用剩下的人(两队都出得了)
        entries, roster = [axis(HSIN), axis(AEMEATH), native(HSIN)], roster_of(*HSIN, *AEMEATH)
        options = PlanOptions(allow_generic=False, manual={'matrix|singularity|2': planner.NATIVE_PICK})
        single = {row.key[2]: row for row in plan_matrix(entries, roster, options).rows
                  if row.key[1] == planner.MATRIX_SINGULARITY}
        self.assertEqual((single[1].entry.members, single[2].entry.members, single[2].native_pick),
                         (AEMEATH, HSIN, True))
        # 内置代码的队都和挑了人的格子重人 → 空着, 写明是内置代码的队
        options = replace(options, teams={'matrix|singularity|1': planner.team_value(HSIN)})
        plan = plan_matrix(entries, roster, options)
        self.assertEqual([row.slot for row in plan.unfilled if row.key[1] == planner.MATRIX_SINGULARITY],
                         ['奇点扩张 第 2 队'])
        self.assertIn('内置代码的队', plan.unfilled[-1].reason)

    def test_wastes_upper_treats_it_as_auto(self):
        entries = [axis(HSIN), native(HSIN), native(AEMEATH), native(LUCY)]
        options = PlanOptions(allow_generic=False, manual={'wastes|9|upper': planner.NATIVE_PICK,
                                                           'wastes|9|lower': planner.NATIVE_PICK})
        upper, lower = wastes_level(plan_wastes(entries, roster_of(*HSIN, *AEMEATH, *LUCY), options))
        self.assertEqual([upper.manual, lower.manual], [False, False])
        self.assertEqual(upper.issues, ())
        self.assertFalse(lower.entry.runs_custom_code)  # 下半选了「原代码」: 只在内置代码的队里挑
        self.assertTrue(lower.native_pick)


class TeamPickTest(unittest.TestCase):
    """配队表每格挑人(PlanOptions.teams): 用这队分最高的那份轴; 指定了这队的哪份就用哪份; 「原代码」= 这队内置代码;
    这队没有能用的轴也不是内置标准队 → 内置代码打(KIND_OWN); 指定的轴不是这队的、没了 → 用这队分最高的, 标出来。"""

    def setUp(self):
        self.normal = axis(HSIN, kind=KIND_NORMAL, name='Normal')
        self.entries = [axis(HSIN), self.normal, axis(AEMEATH), axis(HIYUKI), native(HSIN), native(LUCY)]
        self.roster = roster_of(*ALL_OWNED)

    @staticmethod
    def options(teams, manual=None):
        return PlanOptions(allow_generic=False, teams=teams, manual=manual or {})

    @staticmethod
    def stable(plan, number):
        return next(row for row in plan.rows if row.key == (MODE_MATRIX, planner.MATRIX_STABLE, number))

    def test_team_value(self):
        self.assertEqual(planner.team_value(('Lily', 'Hsin', 'Suoming')), 'Hsin+Lily+Suoming')
        self.assertEqual(planner.team_value(HSIN, Elements.ELECTRIC), 'Hsin+Lily+Suoming')  # 没漂泊者不带形态
        rover = ('Hsin', 'Rover', 'Suisui')
        value = planner.team_value(rover, Elements.ELECTRIC)
        self.assertEqual(value, 'Hsin+Rover+Suisui@ELECTRIC')
        self.assertEqual(planner.parse_team_value(value), (rover, Elements.ELECTRIC))
        for bad in (None, 3, '', 'Hsin+Lily', 'Hsin+Hsin+Lily', 'Hsin+Rover+Suisui', 'Hsin+Rover+Suisui@FIRE'):
            self.assertIsNone(planner.parse_team_value(bad), bad)

    def test_axis_fits_team(self):
        value = axis_id(axis(HSIN))
        self.assertTrue(planner.axis_fits_team(value, HSIN))
        self.assertFalse(planner.axis_fits_team(value, AEMEATH))
        self.assertFalse(planner.axis_fits_team(planner.NATIVE_PICK, HSIN))
        rover = ('Hsin', 'Rover', 'Suisui')
        value = axis_id(axis(rover, rover_form=Elements.ELECTRIC))
        self.assertTrue(planner.axis_fits_team(value, rover, Elements.ELECTRIC))
        self.assertFalse(planner.axis_fits_team(value, rover, Elements.WIND))

    def test_best_axis_of_the_team(self):
        plan = plan_matrix(self.entries, self.roster, self.options({'matrix|stable|2': planner.team_value(HSIN)}))
        second = self.stable(plan, 2)
        self.assertEqual((second.entry.members, second.entry.kind, second.manual, second.issues),
                         (HSIN, KIND_WHEELCHAIR, True, ()))
        others = members_of(row for row in plan.picks if row.key[1] == planner.MATRIX_STABLE and row is not second)
        self.assertTrue(set(others).isdisjoint(HSIN))  # 自动排的避开挑走的人

    def test_axis_and_native_for_the_team(self):
        slot = 'matrix|stable|1'
        team = {slot: planner.team_value(HSIN)}
        plan = plan_matrix(self.entries, self.roster, self.options(team, {slot: axis_id(self.normal)}))
        self.assertEqual(axis_id(self.stable(plan, 1).entry), axis_id(self.normal))
        plan = plan_matrix(self.entries, self.roster, self.options(team, {slot: planner.NATIVE_PICK}))
        first = self.stable(plan, 1)
        self.assertEqual((first.entry.members, first.entry.kind, first.manual), (HSIN, KIND_NATIVE, True))
        # 指定的轴不是这队的(换了人) / 没了: 用这队分最高的, 标出来
        for gone in (axis_id(axis(AEMEATH)), 'code|gone'):
            plan = plan_matrix(self.entries, self.roster, self.options(team, {slot: gone}))
            first = self.stable(plan, 1)
            self.assertEqual((first.entry.members, first.entry.kind, first.issues),
                             (HSIN, KIND_WHEELCHAIR, (planner.AXIS_GONE,)))

    def test_own_team_runs_builtin_code(self):
        own = ('Hsin', 'Lucy', 'Mornye')
        plan = plan_matrix(self.entries, self.roster, self.options({'matrix|stable|1': planner.team_value(own)}))
        first = self.stable(plan, 1)
        self.assertEqual((first.entry.members, first.entry.kind, first.manual), (own, planner.KIND_OWN, True))
        self.assertFalse(first.entry.runs_custom_code)
        # 挑的人这个本没勾: 这格自动排, 写原因
        missing = planner.team_value(('Hsin', 'Lucy', 'Verina'))
        plan = plan_matrix(self.entries, self.roster, self.options({'matrix|stable|1': missing}))
        first = self.stable(plan, 1)
        self.assertFalse(first.manual)
        self.assertTrue(first.issues[0].startswith('你挑的人现在用不了(没有'), first.issues)

    def test_tower_and_wastes(self):
        own = ('Hsin', 'Lucy', 'Mornye')
        plan = plan_tower(self.entries, self.roster, self.options({'tower|middle|4': planner.team_value(own)}))
        middle4 = next(pick for pick in plan.picks if pick.key == (MODE_TOWER, planner.TOWER_MIDDLE, 4))
        self.assertEqual((middle4.entry.members, middle4.manual), (own, True))
        own = ('Aemeath', 'Chisa', 'Mornye')  # 海墟: 上半还能从两支内置标准队里挑一支不重人的
        plan = plan_wastes(self.entries, self.roster, self.options({'wastes|9|lower': planner.team_value(own)}))
        upper, lower = wastes_level(plan)
        self.assertEqual((lower.entry.members, lower.manual, lower.entry.kind), (own, True, planner.KIND_OWN))
        self.assertTrue(set(upper.entry.members).isdisjoint(own))
        # 别的玩法的格子不管
        plan = plan_wastes(self.entries, self.roster, self.options({'tower|middle|4': planner.team_value(own)}))
        self.assertFalse(any(pick.manual for pick in plan.picks))

    def test_rover_form_must_match(self):
        rover = ('Hsin', 'Rover', 'Suisui')
        entries = self.entries + [axis(rover, rover_form=Elements.ELECTRIC)]
        roster = roster_of(*ALL_OWNED, 'Suisui', 'Rover')
        slot = 'matrix|stable|1'
        plan = plan_matrix(entries, roster, self.options({slot: planner.team_value(rover, Elements.ELECTRIC)}))
        first = self.stable(plan, 1)
        self.assertEqual((first.entry.kind, first.entry.rover_form), (KIND_WHEELCHAIR, Elements.ELECTRIC))
        plan = plan_matrix(entries, roster, self.options({slot: planner.team_value(rover, Elements.WIND)}))
        first = self.stable(plan, 1)
        self.assertEqual((first.entry.kind, first.entry.rover_form), (planner.KIND_OWN, Elements.WIND))

    def test_suggestions_ignore_picks(self):
        options = self.options({'matrix|stable|1': planner.team_value(('Hsin', 'Lucy', 'Mornye'))})
        plan = plan_matrix(self.entries, self.roster, options)
        suggested = planner.suggested_picks(MODE_MATRIX, self.entries, self.roster, options, plan)
        auto = plan_matrix(self.entries, self.roster, PlanOptions(allow_generic=False))
        self.assertEqual({key: pick.entry.members for key, pick in suggested.items()},
                         {pick.key: pick.entry.members for pick in auto.picks})
        # 这个玩法没挑过: 建议就是排好的那份, 不再排一遍
        same = planner.suggested_picks(MODE_MATRIX, self.entries, self.roster, PlanOptions(allow_generic=False), auto)
        self.assertTrue(all(same[pick.key] is pick for pick in auto.picks))

    def test_pools_carry_notes(self):
        slot = 'matrix|singularity|1'
        options = self.options({slot: planner.team_value(HSIN)}, {slot: 'code|gone'})
        pools = planner.candidate_pools(self.entries, self.roster, MODE_MATRIX, options)
        self.assertEqual(pools.manual[slot].entry.members, HSIN)
        self.assertEqual(pools.notes, {slot: (planner.AXIS_GONE,)})


class MatrixTeamCountTest(unittest.TestCase):
    """矩阵稳态、奇点都能加队、删队(用户 12-09: 高链队一队就能打通稳态)。"""

    def setUp(self):
        self.entries = [axis(HSIN), axis(AEMEATH), axis(HIYUKI), axis(LUCY)]
        self.roster = roster_of(*ALL_OWNED)

    @staticmethod
    def subs(plan, sub):
        return [row for row in plan.rows if row.key[1] == sub]

    def test_counts(self):
        counts = {planner.MATRIX_STABLE: 1, planner.MATRIX_SINGULARITY: 6}
        plan = plan_matrix(self.entries, self.roster, PlanOptions(allow_generic=False, matrix_teams=counts))
        stable = self.subs(plan, planner.MATRIX_STABLE)
        self.assertEqual(len(stable), 1)
        self.assertEqual(stable[0].entry.members, plan.candidates[0].members)  # 只排一队就上最强的
        single = self.subs(plan, planner.MATRIX_SINGULARITY)
        self.assertEqual([type(row).__name__ for row in single], ['TeamPick'] * 4 + ['EmptySlot'] * 2)
        # 删到比能凑的少: 只排这么多; 没改过的稳态照旧 3 队
        counts = {planner.MATRIX_SINGULARITY: 2}
        plan = plan_matrix(self.entries, self.roster, PlanOptions(allow_generic=False, matrix_teams=counts))
        self.assertEqual((len(self.subs(plan, planner.MATRIX_STABLE)), len(self.subs(plan, planner.MATRIX_SINGULARITY))),
                         (3, 2))
        # 队数外面的挑人不排
        options = PlanOptions(allow_generic=False, matrix_teams=counts,
                              teams={'matrix|singularity|3': planner.team_value(HSIN)})
        plan = plan_matrix(self.entries, self.roster, options)
        self.assertEqual(len(self.subs(plan, planner.MATRIX_SINGULARITY)), 2)
        self.assertFalse(any(row.manual for row in plan.picks))

    def test_bad_counts_are_ignored(self):
        self.assertEqual(planner.matrix_team_counts(None), {})
        self.assertEqual(planner.matrix_team_counts({'stable': 0, 'singularity': True, 'other': 2}), {})
        self.assertEqual(planner.matrix_team_counts({'stable': 2, 'singularity': 21}), {'stable': 2})


class FillTest(unittest.TestCase):
    """尽量多出队(用户 12-09): 有轴的队、内置标准队挑完, 剩下的人按定位凑(主C+副C+辅助), 一套凑不齐了
    (多半是辅助不够)三个一队凑数, 每队尽量有输出; 凑数排最后。没开「按定位凑」不凑。"""

    EXTRA = ('Changli', 'Carlotta', 'Jinhsi', 'Jiyan', 'Zani', 'Phoebe', 'Zhezhi')  # 五个主C 两个副C, 没有辅助

    def setUp(self):
        self.entries = [axis(HSIN), axis(AEMEATH), axis(HIYUKI), axis(LUCY)]
        self.roster = self.no_rover(*ALL_OWNED, *self.EXTRA)

    @staticmethod
    def no_rover(*names):
        """Roster() 默认四种漂泊者都有; 这里不要, 凑数用谁好算。"""
        roster = roster_of(*names)
        for form in ROVER_FORMS:
            roster.set_rover_form(form, False)
        return roster

    @staticmethod
    def roles(entry):
        return [planner.member_profile(name, entry.rover_form)[0] for name in entry.members]

    def test_singularity_uses_everyone(self):
        plan = plan_matrix(self.entries, self.roster, PlanOptions())
        single = [row for row in plan.rows if row.key[1] == planner.MATRIX_SINGULARITY]
        self.assertTrue(all(isinstance(row, planner.TeamPick) for row in single))
        # 19 个人 7 队, 都上了; 莉莉、莫宁矩阵里有两点疲劳(奶位), 各上两队, 第二次拿去按定位凑
        self.assertEqual(Counter(members_of(single)), Counter(ALL_OWNED + self.EXTRA + ('Lily', 'Mornye')))
        self.assertEqual([row.entry.kind for row in single],
                         [KIND_FILL] + [KIND_GENERIC] * 2 + [KIND_WHEELCHAIR] * 4)  # 凑数的先上垫分
        fill = single[0]
        self.assertEqual(self.roles(fill.entry), [CharType.MAIN_DPS] * 3)
        self.assertTrue(any('辅助不够了, 剩下的人凑一队' in hint for hint in fill.all_hints))
        self.assertFalse(fill.entry.runs_custom_code)
        for row in single[1:3]:
            self.assertTrue({'Lily', 'Mornye'} & set(row.entry.members))
        # 稳态照旧 3 队; 没开按定位凑的奇点只排有轴的 4 队
        self.assertEqual(len([row for row in plan.picks if row.key[1] == planner.MATRIX_STABLE]), 3)
        plan = plan_matrix(self.entries, self.roster, NO_GENERIC)
        self.assertEqual(len([row for row in plan.rows if row.key[1] == planner.MATRIX_SINGULARITY]), 4)

    def test_fill_teams_keep_damage_in_every_team(self):
        subs, healers = ('Zhezhi', 'Phoebe', 'Yangyang', 'Mortefi'), ('Verina', 'Baizhi', 'ShoreKeeper', 'Taoqi',
                                                                       'Youhu')
        roster = self.no_rover(*subs, *healers)
        teams = planner.fill_teams({name: 1 for name in subs + healers}, roster, MODE_MATRIX)
        self.assertEqual(len(teams), 3)
        self.assertEqual(sorted(members_of(teams)), sorted(subs + healers))
        for team in teams:
            self.assertIn(CharType.SUB_DPS, self.roles(team.entry))
            self.assertEqual(team.entry.kind, KIND_FILL)
        self.assertEqual(len(planner.fill_teams({name: 1 for name in subs + healers}, roster, MODE_MATRIX,
                                                count=1)), 1)
        # 能上两次的人可以进两队, 同一队里不重复
        teams = planner.fill_teams({'Zhezhi': 2, 'Phoebe': 2, 'Verina': 2}, roster, MODE_MATRIX)
        self.assertEqual([sorted(team.entry.members) for team in teams], [['Phoebe', 'Verina', 'Zhezhi']] * 2)
        self.assertEqual(planner.fill_teams({'Zhezhi': 2, 'Phoebe': 2}, roster, MODE_MATRIX), [])

    def test_rover_form(self):
        roster = roster_of('Zhezhi', 'Phoebe', 'Rover')
        team, = planner.fill_teams({'Zhezhi': 1, 'Phoebe': 1, ROVER: 1}, roster, MODE_MATRIX)
        self.assertIn(team.entry.rover_form, ROVER_FORMS)
        team, = planner.fill_teams({'Zhezhi': 1, 'Phoebe': 1, ROVER: 1}, roster, MODE_MATRIX,
                                   rover_form=Elements.ELECTRIC)
        self.assertEqual(team.entry.rover_form, Elements.ELECTRIC)

    def test_fill_uses_the_form_read_in_game(self):
        """打本时读到了漂泊者现在的形态(options.rover_form), 凑数没另给形态也按它凑: 以前四个形态里挑分高的凑,
        凑出别的形态又被 evaluate 按现在的形态剔掉, 这一队就凑不出来。"""
        roster = roster_of('Zhezhi', 'Phoebe', 'Rover')
        for form in ROVER_FORMS:
            team, = planner.fill_teams({'Zhezhi': 1, 'Phoebe': 1, ROVER: 1}, roster, MODE_TOWER,
                                       PlanOptions(rover_form=form))
            self.assertEqual(team.entry.rover_form, form)

    def test_tower_fills_floors(self):
        roster = self.no_rover('Jinhsi', 'Zhezhi', 'Changli')  # 没有辅助, 凑不出主C+副C+辅助
        floors = [floor for floor in tower_floors() if floor.tower == planner.TOWER_MIDDLE]
        plan = plan_tower([], roster, PlanOptions(), floors=floors)
        self.assertEqual([(pick.key[2], pick.entry.kind) for pick in plan.picks], [(3, KIND_FILL), (4, KIND_FILL)])
        self.assertEqual(len(plan.unfilled), 2)  # 每人 10 点疲劳, 深境之塔一层扣 5
        self.assertEqual(plan_tower([], roster, NO_GENERIC, floors=floors).picks, [])

    def test_wastes_fills_lower_half(self):
        roster = self.no_rover(*HSIN, 'Jinhsi', 'Zhezhi', 'Changli')
        upper, lower = wastes_level(plan_wastes([native(HSIN)], roster, PlanOptions()))
        self.assertEqual((upper.entry.members, lower.entry.kind), (HSIN, KIND_FILL))
        self.assertEqual(set(lower.entry.members), {'Jinhsi', 'Zhezhi', 'Changli'})


class SamePackageTitlesTest(unittest.TestCase):
    """同一作者同一队、包名也一样(导出窗口默认填三个人的类名)、说明第一行(标题)不一样的几条轴 ——
    楽山的绯洛穗 4R22居 1.0.0 / 启动5居循环4居 1.0.1 / 启动3居循环4居 1.1.1: 手选列表里都列, 记得住选的是哪份;
    自动排还是只挑包名的最新版; 12-15 以前存的不带标题的 id 照旧认(认最新版)。"""

    def setUp(self):
        self.iai22 = self.fls('绯洛穗4R22居', '1.0.0', timestamp=9)  # 时间最新: 分一样时排在最前
        self.five = self.fls('启动5居循环4居', '1.0.1', timestamp=2)
        self.three_old = self.fls('启动3居循环4居', '1.1.0', timestamp=1)  # 1.1.1 的旧版
        self.three = self.fls('启动3居循环4居', '1.1.1', timestamp=3)
        self.entries = [self.iai22, self.five, self.three_old, self.three, axis(HSIN), axis(AEMEATH)]
        self.roster = roster_of(*ALL_OWNED)

    @staticmethod
    def fls(title, version, **extra):
        return axis(HIYUKI, kind=KIND_NORMAL, name='Hiyuki_Lucilla_Suisui', version=version,
                    description=f'{title}\n一条测试用的轴, 说明写得够长', **extra)

    @staticmethod
    def first(plan):
        return next(row for row in plan.rows if row.key == (MODE_MATRIX, planner.MATRIX_STABLE, 1))

    def plan(self, manual=None, teams=None):
        return plan_matrix(self.entries, self.roster, PlanOptions(allow_generic=False, manual=manual or {},
                                                                  teams=teams or {}))

    def test_every_title_is_listed_and_auto_is_unchanged(self):
        plan = self.plan()
        mine = [candidate for candidate in plan.choices if candidate.entry.members == HIYUKI]
        self.assertEqual({candidate.entry.version: candidate.superseded for candidate in mine},
                         {'1.0.0': True, '1.0.1': True, '1.1.1': False})  # 1.1.0 和 1.1.1 标题一样, 只留新的
        self.assertEqual(len({axis_id(candidate.entry) for candidate in mine}), 3)
        [auto] = [candidate for candidate in plan.candidates if candidate.entry.members == HIYUKI]
        self.assertEqual(auto.entry.version, '1.1.1')
        self.assertEqual(axis_id(self.three_old), axis_id(self.three))  # 同一条轴出了新版照样认

    def test_pick_an_older_title(self):
        slot = 'matrix|stable|1'
        first = self.first(self.plan({slot: axis_id(self.iai22)}))
        self.assertEqual((first.entry.version, first.manual, first.issues), ('1.0.0', True, ()))
        self.assertEqual(planner.current_axis_value(axis_id(self.iai22), first), axis_id(self.iai22))
        team = {slot: planner.team_value(HIYUKI)}
        first = self.first(self.plan({slot: axis_id(self.five)}, team))
        self.assertEqual((first.entry.version, first.manual, first.issues), ('1.0.1', True, ()))
        first = self.first(self.plan(teams=team))  # 只挑了人: 跟以前一样用最新版(22居 时间新、排在前面也不挑)
        self.assertEqual((first.entry.version, first.issues), ('1.1.1', ()))

    def test_ids_saved_without_titles_still_work(self):
        legacy = planner._legacy_axis_id(self.iai22)
        self.assertEqual(legacy, planner._legacy_axis_id(self.three))  # 以前这几份是同一个 id
        slot = 'matrix|stable|1'
        for teams in ({}, {slot: planner.team_value(HIYUKI)}):
            with self.subTest(teams=teams):
                first = self.first(self.plan({slot: legacy}, teams))
                self.assertEqual((first.entry.version, first.manual, first.issues), ('1.1.1', True, ()))
                self.assertEqual(planner.current_axis_value(legacy, first), axis_id(self.three))  # 下拉里勾上它
        # 说明第一行后来改了: 认同一个包名的最新版, 不算「没了」
        renamed = axis_id(self.fls('改名以前的标题', '1.0.0'))
        first = self.first(self.plan({slot: renamed}))
        self.assertEqual((first.entry.version, first.issues), ('1.1.1', ()))
        self.assertEqual(planner.current_axis_value(renamed, first), axis_id(self.three))
        for value in ('', planner.NATIVE_PICK):
            self.assertEqual(planner.current_axis_value(value, first), value)
        self.assertTrue(planner.axis_fits_team(axis_id(self.iai22), HIYUKI))
        self.assertFalse(planner.axis_fits_team(axis_id(self.iai22), HSIN))

    def test_entries_in_use_keeps_same_version_packages_apart(self):
        two = axis(HIYUKI, author='进入光明', description='稳定轮椅轴，2链洛\n一条测试用的轴, 说明写得够长')
        zero = replace(two, description='稳定轮椅轴，0链洛\n一条测试用的轴, 说明写得够长')
        plan = planner.ModePlan(MODE_MATRIX, rows=[mock.Mock(entry=entry) for entry in (two, zero, two)])
        with mock.patch.object(planner.ModePlan, 'picks', property(lambda self: self.rows)):
            self.assertEqual(plan.entries_in_use(), [two, zero])



class AemeathCocoAxisTest(unittest.TestCase):
    """爱琳莫有两份 5R2: 2.0.0 写着「1链及以上爱弥斯限定」, 1.1.0「0链爱适用」。12-30 实机 6 链的拿了 1.1.0 先凹
    (2.0.0 说明里没写椰果, 当成了普通轴), 只打出一万; 用户定 1 链以上优先用 2.0.0。校正表用随程序带的那份。"""

    def test_version_follows_the_chain(self):
        from src.endgame.axis_catalog import workshop_entries
        from src.endgame.matrix_run import coco_of
        titles = {'1.1.0': '爱琳莫5R2椰果轴 （0链爱适用）', '2.0.0': '爱琳莫5R2（1链及以上爱弥斯限定）',
                  '3.2.0': '爱琳莫进阶轮椅轴优化版'}
        entries = workshop_entries([
            {'members': ['Aemeath', 'Lynae', 'Mornye'], 'name': 'Aemeath_Lynae_Mornye', 'author': '楽山',
             'version': version, 'description': f'{title}\n位置：一号位莫宁 二号位琳奈 三号位爱弥斯',
             'filename': f'Aemeath_Lynae_Mornye_楽山_{version}.zip'} for version, title in titles.items()])
        self.assertEqual(len(entries), 3)
        for chain, wanted in ((6, '2.0.0'), (1, '2.0.0'), (0, '1.1.0')):
            with self.subTest(chain=chain):
                pools = planner.candidate_pools(entries, roster_of(*AEMEATH, chains={'Aemeath': chain}), MODE_MATRIX,
                                                PlanOptions(allow_generic=False, allow_advanced=True))
                [best] = pools.ranked
                self.assertEqual(best.entry.version, '3.2.0')  # 保底的还是轮椅轴
                self.assertEqual(coco_of(pools, best).entry.version, wanted)


if __name__ == '__main__':
    unittest.main()
