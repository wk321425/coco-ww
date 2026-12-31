"""角色代码页左边的队伍列表: 同主C的队挨在一起、头像行、搜索框。

在 coco-ww 根目录跑:  python\\python.exe -X utf8 -m unittest tests.test_character_code_team_list
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

TEAMS = [
    ('Aemeath', 'Anna', 'Mornye'),
    ('Brant', 'Changli', 'Lupa'),
    ('Camellya', 'Sanhua', 'Verina'),
    ('Changli', 'Jinhsi', 'Verina'),
    ('Aemeath', 'Linnai', 'Mornye'),
]
NAMES = {'Aemeath': '爱弥斯', 'Anna': '安娜', 'Mornye': '莫宁', 'Brant': '布兰特', 'Changli': '长离', 'Lupa': '露帕',
         'Camellya': '椿', 'Sanhua': '散华', 'Verina': '维里奈', 'Jinhsi': '今汐', 'Linnai': '琳奈'}


class TeamListTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for team in TEAMS:
            path = self.root / '__'.join(team)
            path.mkdir()
            for name in team:
                # 长离是持宏的, 代码文件最大: 长离今汐维里奈归在长离名下
                (path / f'{name}.py').write_text('#' * (500 if name == 'Changli' else 10), encoding='utf-8')
        patcher = mock.patch('src.char.CustomCharLoader.get_custom_team_root', return_value=self.root)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_same_main_dps_stay_together(self):
        from src.gui.CharacterCodeTab import team_list_rows
        rows = team_list_rows(TEAMS, NAMES.get)
        self.assertEqual([names[0] for _team, _order, names in rows], ['爱弥斯', '爱弥斯', '长离', '长离', '椿'])
        self.assertEqual({team for team, _order, _names in rows}, set(TEAMS))

    def test_search_matches_chinese_and_english(self):
        from src.gui.CharacterCodeTab import team_matches_search
        order = ['Aemeath', 'Anna', 'Mornye']
        names = [NAMES[name] for name in order]
        for query in ('', '  ', '莫宁', 'mornye', '爱弥斯 安娜', '莫宁，爱'):
            self.assertTrue(team_matches_search(query, order, names), query)
        for query in ('长离', '莫宁 长离'):
            self.assertFalse(team_matches_search(query, order, names), query)

    def make_tab(self):
        from src.gui.CharacterCodeTab import CharacterCodeTab
        with mock.patch.object(CharacterCodeTab, 'tr', lambda self, text: text):
            tab = CharacterCodeTab()
        self.addCleanup(self.dispose, tab)
        return tab

    @staticmethod
    def dispose(tab):
        """当场销毁: 留给垃圾回收的话, 页面装在 QApplication 上的触屏过滤器拆到一半还会被别的测试触发, 整个进程崩掉。"""
        from PySide6.QtCore import QCoreApplication, QEvent
        tab.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def test_filter_keeps_the_open_team(self):
        from src.gui.CharacterCodeTab import TEAM_GROUP_START_ROLE, TEAM_ORDER_ROLE
        tab = self.make_tab()
        rows = [tab.team_list.item(row) for row in range(tab.team_list.count())]
        self.assertEqual(len(rows), len(TEAMS))
        # 每组第一行上面有分隔线, 整个列表的第一行没有
        mains = [item.data(TEAM_ORDER_ROLE)[0] for item in rows]
        self.assertEqual([bool(item.data(TEAM_GROUP_START_ROLE)) for item in rows],
                         [row > 0 and mains[row] != mains[row - 1] for row in range(len(rows))])

        opened = tab.current_team
        tab.team_search_edit.setText('verina')
        shown = [item for item in rows if not item.isHidden()]
        self.assertEqual(sorted(item.data(TEAM_ORDER_ROLE)[0] for item in shown), ['Camellya', 'Changli'])
        self.assertFalse(shown[0].data(TEAM_GROUP_START_ROLE))
        self.assertEqual(tab.current_team, opened)
        # 搜索着新建、导入一支对不上搜索词的队: 清掉搜索并选中它
        tab._refresh_team_list(('Aemeath', 'Linnai', 'Mornye'))
        self.assertEqual(tab.team_search_edit.text(), '')
        self.assertEqual(tab.current_team, ('Aemeath', 'Linnai', 'Mornye'))
        self.assertEqual(tab._team_row(tab.current_team), tab.team_list.currentRow())


if __name__ == '__main__':
    unittest.main()
