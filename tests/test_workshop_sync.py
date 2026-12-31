import io
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib.error import URLError

from src.char import Workshop
from src.endgame import axis_catalog, workshop_sync
from src.endgame.workshop_sync import SYNC_FAILED, SYNC_NEW, SYNC_SAME

GITHUB, CDN, FASTLY = Workshop.WORKSHOP_BASE_URLS
HOUR = 3600


def index(name):
    return json.dumps({'teams': [{'team': '安可', 'members': ['Encore'], 'codes': [{'name': name}]}]}).encode()


class Answer(io.BytesIO):
    def __init__(self, content, age=None):
        super().__init__(content)
        self.headers = {} if age is None else {'Age': str(age)}


def served(answers):
    """answers: {入口: (内容, 放了多少秒) 或 异常}; 没写的连不上。返回 (替换 open_url, 问过哪些入口)。"""
    asked = []

    def open_url(request, timeout):
        base = next(base for base in Workshop.WORKSHOP_BASE_URLS if request.full_url.startswith(base))
        asked.append(base)
        answer = answers.get(base, URLError('timed out'))
        if isinstance(answer, Exception):
            raise answer
        return Answer(*answer)

    return mock.patch.object(Workshop, 'open_url', open_url), asked


class WorkshopIndexTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'codes.json'

    def update(self, answers):
        patch, asked = served(answers)
        with patch:
            names = [code['name'] for code in axis_catalog.update_workshop_codes(self.path)]
        return names, [code['name'] for code in axis_catalog.load_cached_workshop_codes(self.path)], asked

    def test_github_first(self):
        self.assertEqual(self.update({GITHUB: (index('新'), None), CDN: (index('旧'), 9 * HOUR)}),
                         (['新'], ['新'], [GITHUB]))

    def test_mirrors_pick_the_newest(self):
        """12-31 实机: cdn.jsdelivr 放了 9.4 小时(没有定位), fastly.jsdelivr 放了 4.2 小时(有定位)。"""
        self.assertEqual(self.update({CDN: (index('旧'), 33956), FASTLY: (index('新'), 15221)}),
                         (['新'], ['新'], [GITHUB, CDN, FASTLY]))
        taken = self.path.stat().st_mtime  # 记的是内容是几点的, 不是几点拉的
        self.assertAlmostEqual(time.time() - taken, 15221, delta=30)

    def test_older_index_does_not_replace_the_cache(self):
        self.update({GITHUB: (index('新'), None)})
        self.assertEqual(self.update({CDN: (index('旧'), 9 * HOUR)})[:2], (['新'], ['新']))
        stamp = time.time() - 10 * HOUR
        os.utime(self.path, (stamp, stamp))  # 缓存更旧: 备用入口的也比它新
        self.assertEqual(self.update({CDN: (index('旧'), 9 * HOUR)})[:2], (['旧'], ['旧']))
        stamp = time.time() + 5 * HOUR
        os.utime(self.path, (stamp, stamp))  # 改过系统时间: 不能永远不更新
        self.assertEqual(self.update({GITHUB: (index('新'), None)})[:2], (['新'], ['新']))

    def test_broken_answers(self):
        self.update({GITHUB: (index('手上的'), None)})
        self.assertEqual(self.update({GITHUB: (b'<html>', None), CDN: (index('备用'), 0)})[0], ['备用'])
        for answers in ({}, {GITHUB: (b'<html>', None)}):
            with self.assertRaisesRegex(ValueError, '工坊连不上'):
                self.update(answers)
        self.assertEqual(axis_catalog.load_cached_workshop_codes(self.path)[0]['name'], '备用')  # 缓存不动

    def test_stamp_follows_the_content(self):
        self.assertIsNone(axis_catalog.workshop_cache_stamp(self.path))
        self.update({GITHUB: (index('一'), None)})
        first = axis_catalog.workshop_cache_stamp(self.path)
        os.utime(self.path, (1, 1))
        self.assertEqual(axis_catalog.workshop_cache_stamp(self.path), first)  # 没变就不用重读目录
        self.update({GITHUB: (index('二'), None)})
        self.assertNotEqual(axis_catalog.workshop_cache_stamp(self.path), first)


class SyncTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch.object(workshop_sync, '_next_time', 0.0))
        self.clock = 1000.0
        self.enterContext(mock.patch.object(workshop_sync.time, 'monotonic', lambda: self.clock))

    def sync(self, refresh, stamps=(1, 1)):
        refresh = mock.Mock(side_effect=refresh)
        with mock.patch.object(workshop_sync, 'refresh_workshop_codes', refresh), \
                mock.patch.object(workshop_sync, 'workshop_cache_stamp', side_effect=list(stamps)):
            return workshop_sync.sync_workshop(), refresh.call_count

    def test_sync(self):
        self.assertEqual(self.sync(lambda: 1, (1, 2)), (SYNC_NEW, 1))
        self.assertEqual(self.sync(lambda: 1), (SYNC_SAME, 0))  # 刚拉过
        self.clock += workshop_sync.SYNC_SECONDS + 1
        self.assertEqual(self.sync(lambda: 1), (SYNC_SAME, 1))

    def test_failed_sync_tries_again_later(self):
        self.assertEqual(self.sync(ValueError('工坊连不上')), (SYNC_FAILED, 1))
        self.assertEqual(self.sync(lambda: 1)[1], 0)
        self.clock += workshop_sync.SYNC_RETRY + 1
        self.assertEqual(self.sync(lambda: 1, (1, 2)), (SYNC_NEW, 1))


class FollowWorkshopTest(unittest.TestCase):
    def follow(self, sync, sleep=time.sleep):
        logs = []
        with mock.patch.object(workshop_sync, 'sync_workshop', sync):
            workshop_sync.follow_workshop(SimpleNamespace(sleep=sleep, log_info=logs.append))
        return logs

    def test_logs(self):
        self.assertEqual(self.follow(lambda: SYNC_NEW), ['工坊索引有更新, 用新的'])
        self.assertEqual(self.follow(lambda: SYNC_SAME), [])
        self.assertEqual(self.follow(lambda: SYNC_FAILED), ['工坊没连上, 用上次的索引'])

    def test_does_not_wait_forever(self):
        hung = threading.Event()
        self.addCleanup(hung.set)
        with mock.patch.object(workshop_sync, 'TASK_WAIT', 0.2):
            self.assertEqual(self.follow(hung.wait), ['工坊没连上, 用上次的索引'])

    def test_stop_while_waiting(self):
        hung = threading.Event()
        self.addCleanup(hung.set)
        with self.assertRaises(KeyboardInterrupt):  # 玩家点了停止: sleep 里抛出来, 不用等拉完
            self.follow(hung.wait, sleep=mock.Mock(side_effect=KeyboardInterrupt))


if __name__ == '__main__':
    unittest.main()
