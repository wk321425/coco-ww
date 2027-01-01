"""导出队伍时填的配置(场景/号位/样本/共效/武器): 校验、拼说明、认旧说明、导出导入来回、自动打本读它、导出窗口。

在 coco-ww 根目录跑:  python\\python.exe -X utf8 -m unittest tests.test_team_details
"""
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ok.util.config import Config  # noqa: E402
from src.char import CustomCharLoader as loader  # noqa: E402
from src.char.BaseChar import Elements  # noqa: E402
from src.char.TeamDetails import (  # noqa: E402
    STYLE_TEXT, DetailsError, bump_version, card_html, clean_details, code_scenes, compose_description, guess_rover_form,
    load_export_drafts, parse_legacy_description, read_details, save_export_draft,
)
from src.endgame import axis_catalog  # noqa: E402
from src.gui.team_details_i18n import TEAM_DETAILS_TRANSLATIONS  # noqa: E402

TEAM = ['Danjin', 'Rover', 'ShoreKeeper']
ZH = TEAM_DETAILS_TRANSLATIONS['zh_CN']


def zh(message):
    return ZH.get(message, message)


def raw_details(**changes):
    raw = {
        'scenes': ['tower', 'matrix'],
        'style': 'wheelchair',
        'any_slot': False,
        'members': [
            {'char': 'Danjin', 'chain': 6, 'weapon': 'other', 'weapon_name': '血誓盟约', 'refine': 5, 'er': 125},
            {'char': 'Rover', 'form': 'havoc', 'chain': 6, 'weapon': 'signature', 'refine': 1, 'er': None},
            {'char': 'ShoreKeeper', 'chain': 0, 'weapon': 'any', 'refine': 3, 'er': 200},
        ],
        'notes': '丹瑾暗主守岸人 4R 轮椅轴\n实测：矩阵 6 万分\n提醒：守岸人共效要够',
    }
    raw.update(changes)
    return raw


def member(raw, char):
    return next(item for item in raw['members'] if item['char'] == char)


class CleanDetailsTest(unittest.TestCase):
    def test_cleans_a_full_setup(self):
        details = clean_details(raw_details(), TEAM)
        self.assertEqual(details['scenes'], ['matrix', 'tower'])  # 按固定顺序
        self.assertEqual([item['char'] for item in details['members']], TEAM)
        self.assertIsNone(member(details, 'ShoreKeeper')['refine'])  # 武器不限不记精炼
        self.assertEqual(member(details, 'Rover')['form'], 'havoc')
        self.assertIsNone(member(details, 'Rover')['er'])

    def test_general_scene_stands_alone(self):
        details = clean_details(raw_details(scenes=['matrix', 'general']), TEAM)
        self.assertEqual(details['scenes'], ['general'])

    def test_workshop_scenes_fill_in_for_old_packages(self):
        details = clean_details(raw_details(), TEAM)
        self.assertEqual(code_scenes({'scenes': ['wastes']}, details), ['matrix', 'tower'])  # 作者填的优先
        self.assertEqual(code_scenes({'scenes': ['farm4c', 'matrix', 'x']}), ['matrix', 'farm4c'])
        self.assertEqual(code_scenes({'scenes': ['farm4c', 'general']}), ['general'])
        for bad in ({}, {'scenes': None}, {'scenes': 'matrix'}, {'scenes': []}, {'scenes': ['x', 1, []]}):
            self.assertEqual(code_scenes(bad), [])

    def test_style_is_optional_when_reading_but_needed_to_export(self):
        # 旧包没有定位, 以后多出来的新定位旧版不认识: 都照样读得出来, 只是没有定位
        for value in (None, 'something new'):
            with self.subTest(value):
                raw = raw_details(style=value)
                self.assertIsNone(read_details({'details': raw}, TEAM)['style'])
                with self.assertRaises(DetailsError) as caught:
                    clean_details(raw, TEAM, need_style=True)
                self.assertEqual(caught.exception.field, 'style')
        self.assertEqual(clean_details(raw_details(), TEAM, need_style=True)['style'], 'wheelchair')

    def test_rejects_missing_pieces(self):
        cases = {
            'scene': raw_details(scenes=[]),
            'notes': raw_details(notes='  \n '),
        }
        no_form = raw_details()
        member(no_form, 'Rover')['form'] = None
        cases['rover form'] = no_form
        no_name = raw_details()
        member(no_name, 'Danjin')['weapon_name'] = ''
        cases['weapon name'] = no_name
        four_star_signature = raw_details()
        member(four_star_signature, 'Danjin').update(weapon='signature')
        cases['four star signature'] = four_star_signature
        no_chain = raw_details()
        member(no_chain, 'ShoreKeeper')['chain'] = None
        cases['chain'] = no_chain
        wrong_team = raw_details()
        member(wrong_team, 'Danjin')['char'] = 'Verina'
        cases['wrong team'] = wrong_team
        for label, raw in cases.items():
            with self.subTest(label):
                with self.assertRaises(DetailsError):
                    clean_details(raw, TEAM)

    def test_read_details_drops_bad_ones(self):
        self.assertIsNone(read_details({'details': 'x'}))
        self.assertIsNone(read_details({'details': raw_details(scenes=[])}, TEAM))
        self.assertIsNotNone(read_details({'details': raw_details()}))


class ComposeTest(unittest.TestCase):
    def test_description_in_user_format(self):
        text = compose_description(clean_details(raw_details(), TEAM), zh)
        self.assertEqual(text.splitlines(), [
            '丹瑾暗主守岸人 4R 轮椅轴',
            '场景：矩阵/深塔',
            '定位：轮椅',
            '样本：60丹瑾 61暗主 00守岸人',
            '位置：1号位丹瑾 2号位暗主 3号位守岸人',
            '共效：丹瑾125 守岸人200',
            '武器：丹瑾 血誓盟约 5精',
            '实测：矩阵 6 万分',
            '提醒：守岸人共效要够',
        ])

    def test_style_shows_in_text_and_card(self):
        for style, word in (('coco', '椰果'), ('advanced', '进阶'), ('wheelchair', '轮椅'), ('wastes_upper', '海墟上半'),
                            ('farm4c', '刷4C')):
            with self.subTest(style):
                details = clean_details(raw_details(style=style), TEAM)
                text = compose_description(details, zh)
                self.assertIn(f'定位：{word}', text.splitlines())
                self.assertIn(f'定位：{word}', card_html(details, zh))
                self.assertEqual(parse_legacy_description(text, TEAM)['style'], style)
        without = clean_details(raw_details(style=None), TEAM)
        self.assertNotIn('定位', compose_description(without, zh))
        self.assertNotIn('定位', card_html(without, zh))

    def test_every_language_has_the_style_words(self):
        for locale, table in TEAM_DETAILS_TRANSLATIONS.items():
            for key in ('Rotation type', 'Rotation type: {value}', 'Pick a rotation type', *STYLE_TEXT.values()):
                with self.subTest(locale=locale, key=key):
                    self.assertIn(key, table)

    def test_any_order_and_no_er(self):
        raw = raw_details(any_slot=True)
        for item in raw['members']:
            item['er'] = None
        text = compose_description(clean_details(raw, TEAM), zh)
        self.assertIn('位置：不限', text)
        self.assertIn('共效：不要求', text)

    def test_card_escapes_text(self):
        html = card_html(clean_details(raw_details(notes='<b>x</b>\n第二行 & 第三'), TEAM), zh)
        self.assertIn('&lt;b&gt;x&lt;/b&gt;', html)
        self.assertIn('第二行 &amp; 第三', html)
        self.assertNotIn('<b>x</b>', html)

    def test_composed_text_still_reads_for_old_parsers(self):
        """拼出来的说明, 老的说明解析(旧客户端、自动打本没 details 时)也能认出号位和样本。"""
        text = compose_description(clean_details(raw_details(), TEAM), zh)
        self.assertEqual(axis_catalog.parse_positions(text, tuple(TEAM)), ('Danjin', 'Rover', 'ShoreKeeper'))
        _hard, soft = axis_catalog.parse_chain_requirements(text, tuple(TEAM))
        self.assertEqual(soft, {'Danjin': 6, 'Rover': 6})
        self.assertEqual(axis_catalog.parse_modes(text), frozenset({'matrix', 'tower'}))


class LegacyTest(unittest.TestCase):
    def test_reads_user_style_description(self):
        text = ('丹瑾暗主守岸人轮椅轴\n样本：61丹瑾 61暗主 00守岸人（带千古）\n'
                '共效：丹瑾125 暗主140 守岸人200\n位置：一号位暗主，二号位丹瑾，三号位守岸人\n定位：【矩阵/深塔】\n提醒：别带错声骸')
        parsed = parse_legacy_description(text, TEAM)
        self.assertEqual([item['char'] for item in parsed['members']], ['Rover', 'Danjin', 'ShoreKeeper'])
        self.assertFalse(parsed['any_slot'])
        self.assertEqual(set(parsed['scenes']), {'matrix', 'tower'})
        self.assertEqual(member(parsed, 'Danjin')['chain'], 6)
        self.assertEqual(member(parsed, 'Rover')['form'], 'havoc')
        # 「00守岸人（带千古）」: 括号里是武器, 第二位 0 不是精炼, 精炼要人补
        self.assertEqual(member(parsed, 'ShoreKeeper')['weapon'], 'other')
        self.assertEqual(member(parsed, 'ShoreKeeper')['weapon_name'], '千古')
        self.assertIsNone(member(parsed, 'ShoreKeeper')['refine'])
        self.assertEqual(member(parsed, 'Rover')['er'], 140)
        self.assertIn('提醒：别带错声骸', parsed['notes'])
        self.assertNotIn('样本', parsed['notes'])

    def test_slot_unknown_or_any(self):
        parsed = parse_legacy_description('一条轴\n样本：61丹瑾', TEAM)
        self.assertFalse(parsed['any_slot'])
        self.assertFalse(parsed['slot_known'])
        parsed = parse_legacy_description('一条轴\n位置：不限', TEAM)
        self.assertTrue(parsed['any_slot'])
        self.assertTrue(parsed['slot_known'])

    def test_self_named(self):
        from src.gui.CharacterCodeTab import self_named
        self.assertEqual(self_named('Danjin, Rover, Shorekeeper', TEAM), '')
        self.assertEqual(self_named('Danjin_Rover_Shorekeeper', TEAM), '')
        self.assertEqual(self_named('丹瑾暗主守岸人', TEAM), '丹瑾暗主守岸人')

    def test_rover_form_guess(self):
        self.assertEqual(guess_rover_form(['Hsin', 'Rover', 'Suisui']), 'electro')
        self.assertIsNone(guess_rover_form(TEAM))


class DraftsTest(unittest.TestCase):
    def test_bump_version(self):
        self.assertEqual(bump_version('1.2.3'), '1.2.4')
        self.assertEqual(bump_version('1.0'), '1.1')
        self.assertEqual(bump_version('beta'), 'beta')

    def test_save_and_load(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'team_export.json'
            details = clean_details(raw_details(), TEAM)
            save_export_draft('Danjin__Rover__ShoreKeeper', {
                'name': 'n', 'author': '楽山', 'version': '1.0.1', 'details': details, 'description': 'x'}, path)
            drafts = load_export_drafts(path)
            self.assertEqual(drafts['author'], '楽山')
            self.assertEqual(drafts['teams']['Danjin__Rover__ShoreKeeper']['details'], details)
            self.assertEqual(load_export_drafts(Path(folder) / 'missing.json'), {})


class ArchiveTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.saved_folder = Config.config_folder
        Config.config_folder = self.temp.name

    def tearDown(self):
        Config.config_folder = self.saved_folder
        self.temp.cleanup()

    def test_export_then_inspect_keeps_details(self):
        details = clean_details(raw_details(), TEAM)
        description = compose_description(details, zh)
        path = loader.export_custom_team(TEAM, Path(self.temp.name) / 'out', 'n', description, '楽山', '1.0.0',
                                         allow_builtin=True, details=details)
        info = loader.inspect_team_archive(path)
        self.assertEqual(info['manifest']['details'], details)
        self.assertEqual(info['manifest']['description'], description)

    def test_bad_details_do_not_block_import(self):
        path = loader.export_custom_team(TEAM, Path(self.temp.name) / 'out', 'n', 'desc', 'a', '1.0.0',
                                         allow_builtin=True)
        broken = Path(self.temp.name) / 'broken.zip'
        with zipfile.ZipFile(path) as source, zipfile.ZipFile(broken, 'w') as target:
            for item in source.infolist():
                data = source.read(item)
                if item.filename == loader.TEAM_MANIFEST_FILE:
                    manifest = json.loads(data.decode('utf-8'))
                    manifest['details'] = {'scenes': ['nope'], 'members': []}
                    data = json.dumps(manifest).encode('utf-8')
                target.writestr(item, data)
        info = loader.inspect_team_archive(broken)
        self.assertNotIn('details', info['manifest'])


class CatalogTest(unittest.TestCase):
    def entry(self, details, name='丹瑾暗主守岸人', description='丹瑾暗主守岸人'):
        return axis_catalog._entry_from_text(TEAM, axis_catalog.SOURCE_WORKSHOP, name, 'a', '1.0.0', description,
                                             details=details)

    def test_details_drive_the_entry(self):
        entry = self.entry(raw_details())
        self.assertEqual(entry.modes, frozenset({'matrix', 'tower'}))
        self.assertEqual(entry.positions, ('Danjin', 'Rover', 'ShoreKeeper'))
        self.assertEqual(entry.rover_form, Elements.HAVOC)
        self.assertEqual(entry.chain_samples, {'Danjin': 6, 'Rover': 6})

    def test_farm_only_and_general(self):
        self.assertEqual(self.entry(raw_details(scenes=['farm4c'])).kind, axis_catalog.KIND_FARM)
        general = self.entry(raw_details(scenes=['general'], any_slot=True), name='4C 速刷')
        self.assertNotEqual(general.kind, axis_catalog.KIND_FARM)
        self.assertEqual(general.modes, frozenset())
        self.assertEqual(general.positions, ())

    def test_bad_details_fall_back_to_text(self):
        entry = self.entry({'scenes': []}, description='样本：61丹瑾\n位置：一号位丹瑾\n矩阵')
        self.assertEqual(entry.modes, frozenset({'matrix'}))
        self.assertEqual(entry.positions[:1], ('Danjin',))
        self.assertIsNone(entry.details)

    def test_entry_keeps_details_for_the_card(self):
        self.assertEqual(self.entry(raw_details()).details, clean_details(raw_details(), TEAM))

    @staticmethod
    def workshop_code(details=None, name='Danjin_Rover_Shorekeeper', author='楽山', version='1.0.0'):
        code = {'members': [loader.get_english_char_name(name_) for name_ in TEAM], 'name': name, 'author': author,
                'version': version, 'description': '丹瑾暗主守岸人轴', 'filename': f'{name}_{author}_{version}.zip'}
        if details is not None:
            code['details'] = details
        return code

    def test_local_team_borrows_details_from_the_same_workshop_code(self):
        """新版导出窗口出来之前导入的队伍: team.json 没配置, 工坊里同一份(名称+作者+版本)补过就借来显示。"""
        codes = [self.workshop_code(raw_details())]
        # 本地包名是「Danjin, Rover, Shorekeeper」这种写法也算同一份
        manifest = {'name': 'Danjin, Rover, Shorekeeper', 'author': '楽山', 'version': '1.0.0', 'description': '旧说明'}
        self.assertEqual(axis_catalog.manifest_details(TEAM, manifest, codes), clean_details(raw_details(), TEAM))
        for changed in ({'version': '1.0.1'}, {'author': '别人'}, {'name': '另一条轴'}):
            with self.subTest(changed=changed):
                self.assertIsNone(axis_catalog.manifest_details(TEAM, {**manifest, **changed}, codes))
        self.assertIsNone(axis_catalog.manifest_details(TEAM, manifest, [self.workshop_code()]))  # 工坊那份也没配置
        own = raw_details(scenes=['general'])
        self.assertEqual(axis_catalog.manifest_details(TEAM, {**manifest, 'details': own}, codes)['scenes'],
                         ['general'])  # 本地自己有的优先

    def test_merge_keeps_details_from_either_side(self):
        workshop = axis_catalog.workshop_entries([self.workshop_code(raw_details())], overrides={})
        local = [axis_catalog._entry_from_text(TEAM, axis_catalog.SOURCE_LOCAL, 'Danjin_Rover_Shorekeeper', '楽山',
                                               '1.0.0', '旧说明', local_folder='x', is_live=True)]
        [merged] = axis_catalog.merge_local_into_workshop(workshop, local)
        self.assertEqual(merged.local_folder, 'x')
        self.assertIsNotNone(merged.details)
        old_index = axis_catalog.workshop_entries([self.workshop_code()], overrides={})
        local_with = [axis_catalog._entry_from_text(TEAM, axis_catalog.SOURCE_LOCAL, 'Danjin_Rover_Shorekeeper', '楽山',
                                                    '1.0.0', '旧说明', details=raw_details(), local_folder='x')]
        [merged] = axis_catalog.merge_local_into_workshop(old_index, local_with)
        self.assertIsNotNone(merged.details)

    def test_cache_stamp_follows_the_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'workshop_codes.json'
            self.assertIsNone(axis_catalog.workshop_cache_stamp(path))
            axis_catalog.save_workshop_codes([self.workshop_code(raw_details())], path)
            self.assertIsNotNone(axis_catalog.workshop_cache_stamp(path))
            [code] = axis_catalog.load_cached_workshop_codes(path)
            self.assertEqual(code['details']['notes'], raw_details()['notes'])

    def test_same_version_packages_lend_the_details_with_the_same_title(self):
        """同作者同版本号的两个包(进入光明的绯洛穗 2链洛 / 0链洛 都是 1.0.0): 按说明第一行借对的那份; 都对不上借第一份。"""
        two = {**self.workshop_code(raw_details(scenes=['tower'])), 'description': '稳定轮椅轴，2链\n样本', 'filename': 'a.zip'}
        zero = {**self.workshop_code(raw_details(scenes=['matrix'])), 'description': '稳定轮椅轴，0链\n样本',
                'filename': 'b.zip'}
        manifest = {'name': 'Danjin_Rover_Shorekeeper', 'author': '楽山', 'version': '1.0.0'}
        for description, scenes in (('稳定轮椅轴，0链\n本地的说明', ['matrix']), ('稳定轮椅轴，2链', ['tower']),
                                    ('别的说明', ['tower']), ('', ['tower'])):
            with self.subTest(description=description):
                details = axis_catalog.manifest_details(TEAM, {**manifest, 'description': description}, [two, zero])
                self.assertEqual(details['scenes'], scenes)


class EndgameTipTest(unittest.TestCase):
    """自动打本「用哪份轴」的悬停: 带配置的显示卡片, 下面是这页自己的几行; 没配置的照旧纯文字。"""

    class Book:
        @staticmethod
        def chain(name, rover_form=None):
            return {'Danjin': 2, 'Rover': 6}.get(name)

    def tip(self, details, warnings=()):
        from types import SimpleNamespace
        from src.gui.EndgameTab import EndgameTab
        entry = axis_catalog._entry_from_text(TEAM, axis_catalog.SOURCE_WORKSHOP, 'Danjin_Rover_Shorekeeper', '楽山',
                                              '1.0.0', '丹瑾暗主守岸人轴\n<旧说明>', details=details)
        page = SimpleNamespace(book=self.Book())
        page._chain_tip = EndgameTab._chain_tip.__get__(page)
        page._details_tip = EndgameTab._details_tip.__get__(page)
        candidate = SimpleNamespace(entry=entry, order=tuple(TEAM), warnings=list(warnings), hints=[])
        return EndgameTab._choice_tip(page, candidate)

    def test_card_with_page_lines(self):
        text = self.tip(raw_details(notes='标题\n' + '长' * 400), warnings=['说明里<没写>模态'])
        self.assertTrue(text.startswith('<div>'))  # 富文本: Qt 悬停按 HTML 画
        self.assertIn('<table', text)  # 三个人的格子
        self.assertIn('楽山 1.0.0', text)
        self.assertIn('你的命座: ', text)
        self.assertIn('没填命座', text)  # 守岸人没填
        self.assertIn('说明里&lt;没写&gt;模态', text)  # 这页的提示照样转义
        self.assertIn('长' * 300 + '…', text)  # 说明截到 300 字
        self.assertNotIn('长' * 301, text)

    def test_old_code_stays_plain_text(self):
        text = self.tip(None)
        self.assertFalse(text.startswith('<'))
        self.assertIn('<旧说明>', text)


class ExportDialogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication, QWidget
        from ok.ui.qt.kit.theme import theme
        cls.app = QApplication.instance() or QApplication([])
        cls.window = QWidget()
        cls.window.resize(1200, 900)
        theme.install(cls.window)

    def dialog(self, details):
        from src.gui.CharacterCodeTab import ExportTeamDialog
        return ExportTeamDialog(TEAM, {'name': 'n', 'author': 'a', 'version': '1.0.1', 'details': details}, self.window)

    def test_prefill_round_trips(self):
        expected = clean_details(raw_details(), TEAM)
        dialog = self.dialog(raw_details())
        self.assertEqual(dialog._checked_details(), expected)
        values = dialog.values()
        self.assertEqual(values['details'], expected)
        self.assertEqual(values['version'], '1.0.1')

    def test_slot_swap_and_scene_rules(self):
        dialog = self.dialog(raw_details())
        dialog.cards[2].slot_combo.setCurrentIndex(0)  # 守岸人改 1 号位: 和丹瑾对调
        self.assertEqual([card.class_name for card in dialog.cards], ['ShoreKeeper', 'Rover', 'Danjin'])
        self.assertEqual([card.slot_combo.currentIndex() for card in dialog.cards], [0, 1, 2])
        dialog.scene_buttons['general'].setChecked(True)
        self.assertFalse(dialog.scene_buttons['matrix'].isChecked())
        dialog.scene_buttons['wastes'].setChecked(True)
        self.assertFalse(dialog.scene_buttons['general'].isChecked())
        self.assertEqual(dialog._checked_details()['scenes'], ['wastes'])

    def test_style_is_single_choice_and_required(self):
        dialog = self.dialog(raw_details(style=None))
        self.assertIsNone(dialog._checked_details())
        dialog.style_buttons['coco'].setChecked(True)
        dialog.style_buttons['wastes_upper'].setChecked(True)
        self.assertFalse(dialog.style_buttons['coco'].isChecked())
        self.assertEqual(dialog._checked_details()['style'], 'wastes_upper')

    def test_workshop_table_shows_the_style(self):
        from src.gui.CharacterCodeTab import WorkshopDialog
        base = {'members': TEAM, 'team': ', '.join(TEAM), 'description': 'x', 'author': 'a', 'version': '1.0.0'}
        dialog = WorkshopDialog([{**base, 'details': raw_details()}, {**base, 'details': raw_details(style=None)}, base,
                                 {**base, 'style': 'coco'},  # 工坊标的: 旧包没有 details 也有
                                 {**base, 'style': 'coco', 'details': raw_details()}],  # 作者填的优先
                                parent=self.window)
        headers = [dialog.table.horizontalHeaderItem(column).text() for column in range(dialog.table.columnCount())]
        column = headers.index(dialog.tr('Rotation type'))
        self.assertEqual([dialog.table.item(row, column).text() for row in range(5)],
                         [dialog.tr('Easy'), '—', '—', dialog.tr('Hardcore'), dialog.tr('Easy')])
        self.assertIsNotNone(dialog.table.cellWidget(0, len(headers) - 1))

    def test_workshop_table_shows_and_filters_the_scenes(self):
        from src.gui.CharacterCodeTab import WORKSHOP_UNTAGGED, WorkshopDialog
        base = {'members': TEAM, 'team': ', '.join(TEAM), 'description': 'x', 'author': 'a', 'version': '1.0.0'}
        codes = [{**base, 'details': raw_details()},  # 矩阵+深塔, 作者填的
                 {**base, 'scenes': ['wastes', 'tower']},  # 工坊标的: 老包没有 details
                 {**base, 'scenes': ['general']}, base]
        dialog = WorkshopDialog(codes, parent=self.window)
        headers = [dialog.table.horizontalHeaderItem(column).text() for column in range(dialog.table.columnCount())]
        column = headers.index(dialog.tr('Scene'))
        tower, wastes = dialog.tr('Tower'), dialog.tr('Wastes')
        self.assertEqual([dialog.table.item(row, column).text() for row in range(4)],
                         [f"{dialog.tr('Matrix')}/{tower}", f'{tower}/{wastes}', dialog.tr('General'), '—'])
        for scene, rows in (('', [0, 1, 2, 3]), ('matrix', [0, 2]), ('tower', [0, 1, 2]), ('wastes', [1, 2]),
                            ('farm4c', [2]), ('general', [2]), (WORKSHOP_UNTAGGED, [3])):
            with self.subTest(scene):
                dialog.scene_filter_combo.setCurrentIndex(dialog.scene_filter_combo.findData(scene))
                self.assertEqual([codes.index(code) for code in dialog.filtered_codes], rows)

    def test_four_star_has_no_signature(self):
        dialog = self.dialog(raw_details())
        danjin = next(card for card in dialog.cards if card.class_name == 'Danjin')
        weapons = [danjin.weapon_combo.itemData(index) for index in range(danjin.weapon_combo.count())]
        self.assertNotIn('signature', weapons)

    def test_empty_prefill_is_not_accepted(self):
        dialog = self.dialog({'members': [{'char': name} for name in TEAM]})
        self.assertIsNone(dialog._checked_details())


if __name__ == '__main__':
    unittest.main()
