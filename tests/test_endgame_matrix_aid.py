"""自动矩阵的算力支援(特殊回路): 谁能献祭(限定五星、疲劳必须满)、先献祭谁、给哪队、要不要默认勾上, 开打前的弹窗,
游戏里选人核对和点「确认」前后的各种情况(游戏用假的)。

在 coco-ww 根目录跑:  python\\python.exe -X utf8 -m unittest tests.test_endgame_matrix_aid
"""
import os
import sys
import time
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.endgame import matrix_aid as ma  # noqa: E402
from src.endgame.formation import (  # noqa: E402
    AID_CIRCLES, AID_LIST, BUFF_TAB_NORMAL, BUFF_TAB_SPECIAL, TOWER_LIST, UNKNOWN_MEMBER,
)
from src.endgame.matrix_cards import AID_GAIN, AID_TITLE  # noqa: E402
from src.endgame.matrix_model import (  # noqa: E402
    Boost, FightRecord, MatrixStore, Progress, Season, aid_targets, recorded_card_gain,
)
from src.endgame.matrix_run import PAGE_BUFF, PAGE_DIALOG, PAGE_LIST, PAGE_TEAM, MatrixJob, Page  # noqa: E402
from src.endgame.planner import MATRIX_SINGULARITY, MATRIX_STABLE  # noqa: E402
from src.endgame.roster import Roster  # noqa: E402
from src.task.MatrixTask import AID_CONFIRM_POINT, BUFF_CARD_XS, MatrixTask  # noqa: E402

GROUP = ('Roccia', 'Xiangliyao', 'Rebecca')
OTHERS = ('Phoebe', 'Brant', 'Zani')
BOOSTS = {'Rebecca': Boost(fatigue=1)}


def owned(*names, **chains):
    roster = Roster(rover_forms={})
    for name in names:
        roster.set_owned(name)
    for name, chain in chains.items():
        roster.set_owned(name)
        roster.set_chain(name, chain)
    return roster


class OfferTest(unittest.TestCase):
    def test_fatigue_must_be_full(self):
        """两点疲劳的(守岸人这样的奶位、这期强化多给一点的丽贝卡)用掉一点也不能献祭(用户 12-30 定的)。"""
        self.assertFalse(ma.fatigue_spent('ShoreKeeper', {'ShoreKeeper': 2}))
        self.assertTrue(ma.fatigue_spent('ShoreKeeper', {'ShoreKeeper': 1}))
        self.assertTrue(ma.fatigue_spent('ShoreKeeper', {'ShoreKeeper': 0}))
        self.assertFalse(ma.fatigue_spent('Rebecca', {'Rebecca': 2}, BOOSTS))
        self.assertTrue(ma.fatigue_spent('Rebecca', {'Rebecca': 1}, BOOSTS))
        self.assertFalse(ma.fatigue_spent('Roccia', {'Roccia': 1}, BOOSTS))
        self.assertTrue(ma.fatigue_spent('Roccia', {'Roccia': 0}, BOOSTS))

    def test_only_limited_five_stars(self):
        self.assertTrue(all(ma.can_offer(name) for name in GROUP))
        self.assertFalse(any(ma.can_offer(name) for name in ('Verina', 'Baizhi', 'Danjin', 'Calcharo')))

    def test_order(self):
        """大家常献祭的三个最先; 剩下的老的先; 命座高的往后排(没填命座的今汐、长离当满命), 不是一定不选; 没练的提前。"""
        roster = owned('Phoebe', 'Jinhsi', *GROUP, Yinlin=0, Hsin=6, Verina=0)
        order = ma.AidAdvisor(None, roster).candidates
        self.assertEqual(set(order[:3]), set(GROUP))
        self.assertEqual(order[3:], ('Yinlin', 'Phoebe', 'Jinhsi', 'Hsin'))
        self.assertLess(ma.reluctance('Phoebe', roster, {'Phoebe': 1}), ma.reluctance('Phoebe', roster, {'Phoebe': 90}))

    def test_suggestion_skips_spent(self):
        """没读过这期的怪(估不了分): 照献祭顺序给三个, 疲劳不满的不给; 凑不出三个就没有建议。"""
        roster = owned('Phoebe', 'ShoreKeeper', *GROUP)
        found = ma.AidAdvisor(None, roster).suggest(1)
        self.assertEqual((found.members, found.net, found.worthwhile), (GROUP, None, False))
        advisor = ma.AidAdvisor(None, roster, fatigue={'Roccia': 0, 'ShoreKeeper': 1, 'Rebecca': 2}, boosts=BOOSTS)
        self.assertEqual(advisor.spent, {'Roccia', 'ShoreKeeper'})
        self.assertEqual(set(advisor.suggest(1).members), {'Xiangliyao', 'Rebecca', 'Phoebe'})
        self.assertIsNone(advisor.suggest(2))
        self.assertIsNone(ma.AidAdvisor(None, roster, fatigue={'Roccia': 0, 'ShoreKeeper': 1, 'Rebecca': 1},
                                        boosts=BOOSTS).suggest(1))

    def test_worthwhile(self):
        """估着多出总分的 1% 以上才默认勾上。"""
        self.assertTrue(ma.AidEstimate(GROUP, (), 5000.0, 140000.0).worthwhile)
        self.assertFalse(ma.AidEstimate(GROUP, (), 1000.0, 140000.0).worthwhile)
        self.assertFalse(ma.AidEstimate(GROUP, (), -3000.0, 140000.0).worthwhile)
        self.assertFalse(ma.AidEstimate(GROUP, (), 5000.0, 140000.0, broken=1).worthwhile)  # 要拆现成的队

    def test_ready_teams_are_not_offered(self):
        """在现成的队里的人放最后; 估分高一点也不值得拆一支现成的队。"""
        advisor = ma.AidAdvisor(None, owned('Phoebe', 'Zani', 'Brant', 'Yinlin', *GROUP))
        advisor.state = object()

        def team(ready, *members):
            return SimpleNamespace(candidate=SimpleNamespace(ready=ready), members=members)
        advisor._plan = lambda held=(), compare=False: [team(True, 'Phoebe', 'Zani'), team(False, 'Yinlin', 'Brant')] \
            + [team(False)] * 2
        self.assertEqual(set(advisor.cheap()[3:5]), {'Yinlin', 'Brant'})
        self.assertEqual(set(advisor.cheap()[5:]), {'Phoebe', 'Zani'})
        advisor._total = lambda profiles, careful: (profiles, 100000.0)

        def with_aid(held, uses, careful, compare=False):
            broken = 1 if {'Phoebe', 'Zani'} & set(held) else 0
            return 105000.0 + 4000 * broken, (), broken
        advisor._with_aid = with_aid
        found = advisor.suggest(1)
        self.assertEqual((set(found.members), found.broken, found.worthwhile), (set(GROUP), 0, True))
        self.assertEqual(advisor.suggest(2).broken, 1)  # 只剩两个不在队里的, 第二次不拆不行: 不默认勾

    def test_groups(self):
        self.assertEqual(ma.aid_groups(GROUP + OTHERS), [GROUP, OTHERS])
        self.assertEqual(ma.aid_groups(GROUP + ('Phoebe',)), [GROUP])
        self.assertEqual(ma.aid_groups(()), [])


class GainTest(unittest.TestCase):
    def test_targets(self):
        """不是只给最强的队: 本来的卡越不合适, 换过来多得越多; 本来的卡就比它强的不给。"""
        strong = SimpleNamespace(label='强', card_gain=1.40), SimpleNamespace(points=30000.0)
        plain = SimpleNamespace(label='没合适的卡', card_gain=1.10), SimpleNamespace(points=20000.0)
        better = SimpleNamespace(label='卡更强', card_gain=1.70), SimpleNamespace(points=50000.0)
        self.assertEqual([profile.label for profile, _gain in aid_targets([strong, plain, better], 1)], ['没合适的卡'])
        found = aid_targets([strong, plain, better], 3)
        self.assertEqual([profile.label for profile, _gain in found], ['没合适的卡', '强'])
        self.assertAlmostEqual(found[0][1], 20000 * (AID_GAIN / 1.10 - 1))

    def test_recorded(self):
        """打完记的卡名是算力支援: 学实力时按 1.45 倍除掉。"""
        season = Season(enemies=(), cards={'通用强化': '伤害提升20%'})
        record = FightRecord('s', ('Hsin', 'Suoming', 'Lily'), Progress(1, 0, 1.0), 1, buff=AID_TITLE)
        self.assertEqual(recorded_card_gain(record, season), AID_GAIN)
        self.assertEqual(MatrixStore(path='nul').card_choice(('Hsin', 'Suoming', 'Lily'), card=AID_TITLE),
                         (AID_TITLE, AID_GAIN))


class Game:
    """假的游戏: 增幅回路页、特殊回路、选人的列表。fatigue: 列表上读到的(None = 读不出来)。"""

    def __init__(self, fatigue=None, uses='剩余使用次数：2', tab=BUFF_TAB_NORMAL, circles=None, confirm=True,
                 after=(PAGE_TEAM,), slot=True, known=None, boosted=(), missing=()):
        self.page, self.tab, self.selected, self.clicks, self.logs = PAGE_BUFF, tab, [], [], []
        self.fatigue = {'Roccia': 1, 'Xiangliyao': 1, 'Rebecca': 2, **(fatigue or {})}
        self.uses, self.circles, self.confirm, self.after, self.slot = uses, circles, confirm, list(after), slot
        self.boosted, self.missing, self.current = boosted, missing, None
        self.task = task = SimpleNamespace(
            width=2560, fatigue=dict(known or {}), season=SimpleNamespace(boosts=BOOSTS), aid_groups=[GROUP],
            heads=SimpleNamespace(all_names=lambda: []), next_frame=lambda: self, buff_title='',
            log_info=self.logs.append, capture=lambda tag: self.clicks.append(tag), ref_box=lambda box: box,
            read_page=lambda: Page(self.page), wait_page=self.wait_page, ocr=self.ocr,
            click_relative=self.click_relative, click_ref=self.click_ref, click=self.click,
            click_box=lambda box, after_sleep=0: self.click_relative(*AID_CONFIRM_POINT),
            clear_selection=lambda filled: self.selected.clear() or True, find_card_scrolling=self.find,
            probe_for=lambda name, names: False, read_fatigue=lambda frame, card, k: self.fatigue[card.name],
            confirm_list=self.confirm_list, close_list=self.close_list,
            handle_dialog=lambda confirm: self.clicks.append('确认框') or self.go(self.after.pop(0)) or True)
        task.aid_names = MatrixTask.aid_names
        for name in ('put_in', 'click_card', 'use_aid', 'fill_aid', 'drop_aid', 'check_aid', 'aid_not_full', 'keep_aid', 'take_aid_plan',
                     'settle_table_aids', 'with_table_aid'):
            setattr(task, name, getattr(MatrixTask, name).__get__(task))

    def go(self, page):
        self.page = page

    def wait_page(self, predicate, time_out=0):
        return Page(self.page) if predicate(Page(self.page)) else None

    def ocr(self, *_box, name='', **_kwargs):
        return [SimpleNamespace(name=self.uses, x=0, y=0, width=1, height=1)] if name == 'matrix_aid_left' else []

    def click_relative(self, x, y, after_sleep=0):
        if (x, y) == AID_CONFIRM_POINT:
            self.clicks.append('确认')
            self.go(self.after.pop(0))
        else:
            self.tab = BUFF_TAB_SPECIAL

    def click_ref(self, x, y, after_sleep=0):
        assert (x, y) == AID_CIRCLES[0]
        self.go(PAGE_LIST)

    def find(self, name, names):
        if name in self.missing:
            return None, self
        assert self.task.list_layout is AID_LIST  # 选献祭的列表没有页签, 高出一截
        self.current = name
        return SimpleNamespace(name=name, x=1, y=2, card_left=0, card_top=0, insufficient=self.fatigue[name] == 0,
                               selected=name in self.selected), self

    def click(self, x, y, after_sleep=0):
        self.selected.append(self.current)
        self.clicks.append(self.current)

    def confirm_list(self, back):
        self.go(back)
        return back == PAGE_BUFF

    def close_list(self, back):
        self.clicks.append('esc')
        self.go(back)

    def run(self, name='use_aid', *args):
        shown = lambda *_args: self.circles or tuple((self.selected + [None] * 3)[:3])  # noqa: E731
        with mock.patch.multiple('src.task.MatrixTask', buff_tab=lambda frame: self.tab, read_team_circles=shown,
                                 buff_confirm_enabled=lambda frame, spot: self.confirm,
                                 aid_in_slot=lambda frame: self.slot,
                                 card_boosted=lambda frame, left, top: self.current in self.boosted):
            return getattr(self.task, name)(*args)


class UseAidTest(unittest.TestCase):
    def failed(self, game, reason):
        """没用成: 没点「确认」, 三个人放回去照常上场, 留在增幅回路页接着选普通的卡。"""
        used, said = game.run()
        self.assertIs(used, False)
        self.assertIn(reason, said)
        self.assertNotIn('确认', game.clicks)
        self.assertEqual((game.task.aid_groups, game.page), ([], PAGE_BUFF))
        self.assertTrue(any('照常上场' in line for line in game.logs))

    def test_used(self):
        game = Game()
        self.assertEqual(game.run(), (True, ''))
        self.assertIs(game.task.list_layout, TOWER_LIST)  # 用完换回编队的
        self.assertEqual(game.clicks, [*GROUP, 'aid_ready', '确认'])
        self.assertEqual(game.task.aid_groups, [])
        self.assertEqual(game.task.fatigue, dict.fromkeys(GROUP, 0))  # 献祭了的后面不再挑

    def test_fatigue_must_be_full(self):
        """点选前照列表再读一次: 两点的只剩一点也不献祭; 读不出来、以前也没读到过的不献祭, 以前读到是满的照用。"""
        self.failed(Game(fatigue={'Rebecca': 1}), '丽贝卡疲劳不满(1/2)')
        self.failed(Game(fatigue={'Roccia': 0}), '洛可可疲劳用光了')
        self.failed(Game(fatigue={'Roccia': None}), '洛可可的疲劳没读出来')
        self.assertEqual(Game(fatigue={'Roccia': None}, known={'Roccia': 1}).run(), (True, ''))

    def test_boost_not_read(self):
        """卡上有金箭头(这期强化有他)却没读到强化: 可能多给了疲劳, 说不准满没满, 不献祭。"""
        self.failed(Game(boosted=('Roccia',)), '洛可可的共鸣者强化没读到')
        self.assertEqual(Game(boosted=('Rebecca',)).run(), (True, ''))

    def test_not_available(self):
        self.failed(Game(tab=None), '这期没有特殊回路')
        self.failed(Game(uses='剩余使用次数：0'), '次数用完了')
        self.failed(Game(missing=('Xiangliyao',)), '列表里没找到相里要')
        self.failed(Game(confirm=False), '「确认」点不了')

    def test_circles_checked(self):
        """选完看圆圈: 空一个、认成组外的人都不点确认; 认不出是谁的圆圈算对(列表里已经认过)。"""
        self.failed(Game(circles=('Roccia', 'Xiangliyao', None)), '圆圈里是 洛可可 / 相里要 / 空')
        self.failed(Game(circles=('Roccia', 'Xiangliyao', 'Hsin')), '心')
        self.assertEqual(Game(circles=('Roccia', UNKNOWN_MEMBER, 'Rebecca')).run(), (True, ''))

    def test_after_confirm(self):
        """点了确认: 弹确认框就点掉; 没回到编队页、方块还空着 = 不知道成没成, 停下(不再试, 也不再挑这三个人)。"""
        game = Game(after=(PAGE_DIALOG, PAGE_TEAM))
        self.assertEqual(game.run(), (True, ''))
        self.assertIn('确认框', game.clicks)
        for game in (Game(after=(PAGE_BUFF,)), Game(slot=False)):
            used, reason = game.run()
            self.assertIsNone(used)
            self.assertIn('点了确认', reason)
            self.assertEqual((game.clicks.count('确认'), game.task.aid_groups), (1, []))

    def test_left_over_is_freed(self):
        """方块里留着没打的算力支援(红底): 换成普通的卡, 三个人才放出来; 空的、装着普通的卡不动。"""
        def free(slot=True, selectable=(1, 2, 3, 4)):
            steps, state = [], {'page': PAGE_TEAM, 'pending': None}

            def click(x, y, after_sleep=0):
                state['pending'] = next((i for i, card in enumerate(BUFF_CARD_XS, 1) if card == x and i in selectable),
                                        None)
                steps.append(f'卡{BUFF_CARD_XS.index(x) + 1}')

            task = SimpleNamespace(
                next_frame=lambda: None, open_buffs=lambda: state.update(page=PAGE_BUFF) or True, click_relative=click,
                to_normal_buffs=lambda: steps.append('通常回路'),
                confirm_buff=lambda: state.update(page=PAGE_TEAM) or steps.append('确认'), log_info=lambda message: None,
                wait_page=lambda predicate, time_out=0: predicate(Page(state['page'])) or None,
                send_key=lambda key, after_sleep=0: steps.append(key))
            with mock.patch.multiple('src.task.MatrixTask', aid_in_slot=lambda frame: slot,
                                     buff_pending=lambda frame: state['pending']):
                MatrixTask.free_held_aid(task)
            return steps
        self.assertEqual(free(), ['通常回路', '卡1', '确认'])
        self.assertEqual(free(selectable=(2,)), ['通常回路', '卡1', '卡2', '确认'])
        self.assertEqual(free(selectable=()), ['通常回路', '卡1', '卡2', '卡3', '卡4', 'esc'])
        self.assertEqual(free(slot=False), [])

    def test_check_after_scan(self):
        """读完角色列表: 有人疲劳不满的那组整组不用(不换别人), 别的组留着。"""
        game = Game(known={'Rebecca': 1, 'Phoebe': 1})
        game.task.aid_groups = [GROUP, OTHERS]
        game.run('check_aid')
        self.assertEqual(game.task.aid_groups, [OTHERS])
        self.assertIn('丽贝卡疲劳不满', game.logs[0])

    def test_plan_taken_once(self):
        """弹窗里定的名单: 全自动分析真打奇点扩张才用, 拿一次就清掉。按配队表: 用配队表上选了的那几队的。"""
        def take(auto=True, sub=MATRIX_SINGULARITY, rehearsal=False, table=None):
            game = Game()
            game.task.__dict__.update(aid_plan=GROUP, auto=auto, sub=sub, CONFIG_REHEARSAL='只编队',
                                      config={'只编队': rehearsal}, table_aids=dict(table or {}))
            game.run('take_aid_plan')
            self.assertEqual(game.task.aid_plan, ())
            return game.task.aid_groups
        self.assertEqual(take(), [GROUP])
        self.assertEqual([take(auto=False), take(sub=MATRIX_STABLE), take(rehearsal=True)], [[], [], []])
        table = {7: GROUP, 3: OTHERS}
        self.assertEqual(take(table=table), [GROUP])  # 全自动分析不看配队表
        self.assertEqual([take(auto=False, table=table), take(auto=False, table=table, rehearsal=True)],
                         [[OTHERS, GROUP], []])

    def table_game(self):
        """按配队表: 第 3 队献祭 OTHERS, 第 7 队献祭 GROUP。"""
        game = Game()
        game.teams = {number: SimpleNamespace(label=number) for number in range(1, 9)}
        game.task.__dict__.update(table_aids={3: OTHERS, 7: GROUP}, aid_groups=[OTHERS, GROUP], table=game.teams)
        return game

    def test_table_row_uses_its_own_group(self):
        """按配队表: 轮到选了算力支援的那队才用, 用的是给它选的那三个人(不是留着的下一组); 那队上不了、换了别的队就放回去;
        后面的队提前上了照样带着。"""
        def job(number, team, manual=True):
            return MatrixJob(MATRIX_SINGULARITY, number, team, manual=manual)
        game = self.table_game()
        self.assertFalse(game.run('with_table_aid', job(2, game.teams[2])).aid)
        found = game.run('with_table_aid', job(7, object()))  # 手选的队不是配队表里的同一份
        self.assertEqual((found.aid, found.aid_group), (True, GROUP))
        self.assertEqual(game.run('use_aid', found.aid_group), (True, ''))
        self.assertEqual(game.clicks[:3], list(GROUP))
        self.assertEqual(game.task.aid_groups, [OTHERS])
        self.assertFalse(game.run('with_table_aid', job(7, object())).aid)  # 用过了
        game = self.table_game()
        self.assertFalse(game.run('with_table_aid', job(3, object(), manual=False)).aid)
        self.assertEqual(game.task.aid_groups, [GROUP])
        self.assertIn('第 3 队上不了', game.logs[0])
        self.assertEqual(game.run('with_table_aid', job(5, game.teams[7], manual=False)).aid_group, GROUP)

    def test_table_groups_not_needed(self):
        """打过的、这次打不到的队选的算力支援: 不留着人。"""
        for number, remaining, kept in ((1, None, [OTHERS, GROUP]), (4, None, [GROUP]), (1, 3, [OTHERS]), (4, 3, []),
                                        (3, 5, [OTHERS, GROUP])):
            game = self.table_game()
            game.task.remaining_teams = lambda index, left=remaining: left
            game.run('settle_table_aids', number, 1)
            self.assertEqual(game.task.aid_groups, kept)

    def test_pick_dialog(self):
        """配队表上挑献祭谁: 先勾上没排上队、最不亏的三个; 有别的用处的点不了; 选满才能确定; 上回选的还勾着。"""
        from PySide6.QtWidgets import QApplication, QWidget
        from src.gui.MatrixAidDialog import AidPickDialog
        self.app, self.host = QApplication.instance() or QApplication([]), QWidget()
        roster = owned(*GROUP, *OTHERS, 'ShoreKeeper')
        def show(picked=(), blocked=None, used=None):  # noqa: E306
            return AidPickDialog(self.host, '第 3 队', roster, roster.owned_classes(), picked, blocked, used)
        self.assertEqual(set(show().members), set(GROUP))
        dialog = show(blocked={'Roccia': '第 1 队手选了'}, used={'Rebecca': '第 2 队'})
        self.assertEqual(len(dialog.members), 3)
        self.assertFalse({'Roccia', 'Rebecca'} & set(dialog.members))
        self.assertFalse(dialog.tiles['Roccia'].isEnabled())
        self.assertIn('第 1 队手选了', dialog.tiles['Roccia'].toolTip())
        self.assertIn('现在排在第 2 队', dialog.tiles['Rebecca'].toolTip())
        dialog.tiles[dialog.members[0]].click()
        self.assertFalse(dialog.ok_button.isEnabled())
        dialog.tiles['Rebecca'].click()
        self.assertEqual((dialog.members[-1], dialog.ok_button.isEnabled()), ('Rebecca', True))
        self.assertTrue(dialog.tiles['Camellya'].isHidden())  # 没勾进用人的
        dialog.all_check.setChecked(True)
        self.assertFalse(dialog.tiles['Camellya'].isHidden())
        self.assertEqual(show(picked=OTHERS).members, OTHERS)

    def test_held_until_used(self):
        """留着献祭的人不排上场; 用了、不用了就不再挡着。"""
        task = SimpleNamespace(aid_groups=[GROUP], banned={'Lucy'}, levels={}, chosen=(), level_line=lambda: 90,
                               low_policy=lambda: '')
        self.assertEqual(MatrixTask.excluded(task), {'Lucy', *GROUP})
        task.aid_groups = []
        self.assertEqual(MatrixTask.excluded(task), {'Lucy'})

    def test_retry(self):
        """重打带着算力支援的位置: 方块里还有就照用, 空了不拿普通卡重打; 也不换别的队。"""
        game = Game()
        self.assertEqual(game.run('keep_aid'), (True, ''))
        self.assertEqual(game.task.buff_title, AID_TITLE)
        self.assertFalse(Game(slot=False).run('keep_aid')[0])
        slot = SimpleNamespace(label='第 5 队', attempts=[SimpleNamespace(card=AID_TITLE, expected=1.0)], jobs=['队'])
        task = SimpleNamespace(log_info=lambda message: None)
        self.assertEqual(MatrixTask.retry_target(task, 'swap', slot), (None, None))


class FakeAdvisor:
    boosts = BOOSTS

    def __init__(self, net=5000.0, spent=()):
        self.net, self.spent, self.roster = net, set(spent), owned(*GROUP, *OTHERS, 'ShoreKeeper')
        self.candidates = (*GROUP, *OTHERS, 'ShoreKeeper')

    def suggest(self, uses=1):
        members = tuple(name for name in self.candidates if name not in self.spent)[:3 * uses]
        return self.estimate(members) if len(members) == 3 * uses else None

    def estimate(self, members):
        return ma.AidEstimate(members, (('莉莉/锁暝/心', 6000.0),), self.net, 140000.0)


class DialogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def open(self, advisor, last=None):
        from PySide6.QtWidgets import QWidget
        from src.gui import MatrixAidDialog as module
        self.host = QWidget()
        task = SimpleNamespace(config={}, scanned=False, fatigue={}, start_progress=None, listed=set(), levels={},
                               aid_last=last)
        with mock.patch.object(module, 'load_advisor', lambda *_args: advisor):
            dialog = module.MatrixAidDialog(self.host, task)
            self.addCleanup(dialog.stop)
            self.wait(dialog)
        return dialog

    def wait(self, dialog):
        until = time.time() + 5
        while (dialog.busy or not dialog.jobs.empty()) and time.time() < until:
            self.app.processEvents()
            time.sleep(0.005)
        self.assertFalse(dialog.busy)

    def test_worthwhile_is_preselected(self):
        dialog = self.open(FakeAdvisor())
        self.assertEqual((dialog.uses, dialog.members), (1, GROUP))
        self.assertIn('估多 5000', dialog.status.text())
        dialog.uses_tabs.set_current('2')
        self.wait(dialog)
        self.assertEqual(dialog.members, GROUP + OTHERS)
        dialog.uses_tabs.set_current('0')  # 不用
        self.assertEqual((dialog.members, dialog.ok_button.isEnabled()), ((), True))

    def test_not_worthwhile_stays_off(self):
        """估着更低: 停在「不用」, 写明少多少; 玩家还是可以自己选。"""
        broken = FakeAdvisor()
        broken.estimate = lambda members: ma.AidEstimate(members, (), 5000.0, 140000.0, 1)
        dialog = self.open(broken)
        self.assertEqual((dialog.uses, '要拆 1 支现成的队' in dialog.status.text()), (0, True))
        dialog.uses_tabs.set_current('1')
        self.wait(dialog)
        self.assertIn('估多 5000 · 会拆 1 支现成的队', dialog.status.text())
        dialog = self.open(FakeAdvisor(net=1100.0))
        self.assertEqual((dialog.uses, dialog.status.text()), (0, '按你的角色估, 用不用总分差不多'))
        dialog = self.open(FakeAdvisor(net=-3000.0))
        self.assertEqual((dialog.uses, dialog.members), (0, ()))
        self.assertIn('估少 3000', dialog.status.text())
        dialog.uses_tabs.set_current('1')
        self.wait(dialog)
        self.assertEqual(dialog.members, GROUP)

    def test_pick_by_hand(self):
        """选满才能开始; 疲劳不满的点不了。"""
        dialog = self.open(FakeAdvisor(spent={'ShoreKeeper'}))
        self.assertFalse(dialog.tiles['ShoreKeeper'].isEnabled())
        self.assertTrue(dialog.tiles['Phoebe'].isEnabled())
        dialog.tiles['Rebecca'].click()
        self.assertFalse(dialog.ok_button.isEnabled())
        dialog.tiles['ShoreKeeper'].click()
        self.assertEqual(len(dialog.members), 2)
        dialog.tiles['Phoebe'].click()
        self.wait(dialog)
        self.assertEqual((dialog.members, dialog.ok_button.isEnabled()), (('Roccia', 'Xiangliyao', 'Phoebe'), True))

    def test_last_choice(self):
        """上一回定的先照着勾(定的不用也算); 里面有人疲劳用过了就重新建议。"""
        self.assertEqual(self.open(FakeAdvisor(), last=OTHERS).members, OTHERS)
        self.assertEqual(self.open(FakeAdvisor(), last=()).members, ())
        dialog = self.open(FakeAdvisor(spent={'Zani'}), last=OTHERS)
        self.assertEqual(dialog.members, GROUP)

    def test_when_to_ask(self):
        """只有全自动分析真打奇点扩张才问; 暂停着接着跑不问, 名单也不动。"""
        from src.gui import MatrixAidDialog as module

        def ask(auto=True, stable=True, config=None, **state):
            task = SimpleNamespace(enabled=False, paused=False, config=config or {}, aid_plan=GROUP)
            task.__dict__.update(state)
            with mock.patch.multiple(module, load_settings=dict, is_auto=lambda *_args: auto,
                                     matrix_stable=lambda _settings: stable):
                return module.needs_asking(task)
        self.assertTrue(ask())
        self.assertFalse(ask(auto=False))
        self.assertFalse(ask(enabled=True, paused=True))
        self.assertFalse(ask(config={MatrixTask.CONFIG_REHEARSAL: True}))
        stable = next(label for label, sub in module.SUB_CHOICES.items() if sub == MATRIX_STABLE)
        self.assertFalse(ask(config={MatrixTask.CONFIG_SUB: stable}))
        self.assertTrue(ask(stable=False, config={MatrixTask.CONFIG_SUB: stable}))  # 不打稳态: 改打奇点扩张

    def test_ask(self):
        """取消 = 不开始, 名单不动; 确定 = 放进 aid_plan; 不用问的清掉旧名单直接开始。"""
        from src.gui import MatrixAidDialog as module
        task = SimpleNamespace(enabled=False, paused=False, aid_plan=(), aid_last=None)
        dialog = SimpleNamespace(exec=lambda: False, members=GROUP, stop=lambda: None, deleteLater=lambda: None)
        with mock.patch.multiple(module, needs_asking=lambda _task: True, MatrixAidDialog=lambda *_args: dialog):
            self.assertFalse(module.ask_matrix_aid(task, None))
            self.assertEqual((task.aid_plan, task.aid_last), ((), None))
            dialog.exec = lambda: True
            self.assertTrue(module.ask_matrix_aid(task, None))
            self.assertEqual((task.aid_plan, task.aid_last), (GROUP, GROUP))
        with mock.patch.object(module, 'needs_asking', lambda _task: False):
            self.assertTrue(module.ask_matrix_aid(task, None))
        self.assertEqual(task.aid_plan, ())


if __name__ == '__main__':
    unittest.main()
