"""「自动打本」页: 不弹窗口建一页, 查深塔 / 矩阵 / 海墟三个页签共用一份用人、头像按屏幕倍率画、漂泊者四格、
深塔复写的设置和表格、「建议」那列、选人面板、选轴面板(只列这队的轴)、矩阵加队删队和打不打稳态、海墟的信物和上下半。

在 coco-ww 根目录跑:  python\\python.exe -X utf8 -m unittest tests.test_endgame_tab
"""
import os
import sys
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ok.util.config import Config  # noqa: E402
from src.char.BaseChar import Elements  # noqa: E402
from src.endgame.axis_catalog import (  # noqa: E402
    KIND_NATIVE, KIND_NORMAL, KIND_OWN, KIND_WHEELCHAIR, MODE_LABELS, MODE_MATRIX, MODE_TOWER, MODE_WASTES,
    SOURCE_NATIVE, SOURCE_WORKSHOP, AxisEntry,
)
from src.endgame.characters import ROVER, ROVER_FORMS  # noqa: E402
from src.endgame.matrix_buffs import save_titles, team_key  # noqa: E402
from src.endgame.planner import (  # noqa: E402
    COPY_NONE, COPY_TO_3, MATRIX_SINGULARITY, MATRIX_STABLE, NATIVE_PICK, WASTES_ENDLESS, CopiedRow, EmptySlot,
    TeamPick, axis_id, slot_id, team_value,
)
from src.endgame.roster import load_book  # noqa: E402

MODES = (MODE_TOWER, MODE_MATRIX, MODE_WASTES)


def native(*members, rover_form=None):
    return AxisEntry(members=tuple(sorted(members, key=str.casefold)), source=SOURCE_NATIVE, kind=KIND_NATIVE,
                     name='内置代码', modes=frozenset(MODE_LABELS), rover_form=rover_form)


def workshop(members, name, kind=KIND_WHEELCHAIR, author='楽山'):
    return AxisEntry(members=tuple(sorted(members, key=str.casefold)), source=SOURCE_WORKSHOP, kind=kind, name=name,
                     author=author, version='1.0.0', description=f'{name}\n一条测试用的轴, 说明写得够长',
                     modes=frozenset(MODE_LABELS))


class EndgameTabTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.saved_folder = Config.config_folder
        Config.config_folder = self.temp.name
        # 增幅回路卡名、海墟本期金色信物和怪的抗性的缓存也放临时目录(别读到这台机器上打本时存的)
        for target, name in (('src.endgame.matrix_buffs.BUFF_CACHE', 'matrix_buffs.json'),
                             ('src.endgame.wastes_tokens.CACHE_FILE', 'wastes_tokens.json'),
                             ('src.endgame.wastes_run.RESIST_FILE', 'wastes_levels.json')):
            cache = mock.patch(target, Path(self.temp.name) / name)
            cache.start()
            self.addCleanup(cache.stop)

    def tearDown(self):
        Config.config_folder = self.saved_folder
        self.temp.cleanup()

    def make_tab(self):
        from src.gui.EndgameTab import EndgameTab
        tab = EndgameTab()
        self.addCleanup(tab.deleteLater)
        return tab

    @staticmethod
    def use(tab, *names):
        """用人里勾上这些人(测试里省得一格格点)。"""
        for name in names:
            tab.book.set_used(name)
        tab._refresh_roster_view()

    def test_heads_are_drawn_at_screen_ratio(self):
        from src.gui import EndgameTab as page
        head = page.head_pixmap('Hsin', 32, 1.5)
        self.assertEqual((head.width(), head.height()), (48, 48))
        self.assertAlmostEqual(head.devicePixelRatio(), 1.5)
        strip = page.team_strip(('Hsin', 'Rover', 'Suisui'), Elements.ELECTRIC, 2.0)
        width = page.TEAM_HEAD_SIZE * 3 + page.TEAM_HEAD_GAP * 2
        self.assertEqual((strip.width(), strip.height()), (width * 2, page.TEAM_HEAD_SIZE * 2))
        self.assertIsNot(page.head_pixmap('Rover', 32, 2.0, Elements.WIND), page.head_pixmap('Rover', 32, 2.0))

    def test_roster_card(self):
        from PySide6.QtWidgets import QAbstractButton
        tab = self.make_tab()
        texts = [button.text() for button in tab.findChildren(QAbstractButton)]
        self.assertNotIn('从游戏识别', texts)
        self.assertEqual([key for key in tab.tiles if isinstance(key, tuple)], [(ROVER, form) for form in ROVER_FORMS])
        self.assertNotIn(ROVER, tab.tiles)
        self.assertEqual(tab._current_mode(), MODE_TOWER)
        # 点掉暗主、点上椿, 给雷主填 2 链
        tab.tiles[(ROVER, Elements.HAVOC)].button.setChecked(False)
        tab.tiles['Camellya'].button.setChecked(True)
        tab.tiles[(ROVER, Elements.ELECTRIC)].chain_combo.setCurrentIndex(3)
        self.assertFalse(tab.book.uses(ROVER, Elements.HAVOC))
        self.assertTrue(tab.book.uses('Camellya'))
        self.assertEqual(tab.book.chain(ROVER, Elements.ELECTRIC), 2)
        self.assertTrue(tab.roster_summary.text().startswith('用 1 个角色 + 漂泊者 3 种形态'), tab.roster_summary.text())
        tab._set_all_owned(False)  # 清空: 漂泊者、命座都不动
        self.assertEqual(tab.book.members, set())
        self.assertEqual(len(tab._roster().owned_rover_forms()), 3)
        self.assertEqual(tab.book.chain(ROVER, Elements.ELECTRIC), 2)
        self.assertIn('还有 2 个没填命座', tab.roster_summary.text())  # 光主、风主没填

    def test_modes_share_roster(self):
        """三个页签共用一份用人(用谁、命座; 换页签不用重选), 两个开关各存各的; 开打的卡片只在自己的页签。"""
        tab = self.make_tab()
        self.assertEqual(tab.mode_tabs.keys(), list(MODES))
        self.assertFalse(tab.tower_card.isHidden())
        self.assertTrue(tab.matrix_card.isHidden())
        tab.catalog = [native('Hsin', 'Lily', 'Suoming')]
        for name in ('Hsin', 'Lily', 'Suoming'):  # 在深塔页签勾的
            tab.tiles[name].button.setChecked(True)
        tab.tiles['Hsin'].chain_combo.setCurrentIndex(3)  # 心 2 链
        tab.generic_check.setChecked(False)
        tab.mode_tabs.set_current(MODE_MATRIX)
        self.assertEqual(tab.options['mode'], MODE_MATRIX)
        self.assertTrue(tab.tiles['Hsin'].button.isChecked())  # 矩阵照样用, 不用重选
        self.assertEqual(tab.tiles['Hsin'].chain_combo.currentIndex(), 3)
        self.assertTrue(tab.tiles['Hsin'].chain_combo.isEnabled())
        self.assertTrue(tab.roster_summary.text().startswith('用 3 个角色'), tab.roster_summary.text())
        self.assertTrue(tab.generic_check.isChecked())  # 矩阵的开关没改过
        self.assertTrue(tab.tower_card.isHidden())
        self.assertFalse(tab.matrix_card.isHidden())
        tab.tiles['Yangyang'].button.setChecked(True)  # 在矩阵页签勾的, 深塔、海墟也用
        tab.advanced_check.setChecked(True)
        self.assertTrue(tab.wastes_box.isHidden())  # 打哪几层: 只有海墟有
        tab.mode_tabs.set_current(MODE_WASTES)  # 海墟下半也用轴: 工坊那几个按钮都在; 开打卡片换成自动海墟
        for widget in (tab.tower_card, tab.matrix_card):
            self.assertTrue(widget.isHidden())
        for widget in (tab.wastes_card, tab.wastes_box, tab.advanced_check, tab.generic_check, tab.refresh_button,
                       tab.download_button):
            self.assertFalse(widget.isHidden())
        self.assertTrue(tab.tiles['Yangyang'].button.isChecked())
        tab.mode_tabs.set_current(MODE_TOWER)
        self.assertTrue(tab.tiles['Hsin'].button.isChecked())
        self.assertTrue(tab.tiles['Yangyang'].button.isChecked())
        self.assertFalse(tab.advanced_check.isHidden())
        self.assertEqual((tab.advanced_check.isChecked(), tab.generic_check.isChecked()), (False, False))
        self.assertEqual(tab.options['mode_options'], {MODE_TOWER: {'allow_advanced': False, 'allow_generic': False},
                                                       MODE_MATRIX: {'allow_advanced': True, 'allow_generic': True}})
        # 三个本配队用的是同一份人: 深塔页签勾的心锁莉, 矩阵、海墟也排得上
        for mode in MODES:
            tab.mode_tabs.set_current(mode)
            self.assertTrue(any(isinstance(row, TeamPick) and row.entry.members == ('Hsin', 'Lily', 'Suoming')
                                for row in tab.plan.rows), mode)
        tab._save_and_replan()  # 平时改完 0.3 秒自己存
        book = load_book()
        self.assertEqual(book.members, {'Hsin', 'Lily', 'Suoming', 'Yangyang'})
        self.assertEqual(book.chains, {'Hsin': 2})
        # 复写的层上期谁打的: 用人里勾的都能选
        self.assertEqual({name for name, _title, _icon in tab._member_choices()},
                         {'Hsin', 'Lily', 'Suoming', 'Yangyang', ROVER})
        # 下次打开停在上次的页签
        tab.mode_tabs.set_current(MODE_MATRIX)
        self.assertEqual(self.make_tab()._current_mode(), MODE_MATRIX)

    def test_matrix_template_options(self):
        """自动矩阵: 低于几级算没练、没练的用模板还是不上、另外点名用模板的人, 都存在矩阵任务自己的设置里。"""
        from types import SimpleNamespace
        from src.endgame.matrix_run import LOW_SKIP, LOW_TEMPLATE
        from src.task.MatrixTask import MatrixTask
        tab = self.make_tab()
        task = SimpleNamespace(config={MatrixTask.CONFIG_LEVEL: 80, MatrixTask.CONFIG_LOW: LOW_SKIP,
                                       MatrixTask.CONFIG_TEMPLATES: '秧秧'}, info={})
        tab._task_of = lambda cls: task if cls is MatrixTask else None
        tab._sync_matrix_options()
        self.assertTrue(tab.matrix_level_box.isEnabled())
        self.assertEqual(tab.matrix_level_box.value(), 80)
        self.assertEqual(tab.matrix_low_combo.currentText(), LOW_SKIP)
        self.assertEqual(tab.matrix_template_edit.text(), '秧秧')
        tab.matrix_level_box.setValue(70)
        tab.matrix_low_combo.setCurrentText(LOW_TEMPLATE)
        tab.matrix_template_edit.setText('秧秧, 桃祈')
        tab.matrix_template_edit.editingFinished.emit()
        self.assertEqual(task.config[MatrixTask.CONFIG_LEVEL], 70)
        self.assertEqual(task.config[MatrixTask.CONFIG_LOW], LOW_TEMPLATE)
        self.assertEqual(task.config[MatrixTask.CONFIG_TEMPLATES], '秧秧, 桃祈')
        task.config = {}  # 新装的: 都是默认
        tab._sync_matrix_options()
        self.assertEqual((tab.matrix_level_box.value(), tab.matrix_low_combo.currentText()), (90, LOW_TEMPLATE))

    def test_style_per_mode(self):
        """打法每个本各选各的: 全自动分析的配队表不看手选(手选的留着, 换回按配队表又用上), 点格子不开选人面板,
        「全部改回自动」、矩阵加队藏起来; 自动打那张卡的说明跟着换; 全自动分析的矩阵不看增幅、
        避开怪抗(12-31 用户: 都按自己的推理来)。"""
        from src.endgame.settings import STYLE_AUTO, STYLE_PLAN, mode_style, style_from_label, style_label
        from src.gui.EndgameTab import BUFF_COLUMN, RUN_CAPTIONS, TEAM_COLUMN
        teams = [('Hsin', 'Lily', 'Suoming'), ('Aemeath', 'Linnai', 'Mornye'), ('Lucy', 'Rebecca', 'Verina')]
        tab = self.make_tab()
        self.use(tab, *(name for team in teams for name in team))
        tab.catalog = [native(*team) for team in teams]
        self.enterContext(mock.patch.multiple('src.endgame.planner', generic_entries=lambda _roster: [],
                                              fill_teams=lambda *_args, **_kwargs: []))  # 只排这三支现成的队
        tab.mode_tabs.set_current(MODE_MATRIX)

        def row_of(key):
            return next(row for row in tab.plan.rows if row.key == key)

        first = next(row for row in tab.plan.rows if isinstance(row, TeamPick) and row.key[1] == MATRIX_SINGULARITY)
        other = next(team for team in teams if set(team) != set(first.entry.members))
        slot = slot_id(first.key)
        tab.options['manual_teams'] = {slot: team_value(other)}
        tab._replan()
        self.assertEqual(set(row_of(first.key).entry.members), set(other))

        def slot_text():
            return tab.plan_table.item(tab.plan.rows.index(row_of(first.key)), 0).text()

        self.assertIn('(手选)', slot_text())
        self.assertEqual(tab.style_combo.currentText(), STYLE_PLAN)
        self.assertFalse(any(widget.isHidden() for widget in tab.matrix_plan_widgets))
        tab.options['matrix_buffs'] = {team_key(MATRIX_SINGULARITY, first.entry.members): 2}

        def buff_cell():
            return tab.plan_table.cellWidget(tab.plan.rows.index(row_of(first.key)), BUFF_COLUMN)

        self.assertTrue(buff_cell().isEnabled())
        self.assertEqual(tab.matrix_caption.text(), RUN_CAPTIONS[MODE_MATRIX][STYLE_PLAN])
        # 下拉里全自动分析标着「测试」, 存盘的还是原来的值
        self.assertIn('测试', style_label(STYLE_AUTO))
        self.assertEqual(style_from_label(style_label(STYLE_AUTO)), STYLE_AUTO)
        self.assertIsNone(style_from_label('全自动分析'))
        tab.style_combo.setCurrentText(style_label(STYLE_AUTO))
        self.assertEqual(mode_style(tab.options, MODE_MATRIX), STYLE_AUTO)
        self.assertEqual(set(row_of(first.key).entry.members), set(first.entry.members))  # 不看手选的
        self.assertNotIn('(手选)', slot_text())
        self.assertEqual(tab.options['manual_teams'], {slot: team_value(other)})  # 手选的留着
        self.assertTrue(tab.auto_button.isHidden())
        self.assertTrue(tab.advanced_check.isHidden() and tab.generic_check.isHidden())  # 这两个开关全自动不看
        self.assertTrue(tab.add_team_buttons[MATRIX_SINGULARITY].isHidden())
        self.assertTrue(all(widget.isHidden() for widget in tab.matrix_plan_widgets))
        self.assertEqual((buff_cell().currentText(), buff_cell().isEnabled()), ('自动', False))  # 手选的增幅也不看
        self.assertEqual(list(tab.options['matrix_buffs'].values()), [2])  # 留着, 换回按配队表又用上
        self.assertEqual(tab.matrix_caption.text(), RUN_CAPTIONS[MODE_MATRIX][STYLE_AUTO])
        with mock.patch('src.gui.EndgameTab.show_toast') as toast, \
                mock.patch.object(tab.team_picker, 'open_for') as opened:
            tab.plan_table.cellWidget(tab.plan.rows.index(row_of(first.key)), TEAM_COLUMN).showPopup()
        toast.assert_called_once()
        opened.assert_not_called()
        # 别的本还是按配队表
        tab.mode_tabs.set_current(MODE_TOWER)
        self.assertEqual(tab.style_combo.currentText(), STYLE_PLAN)
        self.assertFalse(tab.auto_button.isHidden())
        self.assertFalse(tab.advanced_check.isHidden() or tab.generic_check.isHidden())
        self.assertEqual(tab.tower_caption.text(), RUN_CAPTIONS[MODE_TOWER][STYLE_PLAN])
        # 矩阵换回按配队表: 手选的又用上
        tab.mode_tabs.set_current(MODE_MATRIX)
        self.assertEqual(tab.style_combo.currentText(), style_label(STYLE_AUTO))
        tab.style_combo.setCurrentText(STYLE_PLAN)
        self.assertEqual(set(row_of(first.key).entry.members), set(other))
        self.assertFalse(tab.add_team_buttons[MATRIX_SINGULARITY].isHidden())

    def test_tower_copy_rows(self):
        tab = self.make_tab()
        self.use(tab, 'Hsin', 'Suisui', 'Lily', 'Suoming', 'ShoreKeeper', 'Galbrena', 'Qiuyuan', 'Lucy', 'Rebecca',
                 'Verina', 'Mornye', 'Aemeath', 'Linnai')
        tab.catalog = [native('Hsin', 'Rover', 'Suisui', rover_form=Elements.ELECTRIC),
                       native('Hsin', 'Lily', 'Suoming'), native('Galbrena', 'Qiuyuan', 'ShoreKeeper'),
                       native('Lucy', 'Rebecca', 'Verina'), native('Aemeath', 'Linnai', 'Mornye')]
        self.assertEqual(tab._tower_copy(), COPY_TO_3)  # 默认: 残响、回音之塔 1~3 层已复写
        tab._replan()
        copied = [row for row in tab.plan.rows if isinstance(row, CopiedRow)]
        self.assertEqual([row.slot for row in copied], ['残响之塔 1~3 层', '回音之塔 1~3 层'])
        self.assertEqual(tab.plan_table.rowCount(), len(tab.plan.rows))
        from src.gui.EndgameTab import AXIS_COLUMN, HINT_COLUMN, TEAM_COLUMN
        self.assertEqual(tab.plan_table.item(0, AXIS_COLUMN).text(), '复写(不用打)')
        self.assertEqual((tab.plan_table.item(0, TEAM_COLUMN).text(), tab.plan_table.item(0, HINT_COLUMN).text()),
                         ('没填', '没填复写的队, 这几层的疲劳没算'))
        # 填残响之塔复写的队: 存进选项, 配队照填的扣
        picker = tab.copy_pickers[('left', None)]
        for combo, name in zip(picker.combos, ('Lucy', 'Rebecca', 'Verina')):
            combo.setCurrentIndex(combo.findData(name))
        self.assertEqual(tab.options['copy_teams']['left']['3'], ['Lucy', 'Rebecca', 'Verina'])
        left = next(row for row in tab.plan.rows if isinstance(row, CopiedRow) and row.key[1] == 'left')
        self.assertEqual(set(left.members), {'Lucy', 'Rebecca', 'Verina'})
        # 只填第二个框: 按位置存, 刷新后人还在第二个框里
        right = tab.copy_pickers[('right', None)]
        right.combos[1].setCurrentIndex(right.combos[1].findData('Aemeath'))
        self.app.processEvents()
        self.assertEqual(tab.options['copy_teams']['right']['1'], [None, 'Aemeath', None])
        self.assertEqual(right.combos[1].currentData(), 'Aemeath')
        self.assertIsNone(right.combos[0].currentData())
        # 全部重打: 12 层都排, 复写的设置藏起来
        tab.copy_combo.setCurrentIndex(2)
        self.assertEqual(tab._tower_copy(), COPY_NONE)
        self.assertEqual(len(tab.plan.rows), 12)
        self.assertTrue(picker.isHidden())

    def test_rover_form_shows_in_team_names(self):
        from src.gui.EndgameTab import AXIS_COLUMN, TEAM_COLUMN
        tab = self.make_tab()
        self.use(tab, 'Hsin', 'Suisui')
        tab.catalog = [native('Hsin', 'Rover', 'Suisui', rover_form=Elements.ELECTRIC)]
        tab.mode_tabs.set_current(MODE_MATRIX)  # 矩阵: 没有复写那些行
        texts = [tab.plan_table.cellWidget(row, TEAM_COLUMN).currentText() for row in range(tab.plan_table.rowCount())]
        self.assertTrue(any('雷主' in text for text in texts), texts)
        row = next(row for row, text in enumerate(texts) if '雷主' in text)
        self.assertEqual(tab.plan_table.cellWidget(row, AXIS_COLUMN).tag(), '')  # 轴名就是「内置代码」, 不再标一遍

    def test_issue_icon_axis_tag_and_table_height(self):
        """重人的两行位置那格带图标、悬停写着问题, 没问题的行没有; 轴那格右边写类别和要不要下载;
        表有几行就多高, 里面不用上下滚。"""
        from src.gui.EndgameTab import AXIS_COLUMN, SLOT_COLUMN
        tab = self.make_tab()
        team, other = ('Hsin', 'Lily', 'Suoming'), ('Aemeath', 'Linnai', 'Mornye')
        self.use(tab, *team, *other)
        tab.catalog = [replace(workshop(team, '心锁莉轮椅轴'), code='x'), native(*team), native(*other)]
        tab.mode_tabs.set_current(MODE_MATRIX)
        tab.options['matrix_teams'] = {MATRIX_SINGULARITY: 3}
        slots = [slot_id((MODE_MATRIX, MATRIX_SINGULARITY, number)) for number in (1, 2)]
        tab.options['manual_teams'] = {slot: team_value(team) for slot in slots}
        tab.resize(1400, 860)
        tab._replan()
        table = tab.plan_table
        flagged = [row for row, item in enumerate(tab.plan.rows) if getattr(item, 'issues', ())]
        self.assertTrue(flagged)
        for row, item in enumerate(tab.plan.rows):
            cell = table.item(row, SLOT_COLUMN)
            self.assertEqual(cell.icon().isNull(), row not in flagged)
            if row in flagged:
                self.assertIn(item.issues[0], cell.toolTip())
        tags = {table.cellWidget(row, AXIS_COLUMN).tag() for row, item in enumerate(tab.plan.rows)
                if isinstance(item, TeamPick) and item.entry.runs_custom_code}
        self.assertEqual(tags, {'轮椅 · 要下载'})
        with mock.patch.object(tab, '_sync_workshop'):  # 显示时会联网拉工坊索引
            tab.show()
        self.app.processEvents()
        self.assertEqual(table.verticalScrollBar().maximum(), 0)
        self.assertLess(table.height(), 60 * (table.rowCount() + 2))

    def test_matrix_buff_per_team(self):
        """矩阵每队一格「增幅」: 卡名是打本时读到的; 选了按队里的人存(读到过卡名存卡名), 换期对不上的标出来;
        别的玩法不显示这列。"""
        from src.gui.EndgameTab import BUFF_COLUMN
        save_titles(MATRIX_SINGULARITY, ('通用强化', '异常效应强化', '基础伤害强化', '谐度破坏强化'))
        tab = self.make_tab()
        self.use(tab, 'Hsin', 'Lily', 'Suoming', 'Aemeath', 'Linnai', 'Mornye')
        tab.catalog = [native('Hsin', 'Lily', 'Suoming'), native('Aemeath', 'Linnai', 'Mornye')]
        self.assertTrue(tab.plan_table.isColumnHidden(BUFF_COLUMN))  # 深塔页签
        tab.mode_tabs.set_current(MODE_MATRIX)
        tab.generic_check.setChecked(False)
        tab.stable_check.setChecked(True)  # 稳态默认不打; 这里要看稳态那几格
        self.assertFalse(tab.plan_table.isColumnHidden(BUFF_COLUMN))

        def cell(sub, member='Aemeath'):
            row = next(row for row, item in enumerate(tab.plan.rows)
                       if isinstance(item, TeamPick) and item.key[1] == sub and member in item.entry.members)
            return tab.plan_table.cellWidget(row, BUFF_COLUMN)

        combo = cell(MATRIX_SINGULARITY)
        self.assertEqual([combo.itemText(index) for index in range(combo.count())],
                         ['默认', '1 通用强化', '2 异常效应强化', '3 基础伤害强化', '4 谐度破坏强化', '算力支援…'])
        self.assertEqual(combo.currentIndex(), 0)
        combo.setCurrentIndex(4)
        key = team_key(MATRIX_SINGULARITY, ('Aemeath', 'Linnai', 'Mornye'))
        self.assertEqual(tab.options['matrix_buffs'], {key: '谐度破坏强化'})
        tab._replan()  # 表重建后还是它; 别的队还是默认
        self.assertEqual(cell(MATRIX_SINGULARITY).currentText(), '4 谐度破坏强化')
        self.assertEqual(cell(MATRIX_SINGULARITY, 'Hsin').currentText(), '默认')
        # 稳态协议另存; 没读过它的卡名: 只写第几个, 存位置
        stable = cell(MATRIX_STABLE)
        self.assertEqual((stable.currentIndex(), stable.itemText(1)), (0, '第 1 个'))
        self.assertEqual(stable.count(), 5)  # 算力支援只有奇点扩张有
        stable.setCurrentIndex(2)
        self.assertEqual(tab.options['matrix_buffs'][team_key(MATRIX_STABLE, ('Aemeath', 'Linnai', 'Mornye'))], 2)
        # 换期了存的卡名这期没有: 标出来(打的时候用默认); 改回默认就删掉
        tab.options['matrix_buffs'] = {key: '旧的强化'}
        tab._replan()
        combo = cell(MATRIX_SINGULARITY)
        self.assertEqual(combo.currentText(), '旧的强化(这期没有)')
        combo.setCurrentIndex(0)
        self.assertEqual(tab.options['matrix_buffs'], {})

    def matrix_tab(self, teams, *extra):
        """矩阵页签, 只排奇点扩张, 只有这几支内置队; extra = 另外勾上的人。"""
        tab = self.make_tab()
        self.use(tab, *(name for team in teams for name in team), *extra)
        tab.catalog = [native(*team) for team in teams]
        tab.mode_tabs.set_current(MODE_MATRIX)
        tab.generic_check.setChecked(False)
        return tab

    @staticmethod
    def members_in(tab):
        return [row.entry.members if isinstance(row, TeamPick) else None for row in tab.plan.rows]

    def test_matrix_aid_per_team(self):
        """「增幅」选算力支援: 弹窗挑三个人, 存在这个位置上, 这队记成手选, 献祭的人不再排进别的队、选人面板标出来;
        取消退回原来那项; 每期两次; 改选普通的卡、交回自动、删队、全部改回自动都跟着清; 全自动分析没有这一项。"""
        from src.gui import EndgameTab as page
        teams = [('Hsin', 'Lily', 'Suoming'), ('Aemeath', 'Linnai', 'Mornye'), ('Lucy', 'Rebecca', 'Verina')]
        tab = self.matrix_tab(teams, 'Roccia', 'Xiangliyao', 'Phoebe', 'Brant', 'Zani')
        last = next(index for index, row in enumerate(tab.plan.rows) if 'Rebecca' in row.entry.members)
        self.assertEqual(len(tab.plan.rows), 3)
        asked = []

        def choose(row, names):
            """点第 row 行「增幅」的算力支援, 弹窗里挑 names(空 = 取消)。"""
            def ask(_plan, item):
                asked.append(item.key[2])
                return tuple(names)
            combo = tab.plan_table.cellWidget(row, page.BUFF_COLUMN)
            index = combo.findData(page.AID_CHOICE)
            with mock.patch.object(tab, '_ask_aid', ask):
                combo.setCurrentIndex(index)
                combo.activated.emit(index)
                self.app.processEvents()
            return tab.plan_table.cellWidget(row, page.BUFF_COLUMN)

        first = 0 if last else 1
        slot = f'matrix|singularity|{first + 1}'
        group = ('Roccia', 'Xiangliyao', 'Rebecca')
        combo = choose(first, ())
        self.assertEqual((combo.currentText(), tab.options['matrix_aids']), ('默认', {}))
        combo = choose(first, group)
        self.assertEqual((combo.currentText(), tab.options['matrix_aids']), ('算力支援', {slot: list(group)}))
        self.assertIn('献祭洛可可、相里要、丽贝卡', combo.toolTip())
        self.assertIn(slot, tab.options['manual_teams'])
        self.assertEqual([names for names in self.members_in(tab) if names and 'Rebecca' in names], [])
        self.assertIn('给第', tab._used_elsewhere(tab.plan, tab.plan.rows[first].key)['Roccia'])
        choose(first, ('Roccia', 'Xiangliyao', 'Phoebe'))  # 再点一次换人
        self.assertEqual((asked, tab.options['matrix_aids']),
                         ([first + 1] * 3, {slot: ['Roccia', 'Xiangliyao', 'Phoebe']}))
        # 改选普通的卡: 不献祭了, 队还是手选的
        tab.plan_table.cellWidget(first, page.BUFF_COLUMN).setCurrentIndex(2)
        self.app.processEvents()
        self.assertEqual((tab.options['matrix_aids'], list(tab.options['matrix_buffs'].values())), ({}, [2]))
        self.assertEqual(tab.plan_table.cellWidget(first, page.BUFF_COLUMN).currentText(), '第 2 个')
        # 交回自动、全部改回自动
        for clear in (lambda: tab._on_team_chosen(tab.plan.rows[first].key, ''), tab._clear_manual):
            choose(first, group)
            self.assertTrue(tab.options['matrix_aids'])
            clear()
            self.app.processEvents()
            self.assertEqual((tab.options['matrix_aids'], tab.options['manual_teams']), ({}, {}))
        # 两次用完了: 第三队不弹窗
        choose(0, ('Roccia', 'Xiangliyao', 'Phoebe'))
        choose(1, ('Brant', 'Zani', 'Camellya'))
        with mock.patch.object(page, 'show_toast') as toast:
            self.assertEqual(tab._ask_aid(tab.plan, tab.plan.rows[2]), ())
        self.assertIn('第 1、2 队已经选了', toast.call_args.args[1])
        # 删掉第 1 队: 第 2 队的往前挪
        tab._on_team_removed(tab.plan.rows[0].key)
        self.app.processEvents()
        self.assertEqual(tab.options['matrix_aids'], {'matrix|singularity|1': ['Brant', 'Zani', 'Camellya']})
        tab.style_combo.setCurrentIndex(1)
        self.assertEqual(tab.plan.aids, {})
        self.assertEqual(tab.plan_table.cellWidget(0, page.BUFF_COLUMN).findData(page.AID_CHOICE), -1)
        self.assertTrue(tab.options['matrix_aids'])  # 换回来还在

    def test_matrix_aid_clash(self):
        """手选的队里有要献祭的人: 提示里标出来。"""
        teams = [('Hsin', 'Lily', 'Suoming'), ('Lucy', 'Rebecca', 'Verina')]
        tab = self.matrix_tab(teams, 'Roccia', 'Xiangliyao')
        tab.options['manual_teams'] = {f'matrix|singularity|{index}': team_value(team)
                                       for index, team in enumerate(teams, start=1)}
        tab.options['matrix_aids'] = {'matrix|singularity|1': ['Roccia', 'Xiangliyao', 'Rebecca']}
        tab._replan()
        self.assertEqual(tab.plan.rows[0].issues, ())
        self.assertEqual(tab.plan.rows[1].issues, ('丽贝卡要给第 1 队献祭',))

    def test_follow_the_workshop(self):
        """打开这页在后台拉工坊索引: 内容变了就重读目录; 没变、正在拉、正在自动打的时候不动。"""
        tab = self.matrix_tab([('Hsin', 'Lily', 'Suoming')])
        stamp, works, running = ['旧'], [], []
        tab.catalog_stamp, tab.catalog_loading, tab.busy = '旧', False, False
        with mock.patch.object(tab, '_load_catalog') as load, \
                mock.patch.object(tab, '_run_in_background', lambda work, done: works.append((work, done))), \
                mock.patch.object(tab, '_matrix_task', lambda: 'matrix'), \
                mock.patch('ok.ui.qt.tasks.tasks_page.task_active', lambda task: task in running), \
                mock.patch('src.gui.EndgameTab.workshop_cache_stamp', lambda: stamp[0]):
            tab._sync_workshop()
            tab._sync_workshop()  # 还没拉完
            self.assertEqual(len(works), 1)
            works[0][1](None, None)
            load.assert_not_called()
            tab._sync_workshop()
            stamp[0] = '新'
            works[1][1](None, None)
            load.assert_called_once()
            running.append('matrix')
            tab._sync_workshop()
            self.assertEqual(len(works), 2)

    def test_matrix_drag_rows(self):
        """按住一行拖到别的位置: 人、轴、算力支援跟着走, 中间的顺着挪, 别的行不变; 只在同一个子模式里;
        能拖的行画成卡片, 鼠标移上去整行亮; 下拉短按照常弹开; 全自动分析、别的玩法不能拖。"""
        from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        from src.gui.EndgameTab import AXIS_COLUMN, BUFF_COLUMN, SLOT_COLUMN, TEAM_COLUMN
        teams = [('Hsin', 'Lily', 'Suoming'), ('Aemeath', 'Linnai', 'Mornye'), ('Lucy', 'Rebecca', 'Verina'),
                 ('Camellya', 'Sanhua', 'Baizhi')]
        tab = self.matrix_tab(teams, 'Roccia', 'Xiangliyao', 'Phoebe')
        tab.resize(1500, 900)
        with mock.patch.object(tab, '_load_catalog'), mock.patch.object(tab, '_sync_workshop'):  # 显示时会读这台机器上的轴目录、联网
            tab.show()
        self.addCleanup(tab.hide)
        self.app.processEvents()
        table = tab.plan_table
        self.assertIn('拖动', table.item(0, SLOT_COLUMN).toolTip())

        def send(widget, kind, position, buttons=Qt.MouseButton.LeftButton):
            button = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseMove else Qt.MouseButton.LeftButton
            self.app.sendEvent(widget, QMouseEvent(kind, QPointF(widget.mapFromGlobal(position)), QPointF(position),
                                                   button, buttons, Qt.KeyboardModifier.NoModifier))

        def center(row):
            y = table.rowViewportPosition(row) + table.rowHeight(row) // 2
            return table.viewport().mapToGlobal(QPoint(30, y))

        def settle():
            until = time.time() + 5
            while tab.row_drag.dragging and time.time() < until:  # 卡片滑到位才换数据
                self.app.processEvents()
                time.sleep(0.002)
            self.assertFalse(tab.row_drag.dragging)

        def drag(source, target, widget=None, release=True):
            widget = widget or table.viewport()
            send(widget, QEvent.Type.MouseButtonPress, center(source))
            tab.row_drag._begin()  # 按够时间了
            send(widget, QEvent.Type.MouseMove, center(target))
            if release:
                send(widget, QEvent.Type.MouseButtonRelease, center(target), Qt.MouseButton.NoButton)
                settle()

        self.assertTrue(tab.row_drag.cards)
        send(table.viewport(), QEvent.Type.MouseMove, center(1), Qt.MouseButton.NoButton)
        self.assertEqual((tab.row_drag.hover, table.viewport().cursor().shape()), (1, Qt.CursorShape.OpenHandCursor))
        self.app.sendEvent(table.viewport(), QEvent(QEvent.Type.Leave))
        self.assertEqual(tab.row_drag.hover, -1)
        before = self.members_in(tab)
        self.assertEqual(len(before), 4)
        tab.options['manual_teams'] = {'matrix|singularity|1': team_value(before[0])}
        tab.options['manual_picks'] = {'matrix|singularity|1': NATIVE_PICK}
        tab.options['matrix_aids'] = {'matrix|singularity|1': ['Roccia', 'Xiangliyao', 'Phoebe']}
        tab._replan()
        self.assertEqual(self.members_in(tab), before)
        drag(0, 2, table.cellWidget(0, TEAM_COLUMN))  # 按在下拉上拖
        self.assertFalse(tab.team_picker.isVisible())
        self.assertEqual(self.members_in(tab), [before[1], before[2], before[0], before[3]])
        self.assertEqual(tab.options['manual_picks'], {'matrix|singularity|3': NATIVE_PICK})
        self.assertEqual(tab.options['matrix_aids'], {'matrix|singularity|3': ['Roccia', 'Xiangliyao', 'Phoebe']})
        self.assertEqual(set(tab.options['manual_teams']), {f'matrix|singularity|{number}' for number in (1, 2, 3)})
        drag(3, 0)  # 按在格子上往上拖
        self.assertEqual(self.members_in(tab), [before[3], before[1], before[2], before[0]])
        self.assertEqual(list(tab.options['matrix_aids']), ['matrix|singularity|4'])
        # Esc 不挪了; 表重建也收掉
        stored = dict(tab.options['manual_teams'])
        drag(0, 3, release=False)
        self.assertTrue(tab.row_drag.dragging)
        from PySide6.QtGui import QKeyEvent
        self.app.sendEvent(table.viewport(), QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape,
                                                       Qt.KeyboardModifier.NoModifier))
        self.assertFalse(tab.row_drag.dragging)
        send(table.viewport(), QEvent.Type.MouseButtonRelease, center(3), Qt.MouseButton.NoButton)
        self.app.processEvents()
        self.assertEqual(tab.options['manual_teams'], stored)
        drag(0, 3, release=False)
        page, bar = tab.viewport(), tab.verticalScrollBar()
        self.assertGreater(bar.maximum(), 0)
        bar.setValue(0)
        tab.row_drag.last = page.mapToGlobal(QPoint(30, page.height() - 5))  # 停在页面下边: 接着滚
        tab.row_drag._scroll()
        self.assertGreater(bar.value(), 0)
        tab._replan()
        self.assertFalse(tab.row_drag.dragging)
        self.app.processEvents()  # 新格子摆到位
        # 短按: 照常打开选人、选轴面板; 按得慢一点已经拎起来了、没挪就松开的也算
        for column, panel in ((TEAM_COLUMN, tab.team_picker), (AXIS_COLUMN, tab.axis_picker)):
            widget = table.cellWidget(1, column)
            point = widget.mapToGlobal(widget.rect().center())
            send(widget, QEvent.Type.MouseButtonPress, point)
            if column == AXIS_COLUMN:
                tab.row_drag._begin()
            self.assertFalse(panel.isVisible())
            send(widget, QEvent.Type.MouseButtonRelease, point, Qt.MouseButton.NoButton)
            self.assertTrue(panel.isVisible())
            panel.close_popover()
        combo = table.cellWidget(1, BUFF_COLUMN)
        point = combo.mapToGlobal(combo.rect().center())
        send(combo, QEvent.Type.MouseButtonPress, point)
        send(combo, QEvent.Type.MouseButtonRelease, point, Qt.MouseButton.NoButton)
        self.assertTrue(combo.view().isVisible())
        combo.hidePopup()
        # 稳态和奇点各排各的
        tab.stable_check.setChecked(True)
        self.app.processEvents()
        self.assertEqual((tab._drag_rows(0), tab._drag_rows(3)), ((0, 2), (3, 6)))
        order = self.members_in(tab)
        drag(3, 0)  # 奇点第 1 队拖到稳态那边: 停在奇点最前面, 没动
        self.assertEqual(self.members_in(tab), order)
        # 全自动分析、深塔不能拖
        tab.style_combo.setCurrentIndex(1)
        self.assertIsNone(tab._drag_rows(0))
        self.assertNotIn('拖动', table.item(0, SLOT_COLUMN).toolTip())
        tab.mode_tabs.set_current(MODE_TOWER)
        self.assertEqual((tab._drag_rows(0), tab.row_drag.cards), (None, False))

    def test_pick_team_per_slot(self):
        """「队伍」那格点开挑人: 先选上这格现在的三个人; 点「现成的队」一行整队换上, 或点头像挑三个「确定」;
        「建议」那列跟着变(和「队伍」那格一致); 交回自动; 「全部改回自动」只清这个玩法的。海墟每层上下半两行, 只和同一层的比重人。"""
        from src.gui.EndgameTab import AXIS_COLUMN, HINT_COLUMN, SUGGEST_COLUMN, TEAM_COLUMN, VALUE_ROLE, PickCombo
        teams = [('Hsin', 'Lily', 'Suoming'), ('Aemeath', 'Linnai', 'Mornye'), ('Lucy', 'Rebecca', 'Verina')]
        tab = self.make_tab()
        self.use(tab, *(name for team in teams for name in team))
        tab.catalog = [native(*team) for team in teams]
        tab.mode_tabs.set_current(MODE_WASTES)  # 海墟: 每层上半、下半两行, 9 层在最前
        tab.generic_check.setChecked(False)  # 只要三支标准队(开着会多出按定位凑的组合); 只关海墟的
        self.assertFalse(tab.plan_table.isColumnHidden(AXIS_COLUMN))
        self.assertEqual(len(tab.plan.rows), 8)
        upper, lower = tab.plan.rows[:2]
        suggested = [tab.plan_table.item(row, SUGGEST_COLUMN).data(VALUE_ROLE) for row in range(2)]
        self.assertEqual(suggested, [team_value(upper.entry.members), team_value(lower.entry.members)])
        combo = tab.plan_table.cellWidget(0, TEAM_COLUMN)
        self.assertIsInstance(combo, PickCombo)
        self.assertFalse(tab.auto_button.isEnabled())
        combo.showPopup()
        picker = tab.team_picker
        # 先选上这格现在的三个人; 这格本来就是自动的: 没有「交回自动」; 不是矩阵: 没有「删掉这队」
        self.assertEqual(set(picker.selected), {(name, None) for name in upper.entry.members})
        self.assertTrue(picker.reset_button.isHidden())
        self.assertTrue(picker.delete_button.isHidden())
        self.assertIn('下半在用', picker.tiles[(lower.entry.members[0], None)].toolTip())  # 别的格子用了的人标出来
        # 挑满三个: 现成的队全列出来, 这格这队在最前、选中; 拿掉一个: 只列带着剩下两人的
        self.assertEqual(len(picker.visible_teams()), 3)
        self.assertEqual(picker.visible_teams()[0], team_value(upper.entry.members))
        self.assertEqual(picker.list.currentItem().data(VALUE_ROLE), team_value(upper.entry.members))
        picker.toggle((upper.entry.members[0], None))
        self.assertEqual(picker.visible_teams(), [team_value(upper.entry.members)])
        picker.toggle((upper.entry.members[0], None))
        # 上半换成下半那队: 点「现成的队」那行, 存进选项; 下半自动换一队不重人的; 建议那列跟着换
        lower_value = team_value(lower.entry.members)
        self.assertTrue(picker.choose_team(lower_value))
        self.app.processEvents()
        self.assertEqual(tab.options['manual_teams'], {'wastes|9|upper': lower_value})
        self.assertEqual(tab.options['manual_picks'], {})
        upper, lower = tab.plan.rows[:2]
        self.assertEqual((upper.manual, team_value(upper.entry.members)), (True, lower_value))
        self.assertTrue(set(lower.entry.members).isdisjoint(upper.entry.members))
        self.assertTrue(tab.plan_table.item(0, 0).text().endswith('(手选)'))
        self.assertEqual([tab.plan_table.item(row, SUGGEST_COLUMN).data(VALUE_ROLE) for row in range(2)],
                         [team_value(upper.entry.members), team_value(lower.entry.members)])
        self.assertIn('不算手选的话程序排', tab.plan_table.item(0, SUGGEST_COLUMN).toolTip())  # 程序原本排的放悬停
        self.assertNotEqual(suggested, [team_value(upper.entry.members), team_value(lower.entry.members)])
        self.assertNotIn('跟着换了', tab.plan_table.item(0, HINT_COLUMN).text())
        self.assertIn('别的格子手选了, 这格跟着换了', tab.plan_table.item(1, HINT_COLUMN).text())
        self.assertEqual(tab.auto_button.text(), '全部改回自动(1)')
        # 下半点头像挑三个人(不是现成的队也行): 挑满了别的头像点不了, 「确定」
        tab.plan_table.cellWidget(1, TEAM_COLUMN).showPopup()
        for unit in list(picker.selected):
            picker.toggle(unit)
        self.assertEqual(len(picker.visible_teams()), 3)  # 一个都没挑: 全列
        picker.toggle((ROVER, Elements.ELECTRIC))  # 漂泊者只能上一个形态
        self.assertFalse(picker.tiles[(ROVER, Elements.WIND)].isEnabled())
        picker.toggle((ROVER, Elements.ELECTRIC))
        self.assertTrue(picker.tiles[(ROVER, Elements.WIND)].isEnabled())
        others = [team for team in teams if team_value(team) != lower_value]
        mix = (others[0][0], others[0][1], others[1][0])
        for name in mix:
            picker.toggle((name, None))
        self.assertFalse(picker.tiles[(others[1][1], None)].isEnabled())
        self.assertIn('没有现成的轴', picker.list.item(0).text())  # 这三个人没有现成的队: 先一行提示
        self.assertEqual(picker.visible_teams()[:2], [team_value(others[0]), team_value(others[1])])  # 重合多的在前
        picker.confirm_button.click()
        self.app.processEvents()
        lower = tab.plan.rows[1]
        self.assertEqual((set(lower.entry.members), lower.entry.kind, lower.manual), (set(mix), KIND_OWN, True))
        # 交回自动
        tab.plan_table.cellWidget(1, TEAM_COLUMN).showPopup()
        self.assertFalse(picker.reset_button.isHidden())
        picker.reset_button.click()
        self.app.processEvents()
        self.assertEqual(tab.options['manual_teams'], {'wastes|9|upper': lower_value})
        # 「全部改回自动」只清这个玩法的
        tab.options['manual_teams'] = {'wastes|9|lower': lower_value, 'tower|left|4': lower_value}
        tab.options['manual_picks'] = {'tower|left|4': 'x'}
        tab._replan()
        tab.auto_button.click()
        self.assertEqual(tab.options['manual_teams'], {'tower|left|4': lower_value})
        self.assertEqual(tab.options['manual_picks'], {'tower|left|4': 'x'})

    def test_wastes_tokens_and_halves(self):
        """海墟: 上半自动排内置代码、下半用轴; 两半「用哪份轴」都列「原代码」; 「信物」那格「自动 · X」是配队按这队的
        伤害构成挑的, 名字照游戏里的全名(金色是这期的名字); 选了存名字、次数先留给它, 别的层跟着换; 以前按位置存的
        「黄金信物N」按名字对上; 存的这期没有了标出来, 读到的新一期金色照着排; 「全部改回自动」连信物一起清;
        打哪几层勾选, 前 8 层勾了才排。"""
        from PySide6.QtCore import Qt
        from src.endgame.wastes_tokens import GOLD_DEFAULT, save_gold
        from src.gui.EndgameTab import AXIS_COLUMN, BUFF_COLUMN, HINT_COLUMN
        save_gold(list(GOLD_DEFAULT))  # 这期的金色: 明镜(虚湮) 巧技(电磁/导电) 炬火(气动)
        skill = '那灵感涌现的巧技'
        hsin = workshop(('Hsin', 'Lily', 'Suoming'), '心锁莉轮椅轴')
        aemeath_team, hsin_team = ('Aemeath', 'Linnai', 'Mornye'), ('Hsin', 'Lily', 'Suoming')
        tab = self.make_tab()
        self.use(tab, *aemeath_team, *hsin_team)
        tab.catalog = [hsin, native(*aemeath_team), native(*hsin_team)]
        tab.mode_tabs.set_current(MODE_WASTES)
        tab.generic_check.setChecked(False)
        self.assertFalse(tab.plan_table.isColumnHidden(BUFF_COLUMN))
        self.assertEqual(tab.plan_table.horizontalHeaderItem(BUFF_COLUMN).text(), '信物')

        def row_of(level, half):
            return next(row for row, item in enumerate(tab.plan.rows) if item.key == (MODE_WASTES, level, half))

        def cell(level, half, column=BUFF_COLUMN):
            return tab.plan_table.cellWidget(row_of(level, half), column)

        upper, lower = tab.plan.rows[row_of(11, 'upper')], tab.plan.rows[row_of(11, 'lower')]
        self.assertEqual((upper.entry.members, upper.entry.runs_custom_code), (aemeath_team, False))
        self.assertEqual(axis_id(lower.entry), axis_id(hsin))
        picker = tab.axis_picker
        cell(11, 'upper', AXIS_COLUMN).showPopup()
        self.assertEqual(picker.visible_values(), ['', NATIVE_PICK])  # 爱弥斯队没有轴: 自动(内置)、原代码
        picker.close_popover()
        cell(11, 'lower', AXIS_COLUMN).showPopup()
        self.assertEqual(picker.visible_values(), ['', NATIVE_PICK, axis_id(hsin)])
        picker.close_popover()
        # 巧技(心队上电磁、打导电)只有 2 次: 给 11、10 层的心队, 9 层换别的; 爱弥斯队(上偏移)这期的金色用不上
        self.assertEqual([cell(level, 'lower').currentText() for level in (11, 10)], [f'自动 · {skill}'] * 2)
        self.assertNotEqual(cell(9, 'lower').currentText(), f'自动 · {skill}')
        self.assertEqual(cell(11, 'upper').currentText(), '自动 · 希冀者—长夜孤灯')
        # 9 层选巧技: 存名字, 次数先留给它, 10 层换别的
        nine = cell(9, 'lower')
        index = nine.findData(skill)
        self.assertIn('电磁效应', nine.itemData(index, Qt.ItemDataRole.ToolTipRole))
        self.assertEqual(nine.findData('黄金信物1'), -1)  # 金色按名字列
        nine.setCurrentIndex(index)
        self.app.processEvents()
        self.assertEqual(tab.options['wastes_tokens'], {'wastes|9|lower': skill})
        self.assertEqual([cell(level, 'lower').currentText() for level in (11, 9)], [f'自动 · {skill}', skill])
        self.assertNotEqual(cell(10, 'lower').currentText(), f'自动 · {skill}')
        self.assertEqual(tab.auto_button.text(), '全部改回自动(1)')
        # 12-20 以前按位置存的「黄金信物2」: 是 12-09 那期第二个(巧技), 这期还有就照样选上
        tab.options['wastes_tokens'] = {'wastes|9|lower': '黄金信物2'}
        tab._replan()
        self.assertEqual(cell(9, 'lower').currentText(), skill)
        # 存的这期没有了: 标出来, 按自动挑
        tab.options['wastes_tokens'] = {'wastes|9|lower': '那旧的金色信物'}
        tab._replan()
        self.assertEqual(cell(9, 'lower').currentText(), '那旧的金色信物(这期没有)')
        self.assertIn('那旧的金色信物这期没有了, 改带', tab.plan_table.item(row_of(9, 'lower'), HINT_COLUMN).text())
        # 打本时读到新一期的金色(第一个对热熔): 打完重读缓存, 照着排; 以前存的「黄金信物2」这期没有了
        save_gold([('那熔铸万象的熔炉', '热熔伤害最终提升60%。'), ('那逐浪浮沉的幽寂', '')])
        tab.wastes_cache = None
        tab.options['wastes_tokens'] = {'wastes|9|lower': '黄金信物2'}
        tab._replan()
        self.assertEqual(cell(11, 'upper').currentText(), '自动 · 那熔铸万象的熔炉')
        self.assertEqual(cell(9, 'lower').currentText(), f'{skill}(这期没有)')
        self.assertNotEqual(cell(11, 'upper').findData('那逐浪浮沉的幽寂'), -1)  # 只读到名字的: 说明照内置的补
        tab.auto_button.click()
        self.assertEqual(tab.options['wastes_tokens'], {})
        # 打哪几层: 默认 9、10、11 层和无尽湍渊; 去掉无尽湍渊少两行, 勾上 1 层多两行(排最前)
        self.assertEqual([level for level, check in tab.level_checks.items() if check.isChecked()],
                         [9, 10, 11, WASTES_ENDLESS])
        self.assertEqual(len(tab.plan.rows), 8)
        tab.level_checks[WASTES_ENDLESS].setChecked(False)
        self.assertEqual((len(tab.plan.rows), tab.options['wastes_levels']), (6, [9, 10, 11]))
        tab.level_checks[1].setChecked(True)
        self.assertEqual((len(tab.plan.rows), tab.plan.rows[0].key[1]), (8, 1))

    def test_wastes_upper_half_can_use_custom_code(self):
        """海墟上半挑了有轴的队: 「自动」默认内置代码打; 「用哪份轴」里列这队的轴, 选了照用、不提示协奏的事;
        再选「原代码」又回到内置代码(用户 12-09: 两半都能选内置/自定义代码, 上半默认内置)。"""
        from src.gui.EndgameTab import AXIS_COLUMN, HINT_COLUMN
        hsin = workshop(('Hsin', 'Lily', 'Suoming'), '心锁莉轮椅轴')
        aemeath_team, hsin_team = ('Aemeath', 'Linnai', 'Mornye'), ('Hsin', 'Lily', 'Suoming')
        tab = self.make_tab()
        self.use(tab, *aemeath_team, *hsin_team)
        tab.catalog = [hsin, native(*aemeath_team), native(*hsin_team)]
        tab.mode_tabs.set_current(MODE_WASTES)
        tab.generic_check.setChecked(False)
        key = (MODE_WASTES, 11, 'upper')
        tab.options['manual_teams'] = {slot_id(key): team_value(hsin_team)}
        tab._replan()

        def row_of():
            return next(row for row, item in enumerate(tab.plan.rows) if item.key == key)

        def upper():
            return tab.plan.rows[row_of()]

        self.assertEqual((upper().entry.members, upper().entry.runs_custom_code), (hsin_team, False))
        self.assertTrue(tab.plan_table.cellWidget(row_of(), AXIS_COLUMN).currentText().startswith('自动 · 内置代码'))
        picker = tab.axis_picker
        tab.plan_table.cellWidget(row_of(), AXIS_COLUMN).showPopup()
        self.assertEqual(picker.visible_values(), ['', NATIVE_PICK, axis_id(hsin)])
        self.assertTrue(picker.choose_value(axis_id(hsin)))
        self.app.processEvents()
        self.assertEqual(tab.options['manual_picks'], {slot_id(key): axis_id(hsin)})
        self.assertEqual(axis_id(upper().entry), axis_id(hsin))
        self.assertNotIn('协奏', tab.plan_table.item(row_of(), HINT_COLUMN).text())
        tab.plan_table.cellWidget(row_of(), AXIS_COLUMN).showPopup()
        self.assertTrue(picker.choose_value(NATIVE_PICK))
        self.app.processEvents()
        self.assertEqual((upper().entry.members, upper().entry.runs_custom_code), (hsin_team, False))
        self.assertTrue(tab.plan_table.item(row_of(), 0).text().endswith('(原代码)'))

    def test_axis_picker_lists_this_team(self):
        """「用哪份轴」点开只列这一格这队的轴(加「自动」「原代码」), 搜、按类别筛; 选了一份连人一起定下来;
        「原代码」= 这队内置代码打; 换了人: 原代码留着, 指定的别队的轴清掉。"""
        from src.gui.EndgameTab import AXIS_COLUMN, HINT_COLUMN, TEAM_COLUMN, VALUE_ROLE, PickCombo
        tab = self.make_tab()
        self.use(tab, 'Hsin', 'Lily', 'Suoming', 'Aemeath', 'Linnai', 'Mornye', 'Lucy', 'Rebecca', 'Verina')
        hsin = workshop(('Hsin', 'Lily', 'Suoming'), '心锁莉轮椅轴')
        hsin_normal = workshop(('Hsin', 'Lily', 'Suoming'), '心锁梨5R2', kind=KIND_NORMAL)
        aemeath = workshop(('Aemeath', 'Linnai', 'Mornye'), '爱琳莫轮椅轴', author='别人')
        tab.catalog = [hsin, hsin_normal, aemeath, native('Hsin', 'Lily', 'Suoming'), native('Lucy', 'Rebecca', 'Verina')]
        tab._replan()
        key = next(item.key for item in tab.plan.rows if isinstance(item, TeamPick) and 'Hsin' in item.entry.members)
        slot = slot_id(key)

        def row_of():
            return next(row for row, item in enumerate(tab.plan.rows) if item.key == key)

        combo = tab.plan_table.cellWidget(row_of(), AXIS_COLUMN)
        self.assertIsInstance(combo, PickCombo)
        self.assertTrue(combo.currentText().startswith('自动 · 心锁莉轮椅轴'), combo.currentText())
        self.assertEqual(combo.tag(), '轮椅 · 找不到代码 · 共 2 份')  # 测试用的轴没给下载码
        combo.showPopup()
        picker = tab.axis_picker
        self.assertEqual(picker.visible_values(), ['', NATIVE_PICK, axis_id(hsin), axis_id(hsin_normal)])
        self.assertTrue(picker.heads_box.isHidden())  # 只有一支队, 不用点头像筛
        picker.search.setText('5R2')
        self.assertEqual(picker.visible_values()[2:], [axis_id(hsin_normal)])
        self.assertEqual(picker.list.currentItem().data(VALUE_ROLE), axis_id(hsin_normal))
        picker.search.clear()
        picker.kind_chips[KIND_NORMAL].setChecked(True)
        self.assertEqual(picker.visible_values()[2:], [axis_id(hsin_normal)])
        picker.kind_chips[KIND_NORMAL].setChecked(False)
        # 选普通那份: 存轴, 这格的人也定下来
        self.assertTrue(picker.choose_value(axis_id(hsin_normal)))
        self.app.processEvents()
        self.assertEqual(tab.options['manual_picks'], {slot: axis_id(hsin_normal)})
        self.assertEqual(tab.options['manual_teams'], {slot: team_value(('Hsin', 'Lily', 'Suoming'))})
        self.assertEqual(axis_id(tab.plan.rows[row_of()].entry), axis_id(hsin_normal))
        self.assertTrue(tab.plan_table.item(row_of(), 0).text().endswith('(手选)'))
        self.assertFalse(tab.plan_table.cellWidget(row_of(), AXIS_COLUMN).currentText().startswith('自动'))
        # 原代码: 这队内置代码打; 再点开选中的是它
        tab.plan_table.cellWidget(row_of(), AXIS_COLUMN).showPopup()
        self.assertEqual(picker.list.currentItem().data(VALUE_ROLE), axis_id(hsin_normal))
        self.assertTrue(picker.choose_value(NATIVE_PICK))
        self.app.processEvents()
        pick = tab.plan.rows[row_of()]
        self.assertEqual((set(pick.entry.members), pick.entry.runs_custom_code), ({'Hsin', 'Lily', 'Suoming'}, False))
        self.assertTrue(tab.plan_table.item(row_of(), 0).text().endswith('(原代码)'))
        self.assertEqual(tab.plan_table.cellWidget(row_of(), AXIS_COLUMN).currentText(), '原代码(不用轴)')
        tab.plan_table.cellWidget(row_of(), AXIS_COLUMN).showPopup()
        self.assertEqual(picker.list.currentItem().data(VALUE_ROLE), NATIVE_PICK)
        picker.close_popover()
        # 换人: 原代码留着(新的这队照样内置代码打)
        aemeath_team = team_value(('Aemeath', 'Linnai', 'Mornye'))
        tab.plan_table.cellWidget(row_of(), TEAM_COLUMN).showPopup()
        self.assertTrue(tab.team_picker.choose_team(aemeath_team))
        self.app.processEvents()
        self.assertEqual(tab.options['manual_picks'], {slot: NATIVE_PICK})
        pick = tab.plan.rows[row_of()]
        self.assertEqual((team_value(pick.entry.members), pick.entry.runs_custom_code), (aemeath_team, False))
        # 以前只存了「原代码」没定人的格子: 程序在内置代码的队里挑, 和建议不一样不算「别的格子手选了」
        tab.options['manual_teams'] = {}
        tab._replan()
        pick = tab.plan.rows[row_of()]
        self.assertTrue(pick.native_pick and not pick.manual)
        self.assertNotIn('跟着换了', tab.plan_table.item(row_of(), HINT_COLUMN).text())
        tab.options['manual_teams'] = {slot: aemeath_team}
        tab._replan()
        # 指定了这队的轴再换人: 轴不是新那队的, 清掉, 用新那队分最高的
        tab.plan_table.cellWidget(row_of(), AXIS_COLUMN).showPopup()
        self.assertTrue(picker.choose_value(axis_id(aemeath)))
        self.app.processEvents()
        tab.plan_table.cellWidget(row_of(), TEAM_COLUMN).showPopup()
        self.assertTrue(tab.team_picker.choose_team(team_value(('Hsin', 'Lily', 'Suoming'))))
        self.app.processEvents()
        self.assertEqual(tab.options['manual_picks'], {})
        self.assertEqual(axis_id(tab.plan.rows[row_of()].entry), axis_id(hsin))

    def test_matrix_add_and_remove_teams(self):
        """矩阵稳态、奇点都能加队、删队: 稳态默认 3 队, 删到 1 队(只剩一队不能删); 奇点加一队(人都用了就空着,
        点开挑人); 删中间一队, 后面挑的人往前挪; 「全部改回自动」队数回到默认。别的本没有加队的按钮。"""
        from src.gui.EndgameTab import TEAM_COLUMN
        teams = [('Hsin', 'Lily', 'Suoming'), ('Aemeath', 'Linnai', 'Mornye'), ('Lucy', 'Rebecca', 'Verina')]
        tab = self.make_tab()
        self.use(tab, *(name for team in teams for name in team))
        tab.catalog = [native(*team) for team in teams]
        self.assertTrue(tab.add_team_buttons[MATRIX_STABLE].isHidden())  # 深塔页签
        tab.mode_tabs.set_current(MODE_MATRIX)
        tab.generic_check.setChecked(False)
        tab.stable_check.setChecked(True)  # 稳态默认不打; 这里要加删稳态的队
        self.assertFalse(tab.add_team_buttons[MATRIX_STABLE].isHidden())
        self.assertFalse(tab.add_team_buttons[MATRIX_SINGULARITY].isHidden())

        def rows(sub):
            return [row for row in tab.plan.rows if row.key[1] == sub]

        def open_row(item):
            tab.plan_table.cellWidget(tab.plan.rows.index(item), TEAM_COLUMN).showPopup()
            return tab.team_picker

        self.assertEqual((len(rows(MATRIX_STABLE)), len(rows(MATRIX_SINGULARITY))), (3, 3))
        for _ in range(2):
            picker = open_row(rows(MATRIX_STABLE)[-1])
            self.assertFalse(picker.delete_button.isHidden())
            picker.delete_button.click()
            self.app.processEvents()
        self.assertEqual(len(rows(MATRIX_STABLE)), 1)
        self.assertEqual(tab.options['matrix_teams'], {MATRIX_STABLE: 1})
        self.assertTrue(tab.auto_button.isEnabled())
        picker = open_row(rows(MATRIX_STABLE)[0])
        self.assertTrue(picker.delete_button.isHidden())  # 只剩一队不能删
        picker.close_popover()
        # 奇点加一队: 三队人都排上了, 第 4 队空着, 点开挑人
        tab.add_team_buttons[MATRIX_SINGULARITY].click()
        self.assertEqual(tab.options['matrix_teams'], {MATRIX_STABLE: 1, MATRIX_SINGULARITY: 4})
        fourth = rows(MATRIX_SINGULARITY)[3]
        self.assertIsInstance(fourth, EmptySlot)
        self.assertEqual(tab.plan_table.cellWidget(tab.plan.rows.index(fourth), TEAM_COLUMN).currentText(), '挑人')
        picker = open_row(fourth)
        self.assertEqual((picker.selected, len(picker.visible_teams())), ([], 3))
        self.assertTrue(picker.choose_team(team_value(teams[0])))
        self.app.processEvents()
        single = rows(MATRIX_SINGULARITY)
        self.assertEqual((single[3].manual, single[3].entry.members), (True, teams[0]))
        self.assertIsInstance(single[2], EmptySlot)  # 每人只排一次: 挑走的人前面自动排的让出来
        # 删第 2 队: 第 4 队挑的人挪到第 3 队
        open_row(single[1]).delete_button.click()
        self.app.processEvents()
        self.assertEqual(tab.options['manual_teams'], {'matrix|singularity|3': team_value(teams[0])})
        self.assertEqual(tab.options['matrix_teams'], {MATRIX_STABLE: 1, MATRIX_SINGULARITY: 3})
        self.assertEqual(rows(MATRIX_SINGULARITY)[2].entry.members, teams[0])
        # 全部改回自动: 挑的人清掉, 队数回到默认
        tab.auto_button.click()
        self.assertEqual((tab.options['matrix_teams'], tab.options['manual_teams']), ({}, {}))
        self.assertEqual((len(rows(MATRIX_STABLE)), len(rows(MATRIX_SINGULARITY))), (3, 3))

    def test_matrix_healer_dims_after_two_teams(self):
        """选人面板: 矩阵里奶位有两点疲劳, 别的格子用满两次才淡; 别人用一次就淡。"""
        from types import SimpleNamespace
        from src.gui.EndgameTab import EndgameTab

        def row(index, *members):
            return SimpleNamespace(key=(MODE_MATRIX, MATRIX_SINGULARITY, index), slot=f'第 {index} 队',
                                   entry=SimpleNamespace(members=members))
        plan = SimpleNamespace(picks=[row(1, 'Hsin', 'Lily', 'Suoming'), row(2, 'Hiyuki', 'Lily', 'Lucilla')], aids={})
        self.assertEqual(EndgameTab._used_elsewhere(None, plan, (MODE_MATRIX, MATRIX_SINGULARITY, 3)),
                         {'Hsin': '第 1 队在用', 'Suoming': '第 1 队在用', 'Lily': '第 1 队在用', 'Hiyuki': '第 2 队在用',
                          'Lucilla': '第 2 队在用'})
        self.assertNotIn('Lily', EndgameTab._used_elsewhere(None, plan, (MODE_MATRIX, MATRIX_SINGULARITY, 2)))

    def test_matrix_stable_is_optional(self):
        """稳态协议会复写: 默认不打(不排稳态的队, 藏掉「稳态加一队」和自动矩阵的「打哪个」); 存着的稳态挑人、队数
        不打时留着(「全部改回自动」不数也不清); 勾上「打稳态协议」又照它排, 下次打开还勾着。"""
        teams = [('Hsin', 'Lily', 'Suoming'), ('Aemeath', 'Linnai', 'Mornye'), ('Lucy', 'Rebecca', 'Verina')]
        tab = self.make_tab()
        self.use(tab, *(name for team in teams for name in team))
        tab.catalog = [native(*team) for team in teams]
        self.assertTrue(tab.stable_check.isHidden())  # 深塔页签
        tab.mode_tabs.set_current(MODE_MATRIX)
        tab.generic_check.setChecked(False)
        self.assertFalse(tab.stable_check.isHidden())
        self.assertFalse(tab.stable_check.isChecked())
        self.assertEqual({row.key[1] for row in tab.plan.rows}, {MATRIX_SINGULARITY})
        self.assertEqual(len(tab.plan.rows), 3)
        self.assertTrue(tab.add_team_buttons[MATRIX_STABLE].isHidden())
        self.assertFalse(tab.add_team_buttons[MATRIX_SINGULARITY].isHidden())
        self.assertTrue(tab.matrix_sub_combo.isHidden())
        # 以前存的稳态挑人、队数: 表里没有, 不数也不清
        stable_slot = slot_id((MODE_MATRIX, MATRIX_STABLE, 1))
        tab.options['manual_teams'] = {stable_slot: team_value(teams[0])}
        tab.options['matrix_teams'] = {MATRIX_STABLE: 1}
        tab._replan()
        self.assertEqual(len(tab.plan.rows), 3)
        self.assertEqual(tab.auto_button.text(), '全部改回自动')
        self.assertFalse(tab.auto_button.isEnabled())
        tab.options['matrix_teams'] = {MATRIX_STABLE: 1, MATRIX_SINGULARITY: 2}
        tab._replan()
        tab.auto_button.click()  # 奇点的队数清掉, 稳态的留着
        self.assertEqual(tab.options['matrix_teams'], {MATRIX_STABLE: 1})
        self.assertEqual(tab.options['manual_teams'], {stable_slot: team_value(teams[0])})
        # 勾上: 稳态那一队(挑的心锁莉)回来, 加队按钮、「打哪个」都出来
        tab.stable_check.setChecked(True)
        self.assertIs(tab.options['matrix_stable'], True)
        stable = [row for row in tab.plan.rows if row.key[1] == MATRIX_STABLE]
        self.assertEqual([(row.manual, row.entry.members) for row in stable], [(True, teams[0])])
        self.assertFalse(tab.add_team_buttons[MATRIX_STABLE].isHidden())
        self.assertFalse(tab.matrix_sub_combo.isHidden())
        self.assertEqual(tab.auto_button.text(), '全部改回自动(1)')
        self.assertTrue(self.make_tab().stable_check.isChecked())

    def test_axis_picker_tells_same_package_titles_apart(self):
        """同一作者同一队包名也一样、说明第一行不一样的几条轴: 下拉里都列, 选了旧的那条记得住;
        12-15 以前存的不带标题的 id: 用的是最新版, 点开勾上的也是它。"""
        from src.endgame import planner
        from src.gui.EndgameTab import AXIS_COLUMN, VALUE_ROLE
        tab = self.make_tab()
        self.use(tab, 'Hsin', 'Lily', 'Suoming', 'Aemeath', 'Linnai', 'Mornye', 'Lucy', 'Rebecca', 'Verina')
        members = ('Hsin', 'Lily', 'Suoming')

        def pack(title, version):
            return AxisEntry(members=members, source=SOURCE_WORKSHOP, kind=KIND_WHEELCHAIR, name='Hsin_Lily_Suoming',
                             author='楽山', version=version, description=f'{title}\n一条测试用的轴, 说明写得够长',
                             modes=frozenset(MODE_LABELS))

        old, new = pack('心锁莉22居', '1.0.0'), pack('心锁莉启动3居', '1.1.1')
        tab.catalog = [old, new, native('Lucy', 'Rebecca', 'Verina')]
        tab._replan()
        key = next(item.key for item in tab.plan.rows if isinstance(item, TeamPick) and 'Hsin' in item.entry.members)
        slot = slot_id(key)

        def row_of():
            return next(row for row, item in enumerate(tab.plan.rows) if item.key == key)

        self.assertEqual(tab.plan.rows[row_of()].entry.version, '1.1.1')  # 自动: 最新版
        tab.plan_table.cellWidget(row_of(), AXIS_COLUMN).showPopup()
        picker = tab.axis_picker
        self.assertEqual(set(picker.visible_values()[2:]), {axis_id(old), axis_id(new)})
        self.assertTrue(picker.choose_value(axis_id(old)))
        self.app.processEvents()
        self.assertEqual(tab.options['manual_picks'], {slot: axis_id(old)})
        self.assertEqual(tab.plan.rows[row_of()].entry.version, '1.0.0')
        tab.plan_table.cellWidget(row_of(), AXIS_COLUMN).showPopup()
        self.assertEqual(picker.list.currentItem().data(VALUE_ROLE), axis_id(old))
        picker.close_popover()
        # 以前存的不带标题
        tab.options['manual_picks'] = {slot: planner._legacy_axis_id(new)}
        tab._replan()
        self.assertEqual(tab.plan.rows[row_of()].entry.version, '1.1.1')
        tab.plan_table.cellWidget(row_of(), AXIS_COLUMN).showPopup()
        self.assertEqual(picker.list.currentItem().data(VALUE_ROLE), axis_id(new))
        picker.close_popover()


if __name__ == '__main__':
    unittest.main()
