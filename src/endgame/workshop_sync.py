"""工坊索引自己跟着工坊更新: 自动打本页打开、三个本开打前都拉一次, 不用玩家点「刷新工坊索引」。

12-31 实机: 工坊加了定位, 电脑上的索引还是加之前拉的, 全自动凹分认不出进阶轴, 绯洛穗少了一级。
连不上不报错, 接着用上次的; 几分钟内拉过的不再拉。拉到的比手上的旧时不会盖掉(见 axis_catalog.update_workshop_codes)。
"""
import threading
import time

from ok import Logger
from src.endgame.axis_catalog import refresh_workshop_codes, workshop_cache_stamp

logger = Logger.get_logger(__name__)

SYNC_SECONDS = 300  # 拉到以后这么久不再拉(GitHub 那个入口自己也缓存 5 分钟)
SYNC_RETRY = 120  # 没连上的过这么久再试
TASK_WAIT = 20  # 开打前最多等这么久, 还没拉完就先用上次的(后台接着拉, 下次用上)

SYNC_NEW, SYNC_SAME, SYNC_FAILED = 'new', 'same', 'failed'

_lock = threading.Lock()
_next_time = 0.0


def sync_workshop():
    """拉一次工坊索引(放后台线程, 同时叫几次只拉一次)。返回 SYNC_NEW 内容变了 / SYNC_SAME 没变或刚拉过 / SYNC_FAILED 没连上。"""
    global _next_time
    with _lock:
        if time.monotonic() < _next_time:
            return SYNC_SAME
        before = workshop_cache_stamp()
        try:
            refresh_workshop_codes()
        except Exception as e:  # noqa: BLE001 连不上、内容不对: 接着用上次的
            logger.warning(f'workshop index: sync failed, keep the cached one: {e}')
            _next_time = time.monotonic() + SYNC_RETRY
            return SYNC_FAILED
        _next_time = time.monotonic() + SYNC_SECONDS
        return SYNC_NEW if workshop_cache_stamp() != before else SYNC_SAME


def follow_workshop(task):
    """打本任务开打前: 拉一次索引再配队。在后台线程拉, 这边隔一会儿看一眼, 玩家点停止马上能停。"""
    result = []
    worker = threading.Thread(target=lambda: result.append(sync_workshop()), name='workshop_sync', daemon=True)
    worker.start()
    deadline = time.time() + TASK_WAIT
    while worker.is_alive() and time.time() < deadline:
        task.sleep(0.1)
    state = result[0] if result else SYNC_FAILED
    if state == SYNC_NEW:
        task.log_info('工坊索引有更新, 用新的')
    elif state == SYNC_FAILED:
        task.log_info('工坊没连上, 用上次的索引')
