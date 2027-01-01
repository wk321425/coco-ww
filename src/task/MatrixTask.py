"""自动矩阵(终焉矩阵): 按「自动打本」页的配队打分和角色编队页读到的疲劳, 一队队挑人、选增幅回路、开打、看结算,
点「下一队伍」接着打, 打到疲劳用完(或打满设定的队数)。界面和挑队规则见 src/endgame/matrix_run.py。

和深塔一样: 每队打之前把这队的队伍代码覆盖挂到任务上, 打完撤掉, configs/custom_teams 一个文件都不动;
不从任务页启动, 从「自动打本」页的「开始自动矩阵」启动。

12-09 实机看过(没开打): 索拉指南 → 奇点扩张「前往」→ 主页(选中下一个空队)右下「开始挑战」→ 编队页 → 点圆圈 →
角色编队页(点一下卡进队、再点一下拿掉, 和深塔一样)。角色列表翻页点右边的滚动条, 不用滚轮(后台滚轮游戏不一定认,
见 formation.SCROLLBAR_X)。没练的角色(卡上自己的等级低于设定)和用户点名的人从「模板角色」页签选(90 级模板版,
和原角色共用疲劳); 也可以设成没练的不上场。用谁只看「自动打本」用人里勾的人(三个本共用),
列表上有、没勾的不上, 日志里提一句。
增幅回路每队单独选(配队表「增幅」那格, 按队里的人存, 见 src/endgame/matrix_buffs.py): 打开增幅回路页先读四张卡的名字,
照这队选的卡名找第几张; 没单独选的用设置里的默认第几个。
打的时候切人 10 秒切不上(多半倒了, 矩阵里不复活), 这一局不再切他(12-09 第 13 队 1 级灯灯开场倒了, 框架反复切她
白等了 5 回 10 秒)。
进场以后和深塔一样走到开战标记按 F, 计时照深塔的位置读: 12-09 第 14 队实机打通(前往 → 开打 → 结算页读分 →
「下一队伍」→ 下一队编队页)。
12-15 用户要的(看了 12-15 那轮实打):
- 站到开战标记上先等 5 秒再按 F(有的角色进战斗前要等几秒才有 BUFF), 计时还在走就不等。
- 有人倒了(切人切不上 / 框架看到复苏道具框)直接重开: 场内 esc 菜单点「重新挑战」, 一队最多重开 3 次(凑分的队 1 次); 菜单里没有、
  重开满了就打完这一局。矩阵场内的菜单还没实机看过, 照深塔的点。
- 结算页当前总积分有往上滚的动画: 每 0.3 秒读一次, 连续两次一样才算数, 最多等 2 秒; 再用总积分核对队伍得分
  (开打前总积分 − 这个位置原来的记录 + 这队得分 = 结算页总积分), 得分左边的金色三角被认成「1」(373 → 1373)、
  去掉开头的 1 正好对上就用去掉的, 别的对不上只记日志。
稳态协议是低难度的、会复写(用户 12-09 说的): 「自动打本」矩阵页签没勾「打稳态协议」(默认不勾)时只打奇点扩张。
还没核对的(对不上会停下, 画面存到 screenshots/matrix): 稳态协议, 当成和奇点扩张同一套页面。
「重置全部」任何时候都不点; 弹出来的确认框里写着重置/清空的一律点取消(下面重打那一处除外)。
两种打法(「自动打本」页每个本各选各的, settings.mode_style): 按配队表 = 上面这套原来的规矩, 奇点扩张照表上排的一队队打
(手选的、自动的都照, 有人上不了才现挑, 见 matrix_run.choose_team 的 table);
全自动分析(12-14 用户要的分支) = 不看手选(配队表上手选的增幅也不看), 用出分模型(matrix_model)挑队排先后、按伤害构成选卡,
打差了重打或换队(下面); 重打几次、凹几次、避不避怪抗都是程序自己定的, 页面上不设(12-31 用户要的)。奇点扩张两种打法每队开打前都读这期的怪、现在打到哪, 每局记下来给出分模型学
(按配队表只记、不拿它挑队, 12-14 用户要的; 只编队不开打的按配队表不读, 见 reads_model)。
打差了重打(12-14 用户要的, 只在全自动分析): 一队打完比出分模型估的少得多(或有人倒了), 就在这个位置重打: 结算页「返回」回这个位置的编队页
再打; 重打完点「下一队伍」弹「成绩确认」覆盖框, 新的分高点确认、不然取消, 都进下一队; 还要再打就回主页选中这一行点
「重新挑战」(提示框写着保存了才清记录, 只对最后打的那队这么做)。同一队打两次还不行换一队(椰果轴和轮椅轴分开数), 最多试三队, 留分最高的。
重打不多扣疲劳: 只算留下的那次。规矩见 matrix_run.next_try。
打得不差也再打(12-18 用户要的): 按这队一局的分上下浮动多少(出分模型学的), 估同一队带同一张卡再打一局比现在的记录
多拿多少分(matrix_run.retry_gain), 够 LUCK_GAIN(1000 分)就再打, 一个位置连同打差了的一共最多多打
SLOT_RETRIES 次。分高的强队一局浮动的分多, 主要是它们会再打。
增幅回路(12-15 用户要的, 全自动分析): 每期第一次打开增幅回路页读四张卡的说明, 拆成效果
(matrix_cards), 按这队的伤害构成(damage_profile 的角色标签)算每张卡让这队伤害乘多少, 选最大的, 日志里写排名;
队里有双模态的人先带模态对应的那张(爱弥斯聚爆 → 异常效应, 震谐 → 谐度破坏; matrix_model.prefer_mode_card);
最好的两张估得差不多(差不到 4%)、这队这期没带第二张打过, 就在这个位置换第二张再打一次(不多扣疲劳), 留分高的,
出分模型记下带哪张卡打了多少, 以后照它修正。
共鸣模态(12-16 用户要的): 队里有双模态的人(心、爱弥斯、洛瑟菈、达妮娅、琳奈)时, 编好队点「前往」左边的 ✦ 切到这支队
该用的模态(set_modes)。用哪个: 轴的说明写了的照写的, 没写的按队友定(characters.MODE_RULES); 挑队(体系对不对得上怪)、
选增幅也按这个模态算(选增幅看面板上实际是哪个: 没切成、定不下来时和打算用的不一样)。
算力支援(特殊回路, 12-30 用户要的, 只在奇点扩张): 献祭三个限定五星的全部疲劳, 这队敌人受伤最终 +45%。
按配队表打的(12-31 用户要的): 哪队用、献祭谁在配队表「增幅」那格选好(table_aids)。下面几行说的是全自动分析:
用不用、献祭谁由玩家在开打前的弹窗里定(gui/MatrixAidDialog, 建议的人见 matrix_aid), 不从弹窗开的不用。献祭的人疲劳必须
是满的(两点的用掉一点也不行), 从第一队起就留着不上场; 给换掉本来那张卡多拿分最多的队(matrix_run.aid_note)。
有人不满、次数没了、选不上: 不换别人献祭, 这队带普通的卡, 留着的人放回去。12-30 实机: 点「确认」不弹框, 直接回编队页;
只是占住, 次数和疲劳都还没扣(开打才扣), 那三个人在列表里灰着。带着它打完一局、重打还在不在没试过: 重打时方块里还有才接着用。
"""
import os
import re
import threading
from dataclasses import dataclass, replace
import time

import cv2

from ok import Logger, TaskDisabledException
from src.endgame.axis_catalog import KIND_ADVANCED, KIND_FILL, KIND_GENERIC, MODE_MATRIX, build_catalog
from src.endgame.characters import DUAL_MODES, ROVER, all_characters, char_info, match_member, member_zh, team_zh
from src.endgame.damage_profile import missing_profiles, team_damage
from src.endgame.formation import (
    AID_CIRCLES, AID_CONFIRM_REF, AID_LIST, AID_SCROLLBAR_SPAN, BUFF_SLOT_BOX, BUFF_TAB_SPECIAL, LEARNED_FOLDER, LIST_TAB_CENTERS, MATRIX_MODE_BUTTON, MODE_TITLE_BOX, REF_WIDTH,
    SCROLLBAR_END_SLACK, SCROLLBAR_SPAN, SCROLLBAR_X, TAB_OWN, TAB_TEMPLATE, TEAM_CIRCLES, TOWER_LIST, UNKNOWN_MEMBER,
    HeadLibrary,
    aid_in_slot, buff_confirm_enabled, buff_pending, buff_slot_filled, buff_tab, card_boosted, card_click_point, card_crop, card_element, card_exhausted,
    fatigue_box,
    fatigue_ocr_image, fatigue_readers, find_card, is_selected_card, level_box, list_scrollbar, list_tab,
    matrix_mode_button_shown, parse_fatigue, parse_level, read_team_circles, scan_cards, scrollbar_page_down,
    selected_cards, unknown_cards,
)
from src.endgame.last_runs import save_last_run
from src.endgame.matrix_aid import AID_MEMBERS, aid_groups, fatigue_spent, full_fatigue
from src.endgame.matrix_run import (
    BOOSTS_TITLE_RE, COCO_TRIES, FULL_LEVEL, LOW_CHOICES, LOW_TEMPLATE, LUCK_GAIN, MATRIX_TITLE_RE, MIDDLE_TRIES,
    OVERWRITE_RE, PAGE_BOOSTS, PAGE_BUFF,
    PAGE_DIALOG, PAGE_HUB, PAGE_LIST, PAGE_MAIN, PAGE_MATRIX, PAGE_OVERWRITE, PAGE_PERIODIC, PAGE_RESULT, PAGE_TEAM,
    PAGE_UNKNOWN, PAGE_WORLD, PORTRAIT_Y, RECHALLENGE_RE, RETRY_CARD, RETRY_COCO, RETRY_FLOOR, RETRY_LUCK,
    RETRY_MIDDLE, RETRY_SAME, RETRY_SWAP, SLOT_RETRIES, Attempt,
    MatrixResult, Page, any_team_left, check_team_score, coco_of, coco_step, middle_of,
    choose_team, fill_result, find_team_row, handpicked, is_low, next_try, parse_current_score, parse_members, parse_overwrite,
    parse_page, parse_result, parse_sub, parse_team_info, parse_total_score, portrait_x, refund, resist_zh,
    retry_gain, settle_unseen, skipped_low, spend, template_members, total_settled, worth_trying,
)
from src.endgame.matrix_buffs import (
    load_titles, resolve, save_titles, stored_choice, texts_from_boxes, titles_from_boxes,
)
from src.endgame.matrix_affixes import chip_titles
from src.endgame.matrix_cards import AID_TITLE, close_second, describe_ranking, parse_card
from src.endgame.matrix_model import (
    FightRecord, MatrixState, MatrixStore, Progress, advance, broken, card_boost, card_for, find_enemy, lead_of,
    low_points, misread, parse_enemy, parse_strip, profile_key, raise_to_floor, recorded_chains, team_systems,
)
from src.endgame.matrix_model import fight as simulate_fight
from src.endgame.planner import (
    MATRIX_LABELS, MATRIX_SINGULARITY, MATRIX_STABLE, axis_id, candidate_pools, matrix_team_counts, plan_matrix,
)
from src.endgame.roster import load_roster
from src.endgame.settings import is_auto, load_settings, matrix_stable, mode_style, plan_options, style_label
from src.endgame.workshop_sync import follow_workshop
from src.endgame.team_code import (
    build_overrides, code_tag, ensure_local_copy, note_program_f_press, put_opener_on_field, use_team_code,
)
from src.task.BaseCombatTask import BaseCombatTask, CharDeadException, NotInCombatException, TeamChangedException
from src.task.TowerTask import (
    BOOK_LIST_BOX, BOOK_PANEL_BOX, CONFIRM_TEXT, EXIT_TEXT, GO_TEXT, LIST_MAX_PAGES, MODE_TITLE_TEXT, PAUSE_MENU_BOX,
    PROBE_MAX, TowerTask, _join,
)
from src.task.arena_common import (  # noqa: F401 START_* 单测从这里引
    FAILED_SWITCH, FAILED_SWITCH_WINDOW, START_CHECK_TIME, START_PRESSES, FallenWatch, StartCheck,
)
from src.task.WWOneTimeTask import WWOneTimeTask
from src.task.task_icons import task_icon

logger = Logger.get_logger(__name__)

# ---- 界面位置(相对坐标; 带 REF 的是 2560x1440 下的像素, 12-09 用户截图量的) ----
TITLE_BOX = (0.0, 0.0, 0.42, 0.17)  # 左上角标题 + 子模式名
BOTTOM_BOX = (0.0, 0.84, 1.0, 0.96)  # 下面一排按钮
DIALOG_BOX = (0.2, 0.25, 0.8, 0.75)  # 「提示」确认框
DIALOG_CANCEL_POINT = (0.335, 0.627)
TEAM_NUMBER_REF = (1215, 950, 1360, 1065)  # 编队页圆圈左边的队号「01」
ENEMY_BOX = (0.44, 0.06, 0.70, 0.21)  # 怪的名字和「热熔抗性」
ROUND_BOX = (0.03, 0.63, 0.30, 0.72)  # 「第1轮 得分倍率:1.00」
ENEMY_PANEL_BOX = (0.44, 0.33, 0.92, 0.60)  # 怪名下面: 危机演进几个词条、「推荐特性 声骸技能体系」(12-14 实机)
STRIP_BOX = (0.05, 0.73, 0.43, 0.88)  # 左下怪头像条: 选中那只的「R4」「80.73%」(12-14 实机)
# 怪的词条(12-20 实机): 怪名下面「危机演进」那排(基础特性 / 危机演进·X / 危机应对·乘胜追击), 点一个在中间弹出说明卡
# (名字、说明、下面「点击空白处关闭」), 点空白处关掉
AFFIX_ROW_BOX = (0.45, 0.27, 0.97, 0.335)
AFFIX_TEXT_BOX = (0.40, 0.43, 0.61, 0.79)  # 说明卡上名字下面的说明
AFFIX_TEXT_X, AFFIX_TEXT_HALF = 0.504, 0.12
AFFIX_HINT_BOX = (0.38, 0.85, 0.62, 0.91)
AFFIX_HINT_TEXT = re.compile('空白处')
AFFIX_CLOSE_POINT = (0.156, 0.625)  # 左边怪的立绘(没开着说明时点了也没反应)
ENEMY_COUNT = 5  # 每轮几只怪
# 共鸣者强化(12-14 实机): 编队页点右上角关两次到险境强袭页, 右下「共鸣者强化」; 进去左边两列头像(名字在头像下),
# 右边选中那个人的名字、标签、「⚡+1 … 疲劳值增加1点」、强化技能说明。列表没有滚动条, 后台滚轮能滚(一格约 14 像素)
CLOSE_REF = (2410, 84)  # 右上角关闭
BOOST_ENTRY_BOX = (0.74, 0.70, 0.98, 0.90)  # 险境强袭页右下「敌方图鉴」「共鸣者强化」两个入口
HUB_PANEL_BOX = (0.74, 0.25, 0.97, 0.70)  # 险境强袭页右边 稳态协议 / 奇点扩张 两块
BOOST_DETAIL_BOX = (0.42, 0.32, 0.96, 0.62)  # 角色编队页右边: 「洛可可已获得强化」和下面的说明(有共鸣模态那排的往下挪一截)
GO_BOX = (0.70, 0.85, 0.99, 0.95)  # 右下「⚡1 前往」
GO_POINT = (0.863, 0.90)
LIST_CONFIRM_BOX = (0.75, 0.85, 0.99, 0.97)  # 角色编队页右下「确定」
LIST_CONFIRM_POINT = (0.863, 0.913)
DETAIL_NAME_BOX = (0.415, 0.10, 0.62, 0.16)  # 角色编队页右边详情的名字(点了哪张卡)
BUFF_CARD_XS = (0.149, 0.392, 0.636, 0.879)  # 增幅回路四张卡的中心 x
BUFF_CARD_HALF = 0.12
BUFF_CARD_Y = 0.55  # 点卡身(下半截的说明): 点上面的图标不算选中(12-09 实机)
BUFF_TAG_BOX = (0.02, 0.15, 0.99, 0.24)  # 卡右上角「已选择」(这队已经装上的那张)那一行
BUFF_TITLE_BOX = (0.02, 0.37, 0.99, 0.43)  # 四张卡的名字那一行(「通用强化」…; 12-09 实机截图 4 张都读得出)
BUFF_TEXT_BOX = (0.02, 0.43, 0.99, 0.84)  # 卡名下面的说明(到「确认」那排按钮上面; 每期第一次进来读一次)
BUFF_CONFIRM_BOX = (0.75, 0.85, 0.99, 0.98)
BUFF_CONFIRM_POINT = (0.879, 0.899)
# 有「通常回路」「特殊回路」页签的新版式(12-29 实机 S3): 卡和「确认」整个往下挪
BUFF_TABBED_TITLE_BOX = (0.02, 0.39, 0.99, 0.45)  # 用原来的框切掉字的下半截, 「异常」读成「景堂」「显常」
BUFF_TABBED_TEXT_BOX = (0.02, 0.45, 0.99, 0.84)
BUFF_TABBED_CONFIRM_POINT = (0.865, 0.944)
BUFF_NORMAL_TAB_POINT = (0.107, 0.137)  # 「通常回路」页签
BUFF_SPECIAL_TAB_POINT = (0.274, 0.137)  # 「特殊回路」页签(算力支援)
AID_LEFT_REF = (1140, 1200, 1440, 1262)  # 特殊回路页「剩余使用次数：2」(照原样读会丢掉那个 2, 照疲劳牌子放大了读)
AID_LEFT_TEXT = re.compile(r'次[数數]\D{0,3}(\d)')
AID_CONFIRM_BOX = (0.40, 0.88, 0.60, 0.94)  # 特殊回路页的「确认」
AID_CONFIRM_POINT = (0.5, 0.91)
BUFF_OPEN_TRIES = 2  # 点编队页的方块打不开增幅回路, 一共点几次
RESULT_LEFT_BOX = (0.03, 0.18, 0.35, 0.45)  # 结算页左边 队伍得分 / 当前总积分 / 挑战进度
RESULT_BUTTON_BOX = (0.55, 0.85, 0.99, 0.96)  # 结算页右下「返回」「下一队伍」(左下的「重新挑战」不在框里)
RESULT_RETURN_POINT = (0.707, 0.909)
TEAM_SCORE_BOX = (0.03, 0.26, 0.20, 0.44)  # 编队页左边「总积分 673」「当前队伍得分 0」(12-14 实机)
OVERWRITE_BOX = (0.05, 0.08, 0.95, 0.92)  # 「成绩确认 是否覆盖奇点扩张队伍1的记录?」整个框(12-14 实机)
OVERWRITE_CANCEL_POINT = (0.565, 0.836)  # 那个框的「取消」
OVERWRITE_CONFIRM_POINT = (0.80, 0.836)  # 那个框的「确认」
MAIN_LIST_BOX = (0.45, 0.20, 0.97, 0.78)  # 主页右边队伍列表(12-14 截图: 每行左边队号「14 ·」, 右边「+1240」)
MAIN_ROW_CLICK_X = 0.80  # 选中一行: 点在「第4轮 1/5」和得分中间, 不点头像
RECHALLENGE_TEXT = re.compile(r'^\s*(重新挑战|重新挑戰)\s*$')  # 主页选中打过的一行后右下的按钮
RECHALLENGE_CONFIRM_POINT = (0.656, 0.626)  # 重新挑战提示框的「确认」(12-14 截图)
RECORDED_MIN = 100  # 编队页「当前队伍得分」到这么多才算这队打过了
RESULT_BUTTONS_TEXT = re.compile(r'下一队伍|下一隊伍|^\s*返回\s*$')  # 结算页右下, 宏来问打完没有时看
SKIPPED_NEXT = 'next'  # 打完没见到结算页, 已经在下一队的编队页
SKIPPED_SAME = 'same'  # 打完没见到结算页, 回到了刚打完这队的编队页
SKIPPED_POPUP = 'popup'  # 重打完没见到结算页, 已经弹出覆盖框
MAIN_BUTTON_BOX = (0.45, 0.84, 0.99, 0.96)

MATRIX_BOOK_TEXT = re.compile(r'终焉矩阵|終焉矩陣')
BOOST_ENTRY_TEXT = BOOSTS_TITLE_RE  # 险境强袭页右下的入口; 12-14 实机 OCR 读成「共鸣者強化」
SUB_TITLE_TEXT = re.compile(r'稳态协议|穩態協議|奇点扩张|奇點擴張')
NEXT_TEXT = re.compile(r'下一队伍|下一隊伍')
NEXT_TRIES = 3  # 点了「下一队伍」没换页, 一共点几次
CARD_TRIES = 3  # 选人的列表里点一张卡没反应, 一共点几下
CARD_WAIT = 0.7  # 点完过 0.8 秒还没变, 再看这么久才补点: 点一下进队、再点一下出队, 变得晚的不能急着再点
GO_TRIES = 3  # 编队页点「前往」没反应, 一共点几次
GO_WAIT = 4.0  # 点完过 2 秒还停在编队页, 再等这么久才补点
SAME_TEAM = 'same team'  # select_members、change_members 返回的「怎么再试」: 点击没点上, 这一队重新编一次
BACK_TRIES = 3  # 重打时每一步(回打过的位置路上的、成绩确认框)没反应一共点几次
BACK_WAIT = 5.0  # 点一次等换页几秒(实机点完两秒多就换好了)
RESULT_RETURN_TEXT = re.compile(r'^\s*返回\s*$')
MAIN_START_TEXT = re.compile(r'^\s*(前往|开始挑战|開始挑戰|继续挑战|繼續挑戰|开始|開始)\s*$')  # 「重新挑战」「重置全部」对不上
BUFF_TAG_TEXT = re.compile(r'^\W*已')  # 第 4 张卡右边露不全, 只剩「已选」, 会读成「已达」「已送」(12-29 实机)
CANCEL_TEXT = re.compile(r'^\s*取消\s*$')
DESTRUCTIVE_TEXT = re.compile(r'重新挑战|重新挑戰|重置|清空|清除')  # 确认框里写着这些的一律取消

LIST_SETTLE = 0.6  # 点了滚动条等列表停稳
MODE_BUTTON_WAIT = 3.0  # 回到编队页等「前往」左边的 ✦ 出来多久
RESULT_READ_INTERVAL = 0.3  # 结算页每隔这么久读一次, 当前总积分连续两次一样才算数(有往上滚的动画)
RESULT_SETTLE_TIME = 2.0  # 最多等它停这么久
PRE_FIGHT_WAIT = 5.0  # 走到开战标记以后等几秒再按 F: 有的角色进战斗前要等几秒才有 BUFF(12-15 用户要的)
RESTART_LIMIT = 3  # 打的时候有人倒了直接重开, 一队最多重开几次(12-15 用户要的)
FILL_RESTART_LIMIT = 1  # 凑分的队(FILL_KINDS)最多重开几次: 12-30 桃祈/丹瑾/秧秧重开满 3 次多花四分半, 只打出 436 分
FILL_KINDS = (KIND_GENERIC, KIND_FILL)  # 凑分的队: 按定位凑的、凑数的
RESTART_TEXT = re.compile(r'^\s*(重新挑战|重新挑戰|再次挑战|再次挑戰)\s*$')  # 场内 esc 菜单(深塔的是「返回」「重新挑战」)
RESTART_CONFIRM_TIME = 4  # 点了重新挑战等确认框多久
RESULT_BUTTON_TOP = 0.8  # 「重新挑战」在画面这么靠下 = 结算页左下那个(实机 0.91), 场内菜单的在中间(0.63)
RECORDS_RESET_TEXT = re.compile(r'之后的所有记录|之後的所有記錄|后续所有队伍|後續所有隊伍|重置全部')  # 会清掉别的队记录的框
OVER_PAGES = (PAGE_RESULT, PAGE_TEAM, PAGE_OVERWRITE)  # 这一局打完了: 结算页 / 结算页被按过去了(编队页、覆盖框)
COMBAT_TIME_OUT = 420  # 一队最多打多久
ARENA_MARKER, ARENA_RUNNING = 'marker', 'running'  # 进场后: 有开战标记(走过去按 F) / 计时已经在走
REARM_GRACE = 3  # 计时读不到、脱战时等下一只怪的次数
SUB_CHOICES = {'奇点扩张': MATRIX_SINGULARITY, '稳态协议': MATRIX_STABLE}
CAPTURE_FOLDER = os.path.join('screenshots', 'matrix')
TAB_LABELS = {TAB_OWN: '角色选择', TAB_TEMPLATE: '模板角色'}
# 按了 F 看挑战开没开起来、切不上的人当他倒了: 和深塔、海墟共用(arena_common)
# 持宏队伍(和自己带切人的轴)切人不走框架, 切不上人只打一句警告接着按(12-18 卡夏风第 3 次倒到只剩一个才出结算):
# 任务看号码键和队伍 HUD(谁按的、谁读的都算), 一个人一直切不过去当他倒了, 跟框架切人 10 秒没切上一样
SWITCH_KEYS = {'1': 0, '2': 1, '3': 2}
SWITCH_BURST_GAP = 1.0  # 同一个号码键隔这么久以上再按, 算又切了一回
SWITCH_STUCK = 2.0  # 这一回按了这么久还没切过去(MacroKit 切一回最多等 2.5 秒)
SWITCH_DEAD_AFTER = 10.0  # 切了两回以上、从第一回算起这么久一直没切过去(中间一次都没到场): 当他倒了(跟框架的 10 秒一样;
# 怪的时缓、大招演出一回切不上常有, 两回隔开 10 秒还切不上的少)
SWITCH_REFUSED_WITHIN = 0.5  # 按了号码键这么久以内看到队伍 HUD 在、停在别人身上: 游戏没让切(HUD 整个不在的不算)


def axis_word(entry):
    """日志里说用的哪种轴: 椰果轴 / 进阶轴 / 轮椅轴 / 普通轴 …(没标定位的进阶、椰果分不出, 都叫椰果轴)"""
    return '椰果轴' if entry.kind == KIND_ADVANCED and not entry.style else f'{entry.kind_label}轴'


def _points(value):
    return '(估不出)' if value is None else f'{value:.0f}'


@dataclass
class SwitchTries:
    """一直没切过去的一个人: 从哪一刻开始切、这一回从哪一刻开始按、最后按的一下、切了几回、有没有看到游戏没让切。"""
    since: float
    burst_at: float
    last: float
    bursts: int = 1
    refused: bool = False


class SlotRun:
    """一个位置(一队)打的几次: 开打时的进度、这一轮一只怪满血的分(判断打差了用)、编队页读到的、开打前的总积分、
    现在的记录是哪一次(覆盖框里留下的)、结果表里这一队那行、这是这次第几队。"""

    def __init__(self, job, result, start, unit, info=None, total_before=None, row=-1, index=1):
        self.number, self.label = job.number, job.label
        self.start, self.unit, self.info, self.total_before = start, unit, info, total_before
        self.row, self.index = row, index
        self.best_job, self.best_result = job, result
        self.jobs, self.attempts = [], []
        self.ranking = []  # 第一次开打前按伤害构成排的增幅回路 [(卡名, 倍数)](只有全自动分析自己挑的卡才有)
        self.card = ''  # 第一次带的卡
        self.floor = None  # 还在用椰果(进阶)轴凹: 凹不出来保底用的轮椅(普通)轴 planner.Candidate
        self.middle = None  # 椰果轴凹满了先换的进阶轴 planner.Candidate; 没有、已经打过了 None
        self.floor_expected = None  # 保底的轴从这开打的估分: 椰果、进阶轴打到它就算凹出来了
        self.floor_word = '轮椅轴'  # 保底的是哪种轴(日志里说)
        self.coco = False  # 这个位置用椰果轴凹过
        self.coco_from = 0  # 从第几次开始是现在这队在凹(换上来的队也先凹, 前面几次是别的队打的)
        self.unsettled = None  # 重打完、成绩确认框还没点成的那次 (MatrixJob, MatrixResult)

    @property
    def best_score(self):
        return float(self.best_result.team_score or 0)

    def add(self, job, attempt):
        self.jobs.append(job)
        self.attempts.append(attempt)

    def start_coco(self, job, floor_expected, card):
        """刚打完的这次(已经 add 了)是 job 的椰果(进阶)轴第一次凹: 记下后面换的进阶轴、保底的轴、它带同一张卡 card
        从这开打的估分。"""
        self.floor, self.coco, self.floor_word = job.floor, True, axis_word(job.floor.entry)
        self.middle = job.middle
        self.floor_expected, self.card = floor_expected, card
        self.coco_from = len(self.attempts) - 1

    @property
    def coco_attempts(self):
        """现在这队从开始凹到现在打的几次。"""
        return self.attempts[self.coco_from:]

    @property
    def stage_attempts(self):
        """现在这队用刚才那种轴(椰果 / 进阶)打的几次。"""
        middle = self.jobs[-1].entry.is_middle
        return [attempt for job, attempt in zip(self.jobs[self.coco_from:], self.coco_attempts)
                if job.entry.is_middle == middle]

    def tried_scores(self):
        """现在这队用椰果、进阶轴各打了几次多少分, 日志里说: '椰果轴凹了 2 次(7000、8000), 进阶轴打了 1 次(9000)'。"""
        said = []
        for middle, verb in ((False, '凹'), (True, '打')):
            tried = [(job, attempt) for job, attempt in zip(self.jobs[self.coco_from:], self.coco_attempts)
                     if job.entry.is_middle == middle]
            if not tried:
                continue
            scores = '、'.join(f'{attempt.score:.0f}' for _job, attempt in tried)
            restarts = sum(attempt.restarts for _job, attempt in tried)
            if restarts:
                scores += f'; 局里重开 {restarts} 次'
            said.append(f'{axis_word(tried[0][0].entry)}{verb}了 {len(tried) + restarts} 次({scores})')
        return ', '.join(said)


class MatrixTask(StartCheck, FallenWatch, WWOneTimeTask, BaseCombatTask):
    CONFIG_SUB = '打哪个'
    CONFIG_BUFF = '增幅回路选第几个'
    CONFIG_MAX = '最多打几队'
    CONFIG_RESIST = '避开怪抗的属性'
    CONFIG_REHEARSAL = '只编队不开打'
    CONFIG_SHOTS = '存过程截图'
    CONFIG_LEVEL = '低于几级算没练'
    CONFIG_LOW = '没练的角色'
    CONFIG_TEMPLATES = '这些角色也用模板'
    CONFIG_TARGET = '总积分到多少就停'

    game_to_front = True

    # 深塔任务里和深塔页面无关的几段直接借来用: 索拉指南、等页面、场内开战点(角色列表翻页不借: 矩阵点滚动条)
    wait_page = TowerTask.wait_page
    open_book_periodic = TowerTask.open_book_periodic
    in_arena = TowerTask.in_arena
    esc_world_confirm = TowerTask.esc_world_confirm
    check_screen = TowerTask.check_screen
    ref_box = TowerTask.ref_box
    click_ref = TowerTask.click_ref
    wheel_at = TowerTask.wheel_at
    dismiss_arena_details = TowerTask.dismiss_arena_details
    find_start_marker = TowerTask.find_start_marker
    switch_modes = TowerTask.switch_modes
    switch_mode = TowerTask.switch_mode
    read_mode = TowerTask.read_mode
    modes_not_set = TowerTask.modes_not_set
    # 角色列表、滚动条在画面哪一段: 平时是编队的, 选献祭的人时换成 AID_LIST(use_aid)
    list_layout, list_span = TOWER_LIST, SCROLLBAR_SPAN

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = '自动矩阵'
        self.description = '按「自动打本」页的配队, 自动给终焉矩阵一队队编队、选增幅、开打'
        self.icon = task_icon('boss')
        self.visible = False  # 从「自动打本」页启动, 任务页不列
        self.default_config.update({
            self.CONFIG_SUB: '奇点扩张',
            self.CONFIG_BUFF: 1,
            self.CONFIG_MAX: 0,
            self.CONFIG_RESIST: True,
            self.CONFIG_REHEARSAL: False,
            self.CONFIG_SHOTS: False,
            self.CONFIG_LEVEL: FULL_LEVEL,
            self.CONFIG_LOW: LOW_TEMPLATE,
            self.CONFIG_TEMPLATES: '',
            self.CONFIG_TARGET: 0,
        })
        self.config_type[self.CONFIG_SUB] = {'type': 'drop_down', 'options': list(SUB_CHOICES)}
        self.config_type[self.CONFIG_LOW] = {'type': 'drop_down', 'options': list(LOW_CHOICES)}
        self.config_description.update({
            self.CONFIG_SUB: '奇点扩张能打很多队(打到疲劳用完); 稳态协议会复写, 「自动打本」矩阵页签勾了「打稳态协议」才打',
            self.CONFIG_BUFF: '按配队表打, 配队表里没单独选增幅的队用这个: 按从左到右的位置(1~4); 点不上就往后顺延',
            self.CONFIG_MAX: '0 = 打到疲劳用完',
            self.CONFIG_RESIST: '按配队表打, 现挑的队(表上的上不了)看它: 怪抗某个属性时, 先上主C不是这个属性的队; '
                                '全自动分析总是避开',
            self.CONFIG_REHEARSAL: '只给下一队编好队、选好增幅, 不点前往(先看编得对不对)',
            self.CONFIG_SHOTS: '每队的编队、结算画面存到 screenshots/matrix',
            self.CONFIG_LEVEL: '编队时读卡上自己练到几级, 低于这个算没练',
            self.CONFIG_LOW: '没练的角色上场时从「模板角色」里选(90 级, 继承原角色的共鸣链), 或者不上场',
            self.CONFIG_TEMPLATES: '另外点名从「模板角色」里选的人(四星、不常用的), 例: 秧秧, 桃祈',
            self.CONFIG_TARGET: '奇点扩张总积分到这个数就停(拿满档位就够时用): 强的队先上, 不重打; 0 = 不停',
        })
        self.add_first_run_alert('自动矩阵会真的一队队开打, 每上一次队每人扣 1 点疲劳(这期内不会恢复)。'
                                 '第一次建议先勾「只编队不开打」, 看编得对不对。')
        self.heads = HeadLibrary(learned_folder=LEARNED_FOLDER)
        self.results = []
        self.fatigue = {}
        self.levels = {}  # 类名 -> 自己练到几级(角色选择页签的卡上读的)
        self.banned = set()
        self.chosen = ()  # 用户点名用模板的
        self.rover_form = None
        self.scanned = False
        self.listed = set()  # 角色选择列表上看到了能上的卡的人
        self.pools = None
        self.planned = {}
        self.table = {}  # 照着打的配队表 {第几队: 队}(只有按配队表打奇点扩张时有)
        self.auto = False  # 这次是「全自动分析」打法(prepare 照「自动打本」页存的设)
        self.aid_plan = ()  # 开打前弹窗里定的献祭名单(三个一组 = 用一次算力支援), 开始跑时拿走; 不从弹窗开的是空的
        self.aid_last = None  # 上一回弹窗里定的名单(再开始时先照它勾); None = 这次开程序还没问过
        self.aid_groups = []  # 还没献祭的几组: 从第一队起就留着不上场(excluded)
        self.table_aids = {}  # 按配队表打: 配队表上哪几队用算力支援 {第几队: 献祭的三个人}
        self.planned_count = None  # 配队表里这个子模式定了几队(加过、删过队才有)
        self.team_limit = 0  # 这次打满几队就停(配队表定的队数和「最多打几队」取小的); 0 = 打到疲劳用完
        self.sub = MATRIX_SINGULARITY
        self.roster = None  # 用人里勾的人(读完列表后对一下谁没勾)
        self.settings = {}  # 「自动打本」页存的选项(每队选哪张增幅回路在这里)
        self.fallen = set()  # 这一局切不上的人(号位), 不再切他
        self.switch_target = (None, 0.0)  # 最近一次挑的切人目标和时刻
        self.died = None  # 这一局谁倒了(中文名; 不知道是谁写「有人」), 要重开
        self.restarts = 0  # 这一队有人倒了重开了几次
        self.restart_cap = RESTART_LIMIT  # 这一队最多重开几次(凑分的队 FILL_RESTART_LIMIT)
        self.restart_off = False  # 这一队不再重开(场内菜单里没找到「重新挑战」)
        self.coco_restarts = None  # 这一局是椰果轴凹分: 有人倒了最多重开几次(凹的次数还剩几次); None = restart_cap
        self.switch_watch = False  # 正在打(combat_loop 里队伍代码出招的时候): 看号码键和队伍 HUD, 一直切不上的当倒了
        self.switch_thread = None  # 打的那个线程(只在它上面停下队伍代码)
        self.switch_tries = {}  # 号位 -> SwitchTries: 按了号码键还没切过去的
        self.reset_model()

    def reset_model(self):
        """出分模型这次用的: 学到的东西(matrix_model.MatrixStore)、这期的怪、这一队开打时的进度、
        打完还没记的上一队(下一队编队页读到进度再记)、上一队结算页读到的现在打到第几只、这队选的增幅卡名。"""
        self.store = None
        self.season = None
        self.fixed_lineups = []  # 同一个主C换上的标准队(matrix_run.compare_lineups 记的), 后面几队接着照它排
        self.enemy_text = ''
        self.start_progress = None
        self.pending = None
        self.next_index = None
        self.buff_title = ''
        self.card_ranking = []  # 这队选卡时按伤害构成排的 [(卡名, 倍数)]; 卡是配队表里选的、没读到说明的是 []
        self.modes_now = {}  # 这队双模态的人在面板上实际是哪个模态 {类名: 模态}(没读出来的不在里面)
        self.cards_read = set()  # 这次已经读过说明的卡名(没读出来的也不再读)
        self.total_before = None  # 这队开打前编队页的总积分(结算页被按过去时拿来算得分, 核对结算页的队伍得分)
        self.slot_record = 0  # 这个位置开打前的记录(编队页的当前队伍得分; 没打过是 0, 重打是原记录)
        self.result_skipped = None
        self._over_checked = 0.0
        self.slot_info = None  # 这个位置编队页读到的(队号、怪抗什么); 换队重打时挑队用
        self.retrying = False  # 正在重打(结算页被按过去时不能按总积分差算分)
        self.code_tags = {}  # 这次每份轴的代码指纹(code_of 记的, 一次只算一遍)
        self.fight_code = ''  # 这一局用的代码的指纹(记进学习记录)

    # ---------------- 入口 ----------------

    def run(self):
        WWOneTimeTask.run(self)
        self.results = []
        self.fatigue = {}
        self.levels = {}
        self.banned = set()
        self.rover_form = None
        self.scanned = False
        self.listed = set()
        self.reset_model()
        self.check_screen()
        self.info_set(self.name, '准备配队')
        try:
            follow_workshop(self)  # 先跟上工坊的更新(新轴、改过的定位)再配队
            self.prepare()
            self.take_aid_plan()
            self.run_teams()
        finally:
            self.flush_pending()
            self.report()

    def revive_action(self):
        # 矩阵里倒人不能传送回血; 全倒就是这队打完
        return False

    def prepare(self):
        """和配队表同一套打分算出候选; 稳态协议另外按配队表排好 3 队(先在这 3 队里挑); 按配队表打奇点扩张的排好整张表照着打。"""
        settings = load_settings()
        self.sub = self.sub_to_run(settings)
        roster = load_roster()  # 「自动打本」用人里勾的人(三个本共用)
        catalog = build_catalog()
        options = plan_options(settings, MODE_MATRIX)  # 全自动分析: 不看配队表上手选的(见 settings.for_style)
        self.auto = is_auto(settings, MODE_MATRIX)
        self.roster, self.settings = roster, settings
        self.pools = candidate_pools(catalog, roster, MODE_MATRIX, options)
        # 配队表里给这个子模式加过、删过队的: 打满那么多队就停(高链队一队就能打通稳态); 没改过的照旧打到疲劳用完
        self.planned_count = matrix_team_counts(options.matrix_teams).get(self.sub)
        self.planned, self.table, self.table_aids = {}, {}, {}
        if self.sub == MATRIX_STABLE or not self.auto:
            plan = plan_matrix(catalog, roster, options)
            teams = {pick.key[2]: pick.candidate for pick in plan.picks if pick.key[1] == self.sub}
            if self.sub == MATRIX_STABLE:
                self.planned = teams
            else:
                self.table = teams
                self.table_aids = {key[2]: names for key, names in plan.aids.items()}
        if not self.pools.ranked:
            raise RuntimeError('勾的人凑不出矩阵的队, 先在「自动打本」的用人里勾上要用的角色')
        self.log_info(f'自动矩阵: 打{MATRIX_LABELS[self.sub]} · {style_label(mode_style(settings, MODE_MATRIX))}, '
                      f'能用的队 {len(self.pools.ranked)} 支')
        self.chosen, unknown = parse_members(self.config.get(self.CONFIG_TEMPLATES), list(all_characters()))
        if self.table:
            self.log_info('照配队表打: ' + ', '.join(
                f'{number} {team_zh(team.order or team.members, team.entry.rover_form)}'
                + ('(手选)' if handpicked(self.pools, self.sub, number) else '')
                for number, team in sorted(self.table.items())))
        if self.chosen:
            self.log_info('这些人从模板角色里选: ' + '、'.join(member_zh(name) for name in self.chosen))
        if unknown:
            self.log_info('「这些角色也用模板」里认不出: ' + '、'.join(unknown))

    def sub_to_run(self, settings):
        """「打哪个」选的子模式; 「自动打本」页设成不打稳态协议(会复写)时改打奇点扩张。"""
        sub = SUB_CHOICES.get(str(self.config.get(self.CONFIG_SUB) or ''), MATRIX_SINGULARITY)
        if sub == MATRIX_STABLE and not matrix_stable(settings):
            self.log_info('「自动打本」矩阵页签没勾「打稳态协议」(稳态会复写), 改打奇点扩张')
            return MATRIX_SINGULARITY
        return sub

    def level_line(self):
        """自己的等级低于这个算没练。"""
        try:
            return max(1, int(self.config.get(self.CONFIG_LEVEL) or FULL_LEVEL))
        except (TypeError, ValueError):
            return FULL_LEVEL

    def low_policy(self):
        value = str(self.config.get(self.CONFIG_LOW) or '')
        return value if value in LOW_CHOICES else LOW_TEMPLATE

    def excluded(self):
        """挑队时当没有的人: 列表里找不到的, 加上没练又设成不上场的, 还有留着要献祭的(算力支援)。"""
        held = {name for group in self.aid_groups for name in group}
        return self.banned | skipped_low(self.levels, self.level_line(), self.low_policy(), self.chosen) | held

    def note_unlisted(self):
        """列表上有能上的卡、用人里没勾的人: 不拿来配队(没勾就是不用), 日志里提一句。
        (12-09 上午这里曾经自动补进候选。)"""
        if self.roster is None:
            return
        known = all_characters()
        missing = sorted((name for name in self.listed if name in known and name != ROVER
                          and not self.roster.has(name)), key=member_zh)
        if missing:
            self.log_info('游戏列表里有、用人里没勾的(没拿来配队, 要用就在「自动打本」的用人里勾上): '
                          + '、'.join(member_zh(name) for name in missing))

    def templates_for(self, order):
        """这一队里从「模板角色」页签选的人。"""
        return template_members(order, self.levels, self.level_line(), self.low_policy(), self.chosen)

    def preferred(self, number):
        """稳态协议先在配队表排好的 3 队里挑, 这一队排的那支在最前。"""
        if not self.planned:
            return ()
        first = self.planned.get(number)
        rest = [candidate for key, candidate in sorted(self.planned.items()) if key != number]
        return tuple(([first] if first is not None else []) + rest)

    def table_rows(self):
        """照着打的配队表 {第几队: 队}; 设了「总积分到多少就停」的要强的先上, 只照手选的几队, 别的照旧现挑。"""
        if not self.target_score():
            return self.table
        return {number: team for number, team in self.table.items() if handpicked(self.pools, self.sub, number)}

    def max_teams(self):
        try:
            return max(0, int(self.config.get(self.CONFIG_MAX) or 0))
        except (TypeError, ValueError):
            return 0

    def target_score(self):
        """「到多少分停」: 奇点扩张总积分到这个数就停, 强的先上、不重打; 0 = 不停(稳态协议不管它)。"""
        if getattr(self, 'sub', None) != MATRIX_SINGULARITY:
            return 0
        try:
            return max(0, int(self.config.get(self.CONFIG_TARGET) or 0))
        except (TypeError, ValueError):
            return 0

    def target_reached(self):
        """在编队页看总积分到了「到多少分停」没有(读不出不算到)。"""
        target = self.target_score()
        if not target:
            return False
        total, _score = self.read_left_panel()
        if total is None or total < target:
            return False
        self.log_info(f'总积分 {total} 到了 {target}, 停下(停在下一队的编队页)')
        return True

    def buff_position(self):
        """没有选哪张卡时用第几个: 按配队表照设置, 全自动分析第一个(算不出选哪张的时候)。"""
        if self.auto:
            return 1
        try:
            return min(4, max(1, int(self.config.get(self.CONFIG_BUFF) or 1)))
        except (TypeError, ValueError):
            return 1

    def avoid_resisted(self):
        """避不避开怪抗的属性: 按配队表照设置, 全自动分析总是避开。"""
        return self.auto or bool(self.config.get(self.CONFIG_RESIST, True))

    # ---------------- 主流程 ----------------

    def remaining_teams(self, index):
        """算上第 index 队还要打几队(打满就停的才有; 挑队时只在最强的这么多支里按出场顺序挑); None = 打到疲劳用完。"""
        limit = getattr(self, 'team_limit', 0)
        return max(1, limit - index + 1) if limit else None

    def run_teams(self):
        self.go_to_team_page()
        limit = self.max_teams()
        if self.planned_count and (not limit or self.planned_count < limit):
            limit = self.planned_count
            self.log_info(f'配队表里{MATRIX_LABELS[self.sub]}排了 {limit} 队, 打满就停')
        self.team_limit = limit
        target = self.target_score()
        if target:
            self.log_info(f'总积分到 {target} 就停: 估分高的队先上, 不重打')
        fought = 0
        while True:
            if self.target_reached():
                return
            job = self.setup_team(fought + 1)
            if job is None:
                return
            if self.config.get(self.CONFIG_REHEARSAL):
                self.record(job, '编好了', '只编队不开打, 停在这一队的编队页')
                return
            self.coco_restarts = self.hard_tries(job.entry) - 1 if job.floor is not None else None
            result = self.fight_team(job)
            if result is None:
                return  # 失败已经记了: 不知道打没打成, 停下来让人看
            fought += 1
            spend(self.fatigue, job.order)
            self.note_fight(job, result)
            self.record(job, '打完', result.summary() + self.fight_notes())
            skipped = self.result_skipped
            if skipped == SKIPPED_SAME:
                self.log_info('停下: 停在刚打完这一队的编队页(再点前往是重打), 接着打要先进下一队的编队页')
                return
            if not skipped and not target:  # 到多少分停: 不重打, 下一队照样加分
                if not self.improve_slot(job, result, fought):
                    return
                skipped = self.result_skipped
            if limit and fought >= limit:
                self.log_info(f'打满 {limit} 队, 停下(停在下一队的编队页, 下次从这接着打)')
                if not skipped:
                    self.leave_result()
                return
            left = any_team_left(self.pools, self.fatigue, self.excluded(), self.rover_form)
            if not left and self.aid_groups:
                self.drop_aid('别的人凑不出队了, 算力支援还没用上')
                left = any_team_left(self.pools, self.fatigue, self.excluded(), self.rover_form)
            if not left:
                self.log_info('剩下的人凑不出队了, 停下')
                if not skipped:
                    self.leave_result()
                return
            if skipped:
                continue  # 已经在下一队的编队页
            if not self.click_next_team():
                self.log_info('结算页没有「下一队伍」(这个模式打满了), 停下')
                self.click_result_return()
                return

    # ---------------- 认页面 ----------------

    def read_page(self):
        self.next_frame()
        if self.in_team_and_world():
            return Page(PAGE_WORLD)
        title = _join(self.ocr(*TITLE_BOX, name='matrix_title'))
        page = parse_page(title)
        if page.kind in (PAGE_LIST, PAGE_BUFF, PAGE_PERIODIC, PAGE_OVERWRITE):
            return page
        center = _join(self.ocr(*DIALOG_BOX, name='matrix_dialog'))
        bottom = _join(self.ocr(*BOTTOM_BOX, name='matrix_bottom')) if MATRIX_TITLE_RE.search(title) else ''
        page = parse_page(title, bottom, center)
        if page.kind == PAGE_UNKNOWN and self.on_hub():
            page = Page(PAGE_HUB)
        logger.debug(f'matrix page {page} title={title!r} bottom={bottom!r}')
        return page

    def on_hub(self):
        """是不是险境强袭页(矩阵封面)。标题是这一季的名字, 每季换、还是艺术字(S3「心明魇灭」12-29 实机读成「小明庵下」),
        所以看右边: 稳态协议 / 奇点扩张 两块和「共鸣者强化」入口都在就是。"""
        return bool(self.ocr(*BOOST_ENTRY_BOX, match=BOOST_ENTRY_TEXT, name='matrix_boost_entry')
                    and self.ocr(*HUB_PANEL_BOX, match=SUB_TITLE_TEXT, name='matrix_hub_cards'))

    def wrong_sub(self, page):
        return bool(page.sub) and page.sub != self.sub

    # ---------------- 进矩阵 ----------------

    def go_to_team_page(self):
        """从大世界、索拉指南或矩阵里任何一页走到要打的模式的下一队编队页。"""
        unknown = settling = 0
        for _ in range(15):
            page = self.read_page()
            if self.wrong_sub(page):
                self.log_info(f'现在在{MATRIX_LABELS[page.sub]}, 退出去换{MATRIX_LABELS[self.sub]}')
                self.send_key('esc', after_sleep=1.5)
                continue
            if page.kind == PAGE_TEAM:
                return
            if page.kind == PAGE_MATRIX and settling < 2:
                settling += 1  # 标题是矩阵但下面的按钮还没认出来(刚切页): 等一下再看
                self.sleep(1)
                continue
            if page.kind in (PAGE_LIST, PAGE_BUFF):
                self.send_key('esc', after_sleep=1.5)
            elif page.kind == PAGE_RESULT:
                if not self.click_next_team():
                    self.click_result_return()
            elif page.kind == PAGE_MAIN:
                self.enter_from_main()
            elif page.kind == PAGE_DIALOG:
                self.handle_dialog(confirm=False)
            elif page.kind == PAGE_OVERWRITE:
                self.cancel_overwrite()  # 不知道是哪次重打: 留原记录
            elif page.kind == PAGE_PERIODIC:
                self.enter_matrix_from_book()
            elif page.kind == PAGE_BOOSTS:
                self.click_ref(*CLOSE_REF, after_sleep=2)
            elif page.kind == PAGE_HUB:
                self.enter_from_hub()
            elif page.kind == PAGE_WORLD:
                self.open_book_periodic()
            else:
                unknown += 1
                if unknown >= 3:
                    self.capture('unknown_page')
                    self.ensure_main(esc=True, time_out=30)
                    unknown = 0
                else:
                    self.send_key('esc', after_sleep=1.5)
        self.capture('unknown_no_team_page')
        raise RuntimeError('走不到矩阵的编队页: 请从大世界开始, 或者先手动点进下一队的编队页(看得到三个圆圈和「前往」)')

    def enter_matrix_from_book(self):
        self.info_set(self.name, '进终焉矩阵')
        if entry := self.ocr(*BOOK_LIST_BOX, match=MATRIX_BOOK_TEXT, name='matrix_book_list'):
            self.click_box(entry[0], after_sleep=1.5)
        go = self.find_sub_go()
        if go is None:
            self.capture('book_no_go')
            raise RuntimeError(f'周期挑战页没找到{MATRIX_LABELS[self.sub]}的「前往」')
        self.click_box(go, after_sleep=2)
        matrix_pages = (PAGE_MAIN, PAGE_TEAM, PAGE_RESULT, PAGE_MATRIX, PAGE_DIALOG)
        if self.wait_page(lambda page: page.kind in matrix_pages, time_out=60) is None:
            self.capture('zone_not_loaded')
            raise RuntimeError('点了前往, 60 秒没进终焉矩阵')

    def find_sub_go(self):
        """周期挑战页右边 稳态协议 / 奇点扩张 两块各有一个「前往」: 每个前往归给它上方最近的那个名字。"""
        texts = self.ocr(*BOOK_PANEL_BOX, name='matrix_book_panel') or []
        titles = [text for text in texts if SUB_TITLE_TEXT.search(text.name)]
        buttons = [text for text in texts if GO_TEXT.match(text.name)]
        best = None
        for button in buttons:
            above = [title for title in titles if title.y <= button.y + button.height]
            if not above:
                continue
            nearest = max(above, key=lambda title: title.y)
            if parse_sub(nearest.name) == self.sub and (best is None or button.y < best.y):
                best = button
        return best

    def enter_from_hub(self):
        """险境强袭页: 点这个子模式那块(右边稳态协议 / 奇点扩张)。"""
        cards = self.ocr(*HUB_PANEL_BOX, match=SUB_TITLE_TEXT, name='matrix_hub_cards') or []
        card = next((card for card in cards if parse_sub(card.name) == self.sub), None)
        if card is None:
            self.capture('unknown_hub')
            raise RuntimeError(f'险境强袭页没找到{MATRIX_LABELS[self.sub]}')
        self.click_box(card, after_sleep=2)

    def enter_from_main(self):
        """矩阵主页 → 下一队的编队页。主页上怎么进还没实机看过: 只点右下明摆着是开始的按钮, 没有就停下。"""
        buttons = self.ocr(*MAIN_BUTTON_BOX, match=MAIN_START_TEXT, name='matrix_main_start')
        if not buttons:
            self.capture('unknown_main')
            raise RuntimeError('矩阵主页上没找到进下一队的按钮: 请先手动点进下一队的编队页(看得到三个圆圈和「前往」), 再点开始')
        self.log_info(f'矩阵主页: 点「{buttons[0].name}」')
        self.click_box(buttons[0], after_sleep=2)

    def handle_dialog(self, confirm):
        """「提示」确认框: confirm=True 时点确认(写着重新挑战/重置/清空的除外, 那些一律取消)。返回点了确认没有。"""
        texts = self.ocr(*DIALOG_BOX, name='matrix_dialog') or []
        message = _join(texts)
        if not texts:
            return False
        wanted = confirm and not DESTRUCTIVE_TEXT.search(message)
        button = next((item for item in texts if (CONFIRM_TEXT if wanted else CANCEL_TEXT).match(item.name)), None)
        self.log_info(f'确认框: {message} -> {"确认" if wanted else "取消"}')
        if button is not None:
            self.click_box(button, after_sleep=1.5)
        elif wanted:
            return False
        else:
            self.click_relative(*DIALOG_CANCEL_POINT, after_sleep=1.5)
        return wanted

    # ---------------- 一队: 编队、增幅 ----------------

    def read_team_info(self):
        self.next_frame()
        number_text = _join(self.ocr(*self.ref_box(TEAM_NUMBER_REF), name='matrix_team_number'))
        enemy_text = _join(self.ocr(*ENEMY_BOX, name='matrix_enemy'))
        round_text = _join(self.ocr(*ROUND_BOX, name='matrix_round'))
        info = parse_team_info(number_text, enemy_text, round_text)
        self.enemy_text = enemy_text
        logger.info(f'matrix team page: {info} number={number_text!r} enemy={enemy_text!r} round={round_text!r}')
        return info

    # ---------------- 出分模型: 读怪、读进度、记每队打了多少 ----------------

    def read_left_panel(self):
        """编队页左边 -> (总积分, 当前队伍得分): 当前队伍得分是这一队已有的得分(没打过的是 0); 读不出的是 None。"""
        text = _join(self.ocr(*TEAM_SCORE_BOX, name='matrix_team_score'))
        return parse_total_score(text), parse_current_score(text)

    def reads_model(self):
        """这次读不读这期的怪和进度: 奇点扩张才读。全自动分析拿来挑队; 按配队表只把每局的分记给出分模型学,
        所以只编队不开打时(没有分可记)不读。"""
        if self.sub != MATRIX_SINGULARITY:
            return False
        return self.auto or not self.config.get(self.CONFIG_REHEARSAL)

    def matrix_state(self, info):
        """奇点扩张: 读这期 5 只怪(每次开打读一遍)和现在打到哪, 补上一队的结束进度记下来; 返回
        matrix_model.MatrixState(全自动分析拿来挑队排先后; 按配队表只为了记这队打了多少, 挑队不用它)。
        不读(见 reads_model)、读不出来返回 None(这队照原来的规矩挑、打完不记)。"""
        if not self.reads_model():
            return None
        fallback = '这队照命座低的先上挑' if self.auto else '这队打完不记给出分模型学'
        try:
            if self.store is None:
                self.store = MatrixStore.load()
                self.store.fill_chains(self.roster)
            if self.season is None:
                self.season = self.read_season()
            progress = self.read_progress(info) if self.season is not None else None
            progress = self.check_progress(progress)
            self.finish_pending(progress)
        except TaskDisabledException:
            raise
        except Exception as e:  # noqa: BLE001 模型这块出错不能耽误打本
            logger.warning(f'matrix model: read state failed: {e}')
            self.log_info(f'出分模型读进度出错({e}), {fallback}')
            # 这队开打时在哪不知道: 别沿用上一队的进度记这队; 上一队也不知道打到哪, 只记得分
            self.start_progress = None
            self.flush_pending()
            return None
        self.start_progress = progress
        if progress is None:
            self.log_info(f'没读出现在打到第几轮、哪只、剩多少血, {fallback}')
            return None
        return MatrixState(self.season, progress, self.store, resist=self.avoid_resisted(),
                           templates=self.templates_for, fixed=self.fixed_lineups, code_of=self.code_of)

    def code_of(self, entry):
        """这份轴现在的代码指纹(team_code.code_tag; 还没下到本地的 ''), 一次跑只算一遍。"""
        key = tuple(entry.members), entry.local_folder or '', entry.runs_custom_code
        if key not in self.code_tags:
            self.code_tags[key] = code_tag(entry)
        return self.code_tags[key]

    def read_season(self):
        """点编队页左下 5 个怪头像, 一只只读名字、抗性、推荐特性(只是换着看, 不改什么); 这期还有怪没读过词条的, 再一只只
        点开词条读(read_affixes); 读完点回现在打的那只。读不全返回 None。"""
        current = parse_enemy(self.enemy_text)
        enemies, selected = [], None
        for index in range(ENEMY_COUNT):
            self.click_ref(portrait_x(index, selected), PORTRAIT_Y, after_sleep=0.8)
            selected = index
            self.next_frame()
            head = _join(self.ocr(*ENEMY_BOX, name='matrix_enemy'))
            panel = _join(self.ocr(*ENEMY_PANEL_BOX, name='matrix_enemy_panel'))
            enemy = parse_enemy(head, panel)
            logger.info(f'matrix enemy {index + 1}: {enemy} head={head!r} panel={panel!r}')
            if enemy is None:
                self.capture('unknown_enemy_panel')
                self.log_info(f'第 {index + 1} 只怪读不出名字, 这期的怪没读全(下一队再读)')
                break
            enemies.append(enemy)
        season = self.store.season_for(enemies) if len(enemies) == ENEMY_COUNT else None
        if season is not None and any(enemy.name not in (season.affixes or {}) for enemy in season.enemies):
            selected = self.read_affixes(season, selected)
        back = find_enemy(enemies, current.name) if current is not None and enemies else None
        self.click_ref(portrait_x(back if back is not None else 0, selected), PORTRAIT_Y, after_sleep=0.8)
        if season is None:
            return None
        self.log_info('这期奇点扩张: ' + ' → '.join(enemy.describe() for enemy in enemies))
        return season

    def read_affixes(self, season, selected):
        """这期还有怪没读过词条: 一只只点头像, 点开「危机演进」那排的词条(乘胜追击不点)读说明, 点空白处关掉(只是看)。
        一只怪的词条都读到了才存进学习文件(没读全的下一队再读; 读不到照推荐体系算)。返回现在选中的是第几只。"""
        found = {}
        try:
            for index, enemy in enumerate(season.enemies):
                if enemy.name in (season.affixes or {}):
                    continue
                if selected != index:
                    self.click_ref(portrait_x(index, selected), PORTRAIT_Y, after_sleep=0.8)
                    selected = index
                texts = self.read_enemy_affixes(enemy.name)
                if texts is not None:
                    found[enemy.name] = texts
        except TaskDisabledException:
            raise
        except Exception as e:  # noqa: BLE001 读不到词条不耽误打本
            logger.warning(f'matrix affixes: read failed: {e}')
            self.close_affix()
        if found and self.store.set_affixes(season, found):
            self.store.save()
            self.log_info('这期怪的词条: ' + '; '.join(f'{enemy.name} {season.affix_of(enemy).describe()}'
                                                   for enemy in season.enemies if enemy.name in found))
        return selected

    def read_enemy_affixes(self, name):
        """选中的这只怪: 「危机演进」那排每个词条点开读说明 -> {词条名: 说明}({} = 没有要读的); 有一个没读到 None。"""
        self.next_frame()
        boxes = sorted(self.ocr(*AFFIX_ROW_BOX, name='matrix_affix_row') or [], key=lambda box: box.x)
        texts = {}
        for box in boxes:
            titles = chip_titles([box.name])
            if not titles:
                continue
            self.click_box(box, after_sleep=1.0)
            self.next_frame()
            if not self.ocr(*AFFIX_HINT_BOX, match=AFFIX_HINT_TEXT, name='matrix_affix_hint'):
                self.capture('unknown_affix_popup')
                self.log_info(f'{name} 的词条「{titles[0]}」没点开, 下一队再读')
                return None
            text = texts_from_boxes(self.ocr(*AFFIX_TEXT_BOX, name='matrix_affix_text'), self.width,
                                    (AFFIX_TEXT_X,), AFFIX_TEXT_HALF)[0]
            logger.info(f'matrix affix {name} {titles[0]}: {text!r}')
            self.close_affix()
            if not text:
                self.log_info(f'{name} 的词条「{titles[0]}」说明没读出来, 下一队再读')
                return None
            texts[titles[0]] = text
        return texts

    def close_affix(self):
        """词条说明开着就点空白处关掉。"""
        self.next_frame()
        if self.ocr(*AFFIX_HINT_BOX, match=AFFIX_HINT_TEXT, name='matrix_affix_hint'):
            self.click_relative(*AFFIX_CLOSE_POINT, after_sleep=0.8)

    def read_progress(self, info):
        """现在打到哪: 第几轮看左下「第4轮」, 第几只看上一队结算页的「(1/5)」(第一队看怪名), 血量看头像条上的「80.73%」。
        读不出 None。"""
        strip = _join(self.ocr(*STRIP_BOX, name='matrix_strip'))
        logger.info(f'matrix strip: {strip!r}')
        round_tag, hp = parse_strip(strip)
        round_ = info.round or round_tag
        current = parse_enemy(self.enemy_text)
        by_name = find_enemy(self.season.enemies, current.name) if current is not None else None
        index = self.next_index if self.next_index is not None else by_name
        if by_name is not None and index is not None and by_name != index:
            logger.info(f'matrix progress: result says enemy {index + 1}, name says {by_name + 1}')
        if round_ is None or index is None or hp is None:
            return None
        if info.multiplier:
            self.store.note_multiplier(self.season, round_, info.multiplier)
        return Progress(round_, index, hp)

    def check_progress(self, progress):
        """拿上一队(还没记的那条)开打时的进度 + 它的得分(和总积分对过账, 可靠)核对这队开打时的进度:
        没读出来就用推出来的; 对不上、而且用到的分值都是从记录解出来的, 也用推出来的。"""
        record = self.pending
        if record is None or self.season is None:
            return progress
        expected, solved = advance(record.start, record.points, self.season)
        if expected is None:
            return progress
        if progress is None:
            self.log_info(f'进度没读出来, 按上一队的得分算: {self.season.label(expected)}')
            return expected
        if solved and misread(progress, expected, record.start, len(self.season.enemies)):
            self.log_info(f'读到{self.season.label(progress)}, 和上一队的得分对不上, '
                          f'按得分算: {self.season.label(expected)}')
            return expected
        return progress

    def note_fight(self, job, result):
        """打完一队: 先记成待补(结束时剩多少血要下一队编队页才读得到), 记住结算页说的现在打到第几只。"""
        self.next_index = result.current - 1 if result.current else None
        record = self.fight_record(job, result, self.start_progress)
        if record is not None:
            self.pending = record

    def fight_record(self, job, result, start):
        """这一局的学习记录(FightRecord, 还没有结束进度); 没有模型、没读到分、分比总积分还大(读错)返回 None。"""
        if self.season is None or start is None or not result.team_score:
            return None
        if result.total is not None and result.team_score > result.total:  # 12-14 实机: 768 读成 1768, 不记
            logger.warning(f'matrix model: team score {result.team_score} > total {result.total}, not recorded')
            return None
        entry = job.entry
        lead = lead_of(job.order, self.roster, entry.rover_form)
        chains = recorded_chains(job.order, self.roster, entry.rover_form)
        return FightRecord(
            season=self.season.key, members=tuple(job.order), start=start,
            points=float(result.team_score), rover_form=entry.rover_form, modes=self.modes_in_use(job),
            templates=tuple(sorted(self.templates_for(job.order))), kind=entry.kind, chain=(chains or {}).get(lead, 0),
            chains=chains, buff=self.buff_title, total=float(result.total or 0), time=time.time(),
            fallen=bool(self.fallen), code=self.fight_code)

    def store_record(self, record):
        """没留下的那一局(或被新记录换下来的原记录)直接记进学习文件: 只有开打进度和得分, 没有结束进度。"""
        if record is None or self.store is None:
            return
        try:
            self.store.add(record)
            self.store.save()
        except Exception as e:  # noqa: BLE001 存不上只记日志
            logger.warning(f'matrix model: save failed: {e}')

    def finish_pending(self, progress=None):
        """把上一队记下来(有这队开打时的进度就当它的结束进度), 存盘。"""
        record, self.pending = self.pending, None
        if record is None or self.store is None:
            return
        if progress is not None and progress.at() >= record.start.at():
            record.end = progress
        try:
            self.store.add(record)
            self.store.save()
        except Exception as e:  # noqa: BLE001 存不上只记日志
            logger.warning(f'matrix model: save failed: {e}')

    def flush_pending(self):
        """任务结束: 最后一队没有下一队的编队页, 只记得分。"""
        try:
            self.finish_pending(None)
        except Exception as e:  # noqa: BLE001
            logger.warning(f'matrix model: flush failed: {e}')

    def read_circles(self):
        """编队页三个圆圈各是谁。"""
        return read_team_circles(self.next_frame(), self.heads.all_names(), self.heads)

    def setup_team(self, index):
        """在编队页: 读队号和怪的抗性 → 挑队 → 在角色编队页换人 → 核对圆圈 → 切模态 → 选增幅。
        返回 MatrixJob; 不行返回 None(已记)。"""
        if self.read_page().kind != PAGE_TEAM:
            self.capture('unknown_not_team_page')
            self.record_label(f'第 {index} 队', '失败', '不在编队页')
            return None
        info = self.read_team_info()
        self.slot_info = info
        number = info.number or index
        label = f'{MATRIX_LABELS[self.sub]} 第 {number} 队'
        self.info_set(self.name, f'{label} 编队')
        self.total_before, score = self.read_left_panel()
        self.slot_record = 0  # 没打过的位置(打过的下面就不打了)
        if score is not None and score >= RECORDED_MIN:  # 0 误读成个位数不算; 真打过的队至少几百分
            self.record_label(label, '失败', f'这一队已经有记录了({score} 分), 再打是重打、会问要不要覆盖, 不打; '
                                            '要接着打先手动点进下一队(没打过的)的编队页')
            return None
        if info.resisted:
            self.log_info(f'{label}: 怪抗{resist_zh(info.resisted)}')
        state = self.matrix_state(info)
        if not self.auto:
            state = None  # 按配队表: 读到的只记下来给模型学, 挑队照原来的规矩
        self.settle_table_aids(number, index)
        if not self.scanned:
            self.free_held_aid()
        job, reason, again_same = None, '', 0
        for _attempt in range(5):
            filled = sum(1 for member in self.read_circles() if member is not None)
            if not self.open_list():
                reason = '打不开角色编队页'
                again_same += 1
                if again_same > 1 or self.read_page().kind != PAGE_TEAM:
                    break
                self.log_info(f'{label}: {reason}, 再开一次')
                continue
            if not self.scanned:
                self.scan_list()
                self.note_unlisted()
                self.check_aid()
            job, notes = choose_team(self.sub, number, self.pools, self.fatigue, info.resisted, self.excluded(),
                                     self.rover_form, self.preferred(number),
                                     avoid_resist=self.avoid_resisted(),
                                     remaining=self.remaining_teams(index), state=state,
                                     strong_first=bool(self.target_score()), aids=len(self.aid_groups),
                                     table=self.table_rows())
            if job is None:
                reason = '; '.join(notes)
                self.close_list()
                break
            for note in notes:
                self.log_info(f'{label}: {note}')
            job = self.coco_job(self.with_table_aid(job), label)
            self.log_info(f'{label}: {job.team_label} · {job.entry.title}')
            templates = self.templates_for(job.order)
            if templates:
                self.log_info(f'{label}: 从模板角色里选 ' + '、'.join(
                    member_zh(name) + (f'(自己 {self.levels[name]} 级)' if name in self.levels else '')
                    for name in job.order if name in templates))
            ok, reason, again = self.change_members(job, filled)
            if ok:
                break
            retry = ', 换一队再试'
            if again == SAME_TEAM:  # 没点上、圆圈对不上: 同一队重编一次, 还不行就停
                again_same += 1
                again, retry = again_same <= 1, ', 这一队重新编一次'
            self.log_info(f'{label}: {reason}' + (retry if again else ''))
            job = None
            if not again:
                break
        if job is None:
            self.capture(f'{number}_team_failed')
            self.record_label(label, '失败', reason or '编不好队')
            return None
        ok, reason = self.set_modes(job)
        if ok:
            ok, reason = self.set_buff(job)
        self.capture(f'{number}_team')
        if not ok:
            self.record(job, '失败', reason)
            return None
        return job

    def change_members(self, job, filled):
        """在角色编队页把人换成 job 这队, 点「确定」回编队页, 核对圆圈。返回 (成没成, 原因, 怎么再试), 同 select_members。"""
        ok, reason, again = self.select_members(job.order, filled)
        if not ok:
            self.close_list()
            return False, reason, again
        if not self.confirm_list():
            if self.read_page().kind == PAGE_LIST:  # 已经回到编队页就不按: esc 会把编队页也关掉
                self.close_list()
            return False, '点了确定没回到编队页', SAME_TEAM
        ok, reason = self.check_circles(job)
        return ok, reason, False if ok else SAME_TEAM

    def open_list(self):
        """编队页点圆圈(第一个没反应点第二个) → 角色编队页。"""
        for center in TEAM_CIRCLES[:2]:
            self.click_ref(*center, after_sleep=1.2)
            if self.wait_page(lambda page: page.kind == PAGE_LIST, time_out=5) is not None:
                return True
        return False

    def close_list(self, back=PAGE_TEAM):
        """不改了: esc 回编队页(改了一半的不算; 特殊回路选献祭的人是回增幅回路页 PAGE_BUFF)。"""
        for _ in range(2):
            self.send_key('esc', after_sleep=1.2)
            if self.wait_page(lambda page: page.kind == back, time_out=4) is not None:
                return True
        return False

    def confirm_list(self, back=PAGE_TEAM):
        """角色编队页右下「确定」, 回到 back 那页。认不出字只在确实还在角色编队页时点位置: 编队页同一个地方是「前往」,
        点错就开打了。"""
        buttons = self.ocr(*LIST_CONFIRM_BOX, match=CONFIRM_TEXT, name='matrix_list_confirm')
        if buttons:
            self.click_box(buttons[0], after_sleep=1.2)
        elif self.read_page().kind == PAGE_LIST:
            self.click_relative(*LIST_CONFIRM_POINT, after_sleep=1.2)
        else:
            return self.read_page().kind == back
        return self.wait_page(lambda page: page.kind == back, time_out=6) is not None

    def scan_list(self):
        """角色编队页(角色选择页签)从头翻到尾, 读每张卡是谁、还剩几点疲劳、自己练到几级, 顺便看漂泊者现在的形态。
        翻到了底: 角色库里有、列表上没看到能上的卡的人记 0 点(疲劳用光的卡灰着排在最后, 认不出来);
        没翻到底(看不到滚动条)就不下结论, 没读到的人当还有 1 点(编队时找不到再换队)。
        等级: 队里装着模板角色时, 那张模板卡(Lv.90)排在最前面, 原角色的卡照旧在列表里, 同一个人取低的。
        这期还没读过共鸣者强化的, 顺便点开带金箭头的卡读(read_card_boosts), 存进学习文件, 以后不再读。"""
        self.info_set(self.name, '读角色疲劳')
        names = self.heads.all_names()
        k = self.width / REF_WIDTH
        unknown_elements = set()
        complete = False
        from_selected = set()  # 等级是从金框卡上读的(可能是模板卡): 再看到他的卡还要读
        seen = set()  # 看到了能上的卡的人(疲劳数字没读出来也算还有)
        boosts = {} if self.season is not None and self.season.boosts is None else None
        missed = set()  # 有金箭头、强化说明没读出来的人
        if not self.switch_tab(TAB_OWN):
            self.log_info('没认出「角色选择」页签选上了没有, 照当前列表读')
        self.scroll_list_to_top()
        frame = self.next_frame()
        for _ in range(LIST_MAX_PAGES):
            cards = scan_cards(frame, names, self.heads)
            for card in cards:
                if card.insufficient:
                    if card.name:
                        self.fatigue[card.name] = 0
                    continue
                if not card.name:
                    unknown_elements.add(card_element(frame, card))
                    continue
                seen.add(card.name)
                if card.name == ROVER and self.rover_form is None:
                    self.rover_form = card_element(frame, card)
                if card.name not in self.fatigue:
                    value = self.read_fatigue(frame, card, k)
                    if value is not None:
                        self.fatigue[card.name] = value
                if card.name not in self.levels or card.name in from_selected:
                    level = self.read_level(frame, card, k)
                    if level is not None:
                        self.levels[card.name] = min(level, self.levels.get(card.name, level))
                        if card.selected:
                            from_selected.add(card.name)
                        else:
                            from_selected.discard(card.name)
            if boosts is not None:
                self.read_card_boosts(frame, cards, boosts, missed)
            bar = list_scrollbar(frame)
            if bar is not None and scrollbar_page_down(bar) is None:
                complete = True  # 滑块到底了
                break
            if not self.page_list_down(frame):
                break
            frame = self.next_frame()
        self.scroll_list_to_top()
        self.scanned = True
        self.listed = seen
        if boosts is not None and complete:
            self.save_boosts(boosts, missed)
        summary = ', '.join(f'{member_zh(name)} {value}' for name, value in sorted(
            self.fatigue.items(), key=lambda item: (-item[1], member_zh(item[0]))))
        self.log_info(f'剩余疲劳: {summary or "一个都没读到(都当 1 点)"}')
        unread = sorted(seen - set(self.fatigue), key=member_zh)
        if unread:
            self.log_info('疲劳没读出来, 当还有 1 点: ' + '、'.join(member_zh(name) for name in unread))
        line = self.level_line()
        low = sorted((name for name in self.levels if is_low(name, self.levels, line)),
                     key=lambda name: (self.levels[name], member_zh(name)))
        if low:
            action = '上场从模板角色里选' if self.low_policy() == LOW_TEMPLATE else '不上场'
            self.log_info(f'没练的(低于 {line} 级, {action}): ' + ', '.join(
                f'{member_zh(name)} {self.levels[name]}' for name in low))
        if not complete:
            self.log_info('角色列表没翻到底(没看到滚动条), 没读到的人当还有 1 点')
            return
        zero = settle_unseen(self.fatigue, self.pool_members(), unknown_elements, self.target_element, seen)
        if zero:
            self.log_info('列表上没有能上的卡, 当疲劳用光: ' + '、'.join(member_zh(name) for name in sorted(zero)))

    def read_card_boosts(self, frame, cards, boosts, missed):
        """这屏带金箭头(这期共鸣者强化有他)的卡一张张点开, 读右边的强化说明, 记进 boosts {类名: Boost};
        没读出来的人记进 missed。点卡会把人放进队里 / 拿出来, 读完点回原样。
        (险境强袭页也有「共鸣者强化」, 但从周期挑战进来的退不到那页, 12-29 实机, 所以在这里读。)"""
        k = self.width / REF_WIDTH
        for card in cards:
            if not card.name or card.name in boosts or not card_boosted(frame, card.card_left, card.card_top):
                continue
            self.click(card.x, card.y, after_sleep=0.8)
            after = self.next_frame()
            found = card_boost(self.ocr(*BOOST_DETAIL_BOX, name='matrix_boost_detail'), k)
            if is_selected_card(after, card.card_left / k, card.card_top / k) != card.selected:
                self.click(card.x, card.y, after_sleep=0.8)
            logger.info(f'matrix boost {card.name}: {found}')
            if found is not None and any(alias in found[0] for alias in char_info(card.name).aliases):
                boosts[card.name] = found[1]
                missed.discard(card.name)
            else:
                missed.add(card.name)

    def save_boosts(self, boosts, missed):
        """列表翻完一遍读到的共鸣者强化存进学习文件; 有人没读出来就先用着, 不存(下次开打再读)。"""
        self.season.boosts = dict(boosts)
        if not missed:
            try:
                self.store.set_boosts(self.season, boosts)
                self.store.save()
            except Exception as e:  # noqa: BLE001 存不上只记日志
                logger.warning(f'matrix boosts: save failed: {e}')
        self.log_info('这期共鸣者强化(你有的角色): ' + ('; '.join(
            f'{member_zh(name)} {boost.describe()}' for name, boost in boosts.items()) or '没有')
            + (f'; 没读出来: {"、".join(member_zh(name) for name in sorted(missed))}(下次开打再读)' if missed else ''))

    def read_fatigue(self, frame, card, k):
        """卡上「⚡1」的数字: 放大了读, 读不出再只留黄字读一次。都读不出 None。"""
        box = self.ref_box(fatigue_box(card.card_left / k, card.card_top / k))
        for processor in fatigue_readers(k):
            value = parse_fatigue(_join(self.ocr(*box, frame=frame, frame_processor=processor, name='matrix_fatigue')))
            if value is not None:
                return value
        return None

    def read_level(self, frame, card, k):
        """卡底下「Lv. 90」: 照疲劳牌子放大了读(直接读一位数的读不出)。读不出 None。"""
        box = self.ref_box(level_box(card.card_left / k, card.card_top / k))
        return parse_level(_join(self.ocr(*box, frame=frame, frame_processor=fatigue_ocr_image, name='matrix_level')))

    def switch_tab(self, tab):
        """角色编队页列表上面切到 tab 页签(TAB_OWN 角色选择 / TAB_TEMPLATE 模板角色), 已经在了不点。返回切到了没有。"""
        for _ in range(3):
            if list_tab(self.next_frame()) == tab:
                return True
            self.click_ref(*LIST_TAB_CENTERS[tab], after_sleep=1.0)
        return list_tab(self.next_frame()) == tab

    def pool_members(self):
        """候选队里出现的所有人(配队表能挑到的), 加上矩阵勾了的人(剩下的人会拿来凑数)。"""
        candidates = list(self.pools.ranked) + list(self.pools.natives) + [
            value for value in self.pools.manual.values() if hasattr(value, 'members')]
        names = {name for candidate in candidates for name in candidate.members}
        if self.roster is not None:
            names |= set(self.roster.owned_classes())
        return sorted(names)

    def scroll_list_to_top(self):
        """角色列表回到顶: 点滚动条最上头(后台滚轮游戏不一定认, 见 formation.SCROLLBAR_X)。"""
        bar = list_scrollbar(self.next_frame(), span=self.list_span)
        if bar is not None and bar[0] > self.list_span[0] + SCROLLBAR_END_SLACK:
            self.click_ref(SCROLLBAR_X, self.list_span[0] + 1, after_sleep=LIST_SETTLE)

    def page_list_down(self, frame):
        """角色列表往下翻 0.6 屏: 点滑块下面的滚动条。到底了、看不到滚动条、点了没动返回 False。"""
        bar = list_scrollbar(frame, span=self.list_span)
        target = scrollbar_page_down(bar, self.list_span)
        if target is None:
            return False
        self.click_ref(SCROLLBAR_X, target, after_sleep=LIST_SETTLE)
        after = list_scrollbar(self.next_frame(), span=self.list_span)
        return after is not None and after[1] > bar[1] + 1

    def select_members(self, order, filled=3):
        """在角色编队页把队里的人换成 order: 先在「角色选择」页签拿掉原来在队里的(金框卡, 模板卡也排在这里),
        再按一二三号位的顺序点; 要用模板的人切到「模板角色」页签去点。返回 (成没成, 原因, 怎么再试):
        True 换一队, SAME_TEAM 这一队重新编(点击没点上, 人没问题), False 不用再试。"""
        names = self.heads.all_names()
        missing = [name for name in order if not self.heads.has(name)]
        if missing:
            self.banned.update(missing)
            return False, '没有这些角色的头像素材: ' + '、'.join(member_zh(name) for name in missing), True
        templates = self.templates_for(order)
        if not self.switch_tab(TAB_OWN):
            return False, '切不到「角色选择」页签', SAME_TEAM
        if not self.clear_selection(filled):
            return False, '拿不掉原来队里的人', SAME_TEAM
        for name in order:
            tab = TAB_TEMPLATE if name in templates else TAB_OWN
            if not self.switch_tab(tab):
                return False, f'切不到「{TAB_LABELS[tab]}」页签', SAME_TEAM
            hit, _frame = self.find_card_scrolling(name, names)
            if hit is None:
                if tab == TAB_OWN and self.probe_for(name, names):
                    continue
                self.banned.add(name)
                return False, f'{TAB_LABELS[tab]}里没找到{member_zh(name)}', True
            if hit.insufficient:
                self.fatigue[name] = 0
                return False, f'{member_zh(name)}疲劳用光了', True
            if not hit.selected:
                logger.info(f'matrix formation: click {name} at ({hit.x:.0f},{hit.y:.0f}) score {hit.score:.2f}')
                if not self.put_in(name, hit, names):
                    return False, f'点{member_zh(name)}的卡没进队', SAME_TEAM
        return True, '', False

    def put_in(self, name, hit, names):
        """点列表里 name 的卡(find_card_scrolling 找到的 hit)让他进队。返回进没进。"""
        def look():
            card, _frame = self.find_card_scrolling(name, names)
            return (False, None) if card is None else (card.selected, (card.x, card.y))

        return self.click_card((hit.x, hit.y), look, f'{member_zh(name)}的卡')

    def click_card(self, point, look, label):
        """点选人列表里的一张卡, 等它变成选中的。look() 返回 (选中没有, 这张卡现在的点击点, 找不到了是 None)。
        没选中就是游戏没收到那一下, 补点, 一共 CARD_TRIES 下(2027-01-01 反馈: 游戏在最前面、手又动着鼠标时,
        二十几下漏了 5 下, 只点一次就停掉整个自动矩阵)。返回选中没有。"""
        for number in range(1, CARD_TRIES + 1):
            if number > 1:
                self.log_info(f'{label}没点上, 再点一次(第 {number} 次)')
            self.click(*point, after_sleep=0.8)
            deadline = time.time() + CARD_WAIT
            while True:
                selected, where = look()
                if selected:
                    return True
                if where is None:
                    return False
                if time.time() >= deadline:
                    break
                self.sleep(0.2)
            point = where
        return False

    def clear_selection(self, expected):
        """拿掉列表里在队里的卡(金框), 一般都在列表最上面。拿掉一张重看一次(列表可能重排);
        这屏拿完了还不够编队页上原来的人数, 往下翻着找。"""
        removed = clicks = 0
        self.scroll_list_to_top()
        for _ in range(LIST_MAX_PAGES + 6):
            frame = self.next_frame()
            selected = selected_cards(frame, self.list_layout)
            if selected:
                if clicks >= 6:
                    return False
                clicks += 1
                column_x, top = selected[0]
                self.click(*card_click_point(frame, column_x, top), after_sleep=0.8)
                if len(selected_cards(self.next_frame(), self.list_layout)) < len(selected):
                    removed += 1
                continue
            if removed >= expected or not self.page_list_down(frame):
                break
        self.scroll_list_to_top()
        return not selected_cards(self.next_frame(), self.list_layout)

    def find_card_scrolling(self, target, names):
        """角色列表里找 target(矩阵: 红「⚡0」算疲劳用光): 先看这屏, 没有就回到顶一页页往下翻。返回 (卡 或 None, 那帧)。"""
        frame = self.next_frame()
        hit = find_card(frame, target, names, self.heads, insufficient=card_exhausted, layout=self.list_layout)
        if hit is not None:
            return hit, frame
        self.scroll_list_to_top()
        frame = self.next_frame()
        for _ in range(LIST_MAX_PAGES):
            hit = find_card(frame, target, names, self.heads, insufficient=card_exhausted, layout=self.list_layout)
            if hit is not None:
                return hit, frame
            if not self.page_list_down(frame):
                break
            frame = self.next_frame()
        return None, frame

    def target_element(self, target):
        if target == ROVER:
            return self.rover_form
        info = char_info(target)
        return info.element if info is not None else None

    def detail_member(self):
        """角色编队页右边详情写的名字 -> 类名; 认不出 None。"""
        text = _join(self.ocr(*DETAIL_NAME_BOX, name='matrix_detail_name'))
        return match_member(text, list(all_characters())) if text else None

    def probe_for(self, target, names):
        """target 的卡用头像素材认不出(多半穿着素材里没有的皮肤): 认不出的、同元素的卡挨个点, 看右边详情写的名字;
        是他就留在队里, 不是就再点一下拿掉。点出来是谁就把卡面记下来, 下次直接认。返回 target 进队没有。"""
        self.log_info(f'列表里认不出{member_zh(target)}, 挨个点认不出的卡看看(可能穿了新皮肤)')
        element = self.target_element(target)
        k = self.width / REF_WIDTH
        self.scroll_list_to_top()
        tried = 0
        for _ in range(LIST_MAX_PAGES):
            frame = self.next_frame()
            for card in unknown_cards(frame, names, self.heads, element, insufficient=card_exhausted,
                                      layout=self.list_layout, target=target):
                if tried >= PROBE_MAX:
                    return False
                tried += 1
                crop = card_crop(frame, card)
                point = (card.x, card.y)
                selected = self.click_card(point, lambda: (is_selected_card(
                    self.next_frame(), card.card_left / k, card.card_top / k), point), '认不出的卡')
                shown = self.detail_member()
                # 没点上的时候右边写的还是上一个人: 不能拿这张卡面记成他
                if selected and shown is not None and crop is not None and self.heads.learn(shown, crop):
                    self.log_info(f'记下了{member_zh(shown)}现在的卡面(列表里认不出的皮肤)')
                logger.info(f'matrix probe: card at ({card.x:.0f},{card.y:.0f}) is {shown}, selected={selected}')
                if shown == target:
                    return selected
                if selected:
                    self.click(card.x, card.y, after_sleep=0.8)  # 不是他: 拿掉
            if not self.page_list_down(self.next_frame()):
                break
        return False

    def check_circles(self, job):
        """回到编队页看三个圆圈: 每个位置是 job 要的人(认不出是谁的圆圈算对)。"""
        circles = self.read_circles()
        if all(got == want or got == UNKNOWN_MEMBER for got, want in zip(circles, job.order)):
            self.log_info('编队好了: ' + ' / '.join(member_zh(name) for name in job.order))
            return True, ''
        shown = ' / '.join(member_zh(got) if got not in (None, UNKNOWN_MEMBER) else ('空' if got is None else '?')
                           for got in circles)
        return False, f'编队页上是 {shown}'

    def set_modes(self, job):
        """编队页: 双模态的人切到这支队用的模态(switch_modes, 和深塔一个面板), 记下面板上最后是哪个(选增幅看它)。
        返回 (成没成, 原因)。"""
        entry = job.entry
        self.modes_now = {}
        dual = [(slot, name) for slot, name in enumerate(job.order) if name in DUAL_MODES]
        if not dual:
            return True, ''
        if self.open_mode_panel():
            ok, reason = self.switch_modes(entry, job.order)
            found = {name: self.read_mode(slot, name) for slot, name in dual}
            self.modes_now = {name: mode for name, mode in found.items() if mode}
            self.send_key('esc', after_sleep=1.0)
        else:
            ok, reason = self.modes_not_set(entry, job.order, '没打开共鸣模态切换面板')
        if self.wait_page(lambda page: page.kind == PAGE_TEAM, time_out=3) is None:
            self.send_key('esc', after_sleep=1.0)  # 没关掉, 或者其实开着、标题没认出来
            if self.wait_page(lambda page: page.kind == PAGE_TEAM, time_out=3) is None:
                return False, '关不掉共鸣模态切换面板'
        return ok, reason

    def modes_in_use(self, job):
        """这队双模态的人用的模态 {类名: 模态}: 面板上读到的为准, 没读到的按打算用的(play_modes)。"""
        return {**job.entry.play_modes, **self.modes_now}

    def open_mode_panel(self):
        """点「前往」左边的 ✦ 打开「共鸣模态临时切换」。✦ 和「前往」挨着: 看到那个白圈才点。"""
        for _ in range(2):
            deadline = time.time() + MODE_BUTTON_WAIT
            while not matrix_mode_button_shown(self.next_frame()):
                if time.time() >= deadline:
                    self.capture('unknown_mode_button')
                    return False
                self.sleep(0.3)
            self.click_ref(*MATRIX_MODE_BUTTON, after_sleep=1.0)
            if self.wait_ocr(*self.ref_box(MODE_TITLE_BOX), match=MODE_TITLE_TEXT, time_out=4, name='matrix_mode_title'):
                return True
        self.capture('unknown_mode_panel')
        return False

    def buff_choice(self, job):
        """配队表里给这队单独选的增幅回路(卡名 / 位置 1~4); None = 没选, 用默认的第几个。全自动分析不看(12-31 用户)。"""
        if self.auto:
            return None
        return stored_choice(self.settings, self.sub, job.candidate.members, job.entry.rover_form)

    def read_buff_titles(self):
        """增幅回路页四张卡的名字(读不出的是 ''); 读到了就存一份给页面的「增幅」下拉显示。"""
        tabbed = buff_tab(self.next_frame()) is not None
        boxes = self.ocr(*(BUFF_TABBED_TITLE_BOX if tabbed else BUFF_TITLE_BOX), name='matrix_buff_titles')
        titles = titles_from_boxes(boxes, self.width, BUFF_CARD_XS, BUFF_CARD_HALF)
        try:
            save_titles(self.sub, titles)
        except OSError as e:
            logger.warning(f'matrix: save buff titles failed: {e}')
        return titles

    def learn_cards(self, titles):
        """这期还没存过这几张卡的说明: 读卡名下面的说明, 拆得出效果的存进学习文件(每期一次), 日志里写拆成了什么。"""
        if self.store is None or self.season is None:
            return
        wanted = [title for title in titles if title and title not in self.season.cards and title not in self.cards_read]
        if not wanted:
            return
        self.cards_read.update(wanted)
        tabbed = buff_tab(self.next_frame()) is not None
        boxes = self.ocr(*(BUFF_TABBED_TEXT_BOX if tabbed else BUFF_TEXT_BOX), name='matrix_buff_texts')
        texts = texts_from_boxes(boxes, self.width, BUFF_CARD_XS, BUFF_CARD_HALF)
        self.capture('cards_texts')
        found = {}
        for title, text in zip(titles, texts):
            if not title or title not in wanted:
                continue
            card = parse_card(title, text)
            if not card.effects:
                self.log_info(f'增幅回路「{title}」的说明没读出来(读到「{text[:40]}」)')
                continue
            found[title] = text
            note = f'增幅回路「{title}」: {card.describe()}'
            if card.unknown:
                note += f'; 没认出的条件: {"、".join(card.unknown)}(按一半时间生效算)'
            self.log_info(note)
        if found and self.store.set_cards(self.season, found):
            try:
                self.store.save()
            except Exception as e:  # noqa: BLE001 存不上下次再读
                logger.warning(f'matrix cards: save failed: {e}')

    def pick_card(self, job, titles):
        """全自动分析: 按伤害构成算这期每张卡让这队伤害乘多少(加上学到的修正), 挑最大的,
        有双模态的人先带模态对应的那张(matrix_model.prefer_mode_card);
        这期的卡没读到说明就按主C的体系挑(matrix_model.card_for)。返回卡名, 挑不出 None(用默认第几个)。
        按定位凑的、凑数的队固定选第一个, 也不换卡重打比(用户 12-30: 辅助能挂效应就选了加效应的卡, 主C吃不到)。"""
        entry = job.entry
        if entry.kind in FILL_KINDS:
            self.log_info('凑分的队, 增幅固定选第一个')
            return 1
        members = tuple(job.order)
        modes = self.modes_in_use(job)
        cards = self.season.card_list(titles) if self.season is not None else []
        if cards and self.store is not None:
            templates = tuple(sorted(self.templates_for(members)))
            ranking = self.store.card_ranking(members, entry.rover_form, modes, cards, self.roster, templates,
                                              code=self.code_of(entry))
            if ranking:
                self.card_ranking = ranking
                team = team_damage(members, entry.rover_form, modes, lead_of(members, self.roster, entry.rover_form))
                missing = missing_profiles(members, entry.rover_form)
                shown = sorted(ranking, key=lambda pair: -pair[1])
                by_mode = '、'.join(member_zh(name, modes=modes) for name in members if name in modes)
                self.log_info(f'按伤害构成选增幅: 这队 {team.describe()}'
                              + (f'(没有标签按定位估: {"、".join(member_zh(name) for name in missing)})' if missing else '')
                              + f'; {describe_ranking(shown)} → 选「{ranking[0][0]}」'
                              + ('' if shown[0] == ranking[0] else f'({by_mode}, 先带模态对应的)'))
                return ranking[0][0]
        picked = card_for(team_systems(members, entry.rover_form, modes), titles, general=False)
        if picked is None:
            return None
        self.log_info(f'这期的卡没读到说明, 按主C的体系选「{picked[1]}」')
        return picked[1]

    def set_buff(self, job, retry=False):
        """编队页右边的方块 → 增幅回路页, 选这队要的那张(配队表里单独选的, 没选的用默认第几个): 点卡身, 看它边框变亮白
        (点中); 点不上就往后顺延, 再点「确认」回编队页。要的那张就是这队已经装着的(右上角「已选择」)就不用点, 直接关掉。
        全自动分析不看配队表里选的: 按这队的伤害构成算每张卡的增伤倍数挑最大的(pick_card)。
        retry: 重打这个位置(setup_retry)。点了方块打不开增幅回路、方块里已经有卡就照用: 重打时装着的是这个位置上一次带的,
        记它的卡名(12-18 实机: 心锁莉再打那局没打开, 记录里卡名空着, 比卡、估再打都对不上); 不是重打的不知道是哪张。
        job.aid: 这队该用算力支援, 先去特殊回路献祭(use_aid), 用不上再照平常的选。"""
        previous, self.buff_title = self.buff_title, ''
        self.card_ranking = []
        if retry and AID_TITLE in (previous, getattr(job, 'card', '')):
            return self.keep_aid()
        if not self.open_buffs():
            if buff_slot_filled(self.next_frame()):
                self.buff_title = previous if retry else ''
                wanted = getattr(job, 'card', '')
                self.log_info('没打开增幅回路, 方块里已经有了, 照用'
                              + (f'(这个位置上一次带的「{previous}」)' if self.buff_title else '')
                              + (f', 要换的「{wanted}」没换上' if wanted and wanted != self.buff_title else ''))
                return True, ''
            return False, '打不开增幅回路'
        if not retry and getattr(job, 'aid', False) and self.aid_groups:
            used, reason = self.use_aid(getattr(job, 'aid_group', ()))
            if used is None:
                return False, reason
            if used:
                self.buff_title = AID_TITLE
                return True, ''
        self.to_normal_buffs()
        titles = self.read_buff_titles()
        known = load_titles(self.sub)
        try:
            self.learn_cards(titles)
        except Exception as e:  # noqa: BLE001 读不到说明照样选卡
            logger.warning(f'matrix cards: read texts failed: {e}')
        choice = self.buff_choice(job)
        forced = getattr(job, 'card', '')
        if forced:  # 重打比卡 / 打得不差再打: 这次带指定的那张
            choice = forced
            self.log_info(f'这次换「{forced}」打, 和上一次比' if forced != previous else f'这次照样带「{forced}」')
        elif choice is None and self.auto:  # 全自动分析: 按伤害构成挑
            try:
                choice = self.pick_card(job, titles if any(titles) else known)
            except Exception as e:  # noqa: BLE001 算不了用默认第几个
                logger.warning(f'matrix cards: pick failed: {e}')
                self.card_ranking = []
        position, note = resolve(choice, titles, self.buff_position(), known)
        if note:
            self.log_info(note)
        positions = [position] + list(range(position + 1, 5)) + list(range(1, position))
        equipped = self.equipped_buff()
        chosen = None
        for wanted in positions:
            if wanted == equipped:
                chosen = wanted
                break
            if buff_pending(self.next_frame()) != wanted:  # 已经点中的别再点(可能又点掉)
                self.click_relative(BUFF_CARD_XS[wanted - 1], BUFF_CARD_Y, after_sleep=0.8)
            if buff_pending(self.next_frame()) == wanted:
                chosen = wanted
                break
            self.log_info(f'第 {wanted} 个增幅回路点不上, 试下一个')
        if chosen is None:
            self.send_key('esc', after_sleep=1.2)
            return False, '增幅回路一个都选不上'
        if chosen == equipped:
            self.send_key('esc', after_sleep=1.2)  # 这队本来就装着它: 关掉就行
        else:
            self.confirm_buff()
        if self.wait_page(lambda page: page.kind == PAGE_TEAM, time_out=6) is None:
            return False, '选了增幅回路没回到编队页'
        if not buff_slot_filled(self.next_frame()):
            return False, '增幅回路没选上'
        title = titles[chosen - 1] if chosen <= len(titles) and titles[chosen - 1] else ''
        self.buff_title = title or (known[chosen - 1] if chosen <= len(known) else '')
        self.log_info(f'增幅回路选了第 {chosen} 个' + (f'「{title}」' if title else '')
                      + ('(这队本来就装着)' if chosen == equipped else ''))
        return True, ''

    def open_buffs(self):
        """编队页点右边的方块 → 增幅回路页。返回打开了没有。"""
        for tries in range(BUFF_OPEN_TRIES):
            if tries and self.read_page().kind != PAGE_TEAM:
                break  # 不在编队页了: 别再点(方块那个位置在别的页上可能是别的东西)
            self.click_ref((BUFF_SLOT_BOX[0] + BUFF_SLOT_BOX[2]) / 2, (BUFF_SLOT_BOX[1] + BUFF_SLOT_BOX[3]) / 2,
                           after_sleep=1.2)
            if self.wait_page(lambda page: page.kind == PAGE_BUFF, time_out=5) is not None:
                return True
        return False

    def confirm_buff(self):
        """通常回路点中一张卡以后点右下「确认」。"""
        buttons = self.ocr(*BUFF_CONFIRM_BOX, match=CONFIRM_TEXT, name='matrix_buff_confirm')
        if buttons:
            self.click_box(buttons[0], after_sleep=1.2)
        elif self.read_page().kind == PAGE_BUFF:  # 认不出字: 确实还在增幅回路页才点位置(编队页那儿是「前往」)
            tabbed = buff_tab(self.next_frame()) is not None
            self.click_relative(*(BUFF_TABBED_CONFIRM_POINT if tabbed else BUFF_CONFIRM_POINT), after_sleep=1.2)

    def to_normal_buffs(self):
        """增幅回路页停在「特殊回路」(算力支援, 见 use_aid)就切回「通常回路」。"""
        if buff_tab(self.next_frame()) == BUFF_TAB_SPECIAL:
            self.click_relative(*BUFF_NORMAL_TAB_POINT, after_sleep=0.8)

    # ---------------- 算力支援(特殊回路): 献祭三个限定五星 ----------------

    def take_aid_plan(self):
        """这次要献祭谁, 真打奇点扩张才用。全自动分析: 开打前弹窗里定的名单(gui/MatrixAidDialog 放在 aid_plan), 拿一次就
        清掉; 按配队表: 配队表上选了的那几队的(table_aids)。"""
        plan, self.aid_plan = self.aid_plan, ()
        usable = self.sub == MATRIX_SINGULARITY and not self.config.get(self.CONFIG_REHEARSAL)
        if self.auto or not usable:
            self.table_aids = {}
        groups = aid_groups(plan) if self.auto else [self.table_aids[number] for number in sorted(self.table_aids)]
        self.aid_groups = [tuple(group) for group in groups] if usable else []
        if self.aid_groups:
            self.log_info('算力支援: 这几个人留着献祭, 不上场: ' + '; '.join(self.aid_names(group)
                                                                 for group in self.aid_groups))

    @staticmethod
    def aid_names(group):
        return '、'.join(member_zh(name) for name in group)

    def drop_aid(self, reason, groups=None):
        """不献祭了(groups 不给 = 剩下的全部): 留着的人放回去照常上场。"""
        for group in list(self.aid_groups if groups is None else groups):
            self.aid_groups.remove(group)
            self.log_info(f'算力支援不用了({reason}), {self.aid_names(group)} 照常上场')

    def settle_table_aids(self, number, index):
        """按配队表: 打过的、这次打不到的队选的算力支援, 不用再留着人了。number = 现在第几队, index = 这次第几队。"""
        remaining = self.remaining_teams(index)
        for wanted in sorted(self.table_aids):
            passed = wanted < number
            if passed or (remaining is not None and wanted >= number + remaining):
                group = self.table_aids.pop(wanted)
                if group in self.aid_groups:
                    self.drop_aid(f'第 {wanted} 队' + ('已经打过了' if passed else '这次打不到'), [group])

    def with_table_aid(self, job):
        """按配队表: 这队在配队表上选了算力支援就带上献祭的那组人(后面的队提前上了也带着); 这一队选了、可是那队上不了,
        换了别的队就不用了。"""
        own = self.table_aids.get(job.number)
        if own in self.aid_groups and not job.manual:
            self.drop_aid(f'配队表上的第 {job.number} 队上不了', [own])
        for number, group in self.table_aids.items():
            here = job.manual and number == job.number  # 手选的队是 pools 里的那份, 提前上的是 table 里的那份
            if group in self.aid_groups and (here or self.table.get(number) is job.candidate):
                return replace(job, aid=True, aid_group=group)
        return job

    def free_held_aid(self):
        """读角色列表之前: 方块里还装着算力支援(选了没打就停了, 或者玩家自己选的)就先换成一张普通的卡。没开打就没扣次数和疲劳,
        但那三个人在列表里灰着上不了场(12-30 实机), 不放出来会当成疲劳用光。这队带什么后面照常选。"""
        if not aid_in_slot(self.next_frame()) or not self.open_buffs():
            return
        self.to_normal_buffs()
        for position, x in enumerate(BUFF_CARD_XS, start=1):
            self.click_relative(x, BUFF_CARD_Y, after_sleep=0.8)
            if buff_pending(self.next_frame()) == position:
                self.confirm_buff()
                self.log_info('这个位置留着没打的算力支援, 先换成普通的增幅, 把那三个人放出来')
                break
        if self.wait_page(lambda page: page.kind == PAGE_TEAM, time_out=4) is None:
            self.send_key('esc', after_sleep=1.2)

    def check_aid(self):
        """读完角色列表: 疲劳不满的人献祭不了, 有他的那组不用了(不换别人)。没读出来的人点选前再读一次(aid_not_full)。"""
        boosts = self.season.boosts if self.season is not None else None
        for group in list(self.aid_groups):
            spent = [name for name in group if fatigue_spent(name, self.fatigue, boosts)]
            if spent:
                self.drop_aid(f'{self.aid_names(spent)}疲劳不满', [group])

    def aid_not_full(self, name, card, frame):
        """献祭的人疲劳必须是满的(用户 12-30 定的: 两点疲劳的奶位用掉一点也不行), 点选前照列表上他那张卡当场再读一次。
        满的返回 ''; 没满、说不准满没满返回原因。"""
        boosts = (self.season.boosts if self.season is not None else None) or {}
        value = self.read_fatigue(frame, card, self.width / REF_WIDTH)
        if value is None:
            value = self.fatigue.get(name)
        if value is None:
            return f'{member_zh(name)}的疲劳没读出来, 不确定满没满'
        if value < full_fatigue(name, boosts):
            return f'{member_zh(name)}疲劳不满({value}/{full_fatigue(name, boosts)})'
        if name not in boosts and card_boosted(frame, card.card_left, card.card_top):  # 强化可能多给疲劳
            return f'{member_zh(name)}的共鸣者强化没读到, 不确定疲劳满没满'
        return ''

    def use_aid(self, group=()):
        """在增幅回路页: 切到特殊回路, 选留着的那组人(group 没给就是下一组), 核对过再点「确认」。返回 (True, '') 用上了、已经回编队页;
        (False, 原因) 没用成, 还在增幅回路页, 这组人放回去照常上场; (None, 原因) 不知道成没成, 停下让人看。"""
        group = group or self.aid_groups[0]
        self.list_layout, self.list_span = AID_LIST, AID_SCROLLBAR_SPAN
        try:
            reason = self.fill_aid(group)
        finally:
            self.list_layout, self.list_span = TOWER_LIST, SCROLLBAR_SPAN
        if reason:
            self.capture('aid_failed')
            if self.read_page().kind == PAGE_LIST:
                self.close_list(PAGE_BUFF)
            self.drop_aid(reason, [group])
            if self.read_page().kind != PAGE_BUFF:
                return None, f'算力支援没用成({reason}), 退不回增幅回路页'
            return False, reason
        self.capture('aid_ready')
        buttons = self.ocr(*AID_CONFIRM_BOX, match=CONFIRM_TEXT, name='matrix_aid_confirm')
        if buttons:
            self.click_box(buttons[0], after_sleep=1.5)
        else:
            self.click_relative(*AID_CONFIRM_POINT, after_sleep=1.5)
        self.aid_groups.remove(group)  # 点了确认就当献祭了: 他们不再留着, 也不再上场
        for name in group:
            self.fatigue[name] = 0
        page = self.wait_page(lambda page: page.kind in (PAGE_TEAM, PAGE_DIALOG), time_out=6)
        if page is not None and page.kind == PAGE_DIALOG:  # 会不会弹确认框没见过: 弹了就确认(写着重置、清空的取消)
            self.capture('aid_dialog')
            page = self.wait_page(lambda page: page.kind == PAGE_TEAM, time_out=6) if self.handle_dialog(True) else None
        if page is None:
            self.capture('aid_unknown')
            return None, '算力支援点了确认没回到编队页, 不知道成没成'
        if not aid_in_slot(self.next_frame()):
            self.capture('aid_unknown')
            return None, '算力支援点了确认, 编队页上的增幅不是它'
        self.log_info(f'算力支援用上了: 献祭 {self.aid_names(group)}')
        return True, ''

    def fill_aid(self, group):
        """特殊回路页选上 group 这三个人(没点「确认」, 还没献祭)。成了返回 '', 不成返回原因。"""
        if buff_tab(self.next_frame()) is None:
            return '这期没有特殊回路'
        self.click_relative(*BUFF_SPECIAL_TAB_POINT, after_sleep=0.8)
        frame = self.next_frame()
        if buff_tab(frame) != BUFF_TAB_SPECIAL:
            return '切不到特殊回路'
        left = AID_LEFT_TEXT.search(_join(self.ocr(*self.ref_box(AID_LEFT_REF), frame=frame,
                                                   frame_processor=fatigue_ocr_image, name='matrix_aid_left')))
        if left is not None and int(left[1]) <= 0:
            return '次数用完了'
        names = self.heads.all_names()
        filled = sum(1 for member in read_team_circles(frame, names, self.heads, AID_CIRCLES) if member is not None)
        self.click_ref(*AID_CIRCLES[0], after_sleep=1.2)
        if self.wait_page(lambda page: page.kind == PAGE_LIST, time_out=5) is None:
            return '打不开选人的列表'
        if filled and not self.clear_selection(filled):  # 上次选了没确认的
            return '拿不掉原来选的人'
        for name in group:
            hit, frame = self.find_card_scrolling(name, names)
            if hit is None and self.probe_for(name, names):  # 新皮肤: 点出来是他, 卡面也记下了, 再找一次好读疲劳
                hit, frame = self.find_card_scrolling(name, names)
            if hit is None:
                return f'列表里没找到{member_zh(name)}'
            if hit.insufficient:
                return f'{member_zh(name)}疲劳用光了'
            reason = self.aid_not_full(name, hit, frame)
            if reason:
                return reason
            if not hit.selected:
                if not self.put_in(name, hit, names):
                    return f'{member_zh(name)}选不上'
        if not self.confirm_list(PAGE_BUFF):
            return '选完人没回到特殊回路'
        frame = self.next_frame()
        shown = read_team_circles(frame, names, self.heads, AID_CIRCLES)
        known = [name for name in shown if name != UNKNOWN_MEMBER]
        # 献祭了退不回来: 三个圆圈都要有人, 认得出的都得是这组的(列表里已经认过一遍, 认不出的圆圈放过)
        if len(shown) != AID_MEMBERS or None in shown or len(set(known)) != len(known) or not set(known) <= set(group):
            return '圆圈里是 ' + ' / '.join('空' if name is None else '?' if name == UNKNOWN_MEMBER else member_zh(name)
                                         for name in shown)
        if not buff_confirm_enabled(frame, AID_CONFIRM_REF):
            return '「确认」点不了'
        return ''

    def keep_aid(self):
        """重打用了算力支援的那个位置: 方块里还是它才打, 不点开(改带普通的就白献祭了)。"""
        if not aid_in_slot(self.next_frame()):
            return False, '算力支援没留在这个位置上'
        self.buff_title = AID_TITLE
        self.log_info('这个位置带着算力支援, 照用')
        return True, ''

    def equipped_buff(self):
        """增幅回路页哪张卡右上角有「已选择」(这队已经装上的): 1~4; 都没有 None。"""
        for tag in self.ocr(*BUFF_TAG_BOX, match=BUFF_TAG_TEXT, name='matrix_buff_tag') or []:
            x = (tag.x + tag.width / 2) / self.width
            for index, center in enumerate(BUFF_CARD_XS, start=1):
                if abs(x - center) <= BUFF_CARD_HALF:
                    return index
        return None

    # ---------------- 开打 ----------------

    def fight_team(self, job):
        """点前往 → 场内打 → 结算页。返回 MatrixResult; 没打成返回 None(已记, 已尽量退回矩阵页面)。"""
        try:
            local = ensure_local_copy(job.entry)
            overrides = build_overrides([local])
        except Exception as e:  # noqa: BLE001 下载失败就停
            self.record(job, '失败', f'轴下载不下来: {e}')
            return None
        self.fight_code = self.code_of(local)
        self.info_set(self.name, f'{job.label} 开打')
        with use_team_code(self, overrides):
            if not self.click_go():
                self.record(job, '失败', '没点到前往')
                return None
            outcome = self.fight_once(job)
        self.capture(f'{job.number}_result')
        if isinstance(outcome, MatrixResult):
            return outcome
        self.leave_after_failure()
        self.record(job, '失败', str(outcome))
        return None

    def click_go(self):
        """编队页右下「前往」(真开打, 扣疲劳)。每次都先确认还在编队页才点; 点完一直停在编队页就是游戏没收到那一下,
        再点, 一共 GO_TRIES 次(2027-01-01 反馈: 没点动, 干等一分钟进场再停掉)。返回点上没有。"""
        for number in range(1, GO_TRIES + 1):
            if self.read_page().kind != PAGE_TEAM:
                return number > 1  # 点过以后换页了: 点上了
            if number > 1:
                self.log_info(f'「前往」没点上, 再点一次(第 {number} 次)')
            buttons = self.ocr(*GO_BOX, match=GO_TEXT, name='matrix_go')
            if buttons:
                self.click_box(buttons[0], after_sleep=2)
            else:
                self.click_relative(*GO_POINT, after_sleep=2)
            if self.wait_page(lambda page: page.kind != PAGE_TEAM, time_out=GO_WAIT) is not None:
                return True
        self.log_info(f'「前往」点了 {GO_TRIES} 次都还在编队页')
        return False

    def start_dialog(self):
        """点了前往可能弹确认框(没核对过写什么): 不是重置/清空之类就确认。"""
        texts = self.ocr(*DIALOG_BOX, name='matrix_dialog') or []
        if not (any(CANCEL_TEXT.match(item.name) for item in texts)
                and any(CONFIRM_TEXT.match(item.name) for item in texts)):
            return False
        self.capture('start_dialog')
        return self.handle_dialog(confirm=True)

    def fight_once(self, job):
        """从点了前往开始: 等进场 → 走到开战标记, 等 PRE_FIGHT_WAIT 秒再按 F(没有标记、计时已经在走就直接打) → 打 →
        等结算页。打的时候有人倒了(12-15 用户要的): 场内 esc 菜单点「重新挑战」直接重开, 一队最多重开 RESTART_LIMIT 次
        (凑分的队 FILL_RESTART_LIMIT 次), 重开满了再倒人就打完这一局; 菜单里没有「重新挑战」也打完这一局; 发现时已经打完了(出结算)不重开。
        返回 MatrixResult 或没打成的原因。"""
        self.result_skipped = None
        self.restarts = 0
        self.restart_off = False
        self.restart_cap = FILL_RESTART_LIMIT if job.entry.kind in FILL_KINDS else RESTART_LIMIT
        arena = self.wait_arena()
        while True:
            failed = self.start_round(job, arena)
            if failed:
                return failed
            self.combat_loop()
            page = None if self.restart_due() else self.wait_result()
            if not self.restart_due():
                break
            self.restart_off = True  # 下面不管重开成没成, 这一局不再停下来重开
            # 宏是有人倒了被叫停的(check_switches 抛的脱战), 还记着在打: 先记成脱战, 不然下面等结算页、读分时
            # 按键后的等待(sleep_check)看不到队伍 HUD 会当脱战抛出来; 没重开成接着打的那条路会重新开战(force_abyss_combat)
            self.pause_combat_checks(f'matrix {job.label}: {self.died} fell')
            if self.read_page().kind in OVER_PAGES:  # 正好打完了: 不重开(结算页左下的「重新挑战」是重打这一队)
                self.log_info(f'{job.label}: {self.died}倒了, 不过已经打完了, 不重开')
                page = self.wait_result()
                break
            number = self.restarts + 1
            self.log_info(f'{job.label}: {self.died}倒了, 直接重开(第 {number} 次, 最多 {self.restart_limit()} 次)')
            if self.restart_fight(job):
                self.restarts = number
                self.restart_off = False
                arena = self.wait_arena()
                continue
            self.log_info('没重开成, 这一局不重开了, 接着打完')
            if self.in_team()[0]:  # 菜单关掉了, 还在场内
                self.force_abyss_combat()
                self.combat_loop()
            page = self.wait_result()
            break
        if page is None:
            self.capture(f'{job.number}_no_result')
            return '没认出结算页'
        if page.kind == PAGE_OVERWRITE:  # 重打的结算页被按过去了, 覆盖框已经弹出来: 新记录的分就是这一局的
            info = parse_overwrite(self.ocr(*OVERWRITE_BOX, name='matrix_overwrite') or [])
            if info.new is None:
                return '结算页被按过去了, 覆盖框里的分也没读出来'
            self.result_skipped = SKIPPED_POPUP
            self.log_info(f'结算页被按过去了, 已经弹出覆盖框(这一局 {info.new} 分)')
            return MatrixResult(team_score=info.new)
        if page.kind == PAGE_TEAM:
            if self.retrying:  # 重打的编队页总积分算着这个位置原来的记录, 按差算不出这一局
                return '重打的结算页被按过去了, 不知道这一局多少分'
            return self.result_from_team_page(job)
        return self.check_score(self.read_result())

    def start_round(self, job, arena):
        """进场以后开打一局(第一次或重开以后): 走到开战标记, 等 PRE_FIGHT_WAIT 秒按 F。返回 None; 开不了打返回原因。"""
        self.reset_combat_state(f'matrix {job.label}')
        self.fallen = set()
        self.switch_target = (None, 0.0)
        self.switch_tries = {}
        self.died = None
        again = f'(重开第 {self.restarts} 次以后)' if self.restarts else ''
        if arena is None:
            self.capture(f'{job.number}_no_marker')
            return '没进场或没找到开战标记' + again
        if arena == ARENA_MARKER and not self.walk_to_box(self.find_start_marker, end_condition=self.find_f_with_text,
                                                          time_out=30):
            return '走不到开战标记' + again
        if not self.load_chars():
            return '认不出场上的队伍' + again
        loaded = tuple(char.__class__.__name__ for char in self.chars if char is not None)
        self.log_info(f'{job.label} 开打{again}: ' + ', '.join(loaded))
        pressed_at = None
        if arena == ARENA_MARKER:
            put_opener_on_field(self)  # 重开以后站场的是上一把最后在场的人: 先切回 1 号位(轴的起手)再等、再按 F
            self.wait_before_start()
            pressed_at = self.press_start()
            if pressed_at is None:
                self.capture(f'{job.number}_not_started')
                return '按了 F 挑战没开始' + again
        else:
            self.log_info('没看到开战标记, 计时已经在走: 直接开打')
        # 持宏队伍从启动轴第一格开始: 按了 F 就等够「F 之后等待(秒)」再开打(跟手动一样, 从开起来的那一下 F 算), 没按 F 不用等
        note_program_f_press(self, now=pressed_at, pressed=pressed_at is not None)
        self.force_abyss_combat()
        self.lock_first_target()
        return None

    def wait_before_start(self):
        """站在开战标记上先等几秒再按 F: 有的角色进战斗前要等几秒才有 BUFF(12-15 用户要的)。计时还没走, 不亏时间。"""
        self.info_set(self.name, f'等 {PRE_FIGHT_WAIT:.0f} 秒再开打')
        logger.info(f'matrix: wait {PRE_FIGHT_WAIT}s before pressing F')
        self.sleep(PRE_FIGHT_WAIT)

    def read_result(self):
        """结算页左边那块(队伍得分 / 当前总积分 / 挑战进度)。当前总积分出来时有往上滚的动画(12-15 实机读到过滚动中的数):
        每 RESULT_READ_INTERVAL 秒读一次, 连续两次一样才算数(这次没读到的项用上一次的补), 最多等 RESULT_SETTLE_TIME 秒;
        等不到就用最后读到的, 日志记一笔。"""
        deadline = time.time() + RESULT_SETTLE_TIME
        previous, last, totals = None, None, []
        while True:
            self.next_frame()
            current = parse_result(_join(self.ocr(*RESULT_LEFT_BOX, name='matrix_result')))
            totals.append(current.total)
            last = fill_result(current, last)
            if total_settled(previous, current):
                return last
            previous = current
            if time.time() + RESULT_READ_INTERVAL > deadline:
                break
            self.sleep(RESULT_READ_INTERVAL)
        shown = '、'.join('?' if total is None else str(total) for total in totals)
        self.log_info(f'结算页当前总积分 {RESULT_SETTLE_TIME:.0f} 秒没读到两次一样的({shown}), 用最后读到的')
        return last

    def check_score(self, result):
        """用总积分核对结算页的队伍得分(matrix_run.check_team_score): 去掉开头的「1」对上了就用去掉后的,
        别的对不上只记日志、不改分。"""
        checked, note = check_team_score(result, self.total_before, self.slot_record)
        if note:
            self.log_info(note)
        elif result.total is None or self.total_before is None:
            logger.info(f'matrix: team score not checked, total {result.total}, before {self.total_before}')
        return checked

    def result_from_team_page(self, job):
        """打完没见到结算页、已经在编队页了(12-14 实机: 宏在结算页上多按的键把它按到了下一队):
        用编队页左边的总积分减开打前的算这队得分。回到的是刚打完这队的编队页(当前队伍得分不是 0)就记它、停下。"""
        self.capture(f'{job.number}_result_skipped')
        total, current = self.read_left_panel()
        if current is not None and current >= RECORDED_MIN:
            self.result_skipped = SKIPPED_SAME
            self.log_info(f'结算页被按过去了, 回到了这一队的编队页(这队 {current} 分)')
            return MatrixResult(team_score=current, total=total)
        if total is None or self.total_before is None or total < self.total_before:
            return '结算页被按过去了, 总积分也没读出来'
        self.result_skipped = SKIPPED_NEXT
        self.log_info('结算页被按过去了(已经在下一队的编队页), 按总积分算这队得分')
        return MatrixResult(team_score=total - self.total_before, total=total)

    def fight_over(self):
        """宏(MacroKit)在队伍 HUD 不在 2 秒以上时来问: 结算页出来了没有。一秒最多看一次(只读右下那块字)。"""
        now = time.time()
        if now - self._over_checked < 1.0:
            return False
        self._over_checked = now
        return bool(self.ocr(*RESULT_BUTTON_BOX, match=RESULT_BUTTONS_TEXT, name='matrix_over'))

    def wait_arena(self, time_out=60):
        """点了前往以后等进场: 看到开战标记 ARENA_MARKER; 没标记但计时在往下走(进场就开打) ARENA_RUNNING;
        超时 None。等的时候弹确认框照 start_dialog 处理。"""
        deadline = time.time() + time_out
        first = None  # 第一次读到的 (时刻, 剩余秒数)
        while time.time() < deadline:
            self.next_frame()
            if self.find_start_marker():
                return ARENA_MARKER
            if self.in_team()[0]:
                remaining = self.get_abyss_remaining_time(force=True)
                if remaining is not None:
                    if first is None:
                        first = (time.time(), remaining)
                    elif first[1] - remaining >= 1:
                        return ARENA_RUNNING
            else:
                self.start_dialog()
            self.sleep(0.3)
        return None

    def wait_result(self, time_out=60):
        """打完(脱战、计时不走)以后等结算页。等的时候又打起来了(过场动画、下一只怪)就回去接着打, 最多 3 回;
        接着打的时候有人倒了、要重开, 返回 None(fight_once 看 restart_due)。
        等到编队页、覆盖框也返回: 结算页被按过去了(见 fight_once)。"""
        deadline = time.time() + time_out
        resumed = 0
        while time.time() < deadline:
            page = self.read_page()
            if page.kind in OVER_PAGES:  # 编队页、覆盖框 = 结算页被按过去了
                return page
            if page.kind == PAGE_WORLD and resumed < 3:
                remaining = self.get_abyss_remaining_time(force=True)  # 矩阵的计时还没核对位置, 读不到也看在不在打
                if (remaining is None or remaining > 0) and self.in_combat():
                    resumed += 1
                    self.log_info('还没出结算, 又打起来了, 接着打')
                    self.force_abyss_combat()
                    self.combat_loop()
                    if self.restart_due():
                        return None
                    deadline = time.time() + time_out
                    continue
            self.sleep(0.5)
        return None

    def combat_loop(self):
        """打到出结算(队伍 HUD 没了、计时不走了); 有人倒了、还能重开(restart_due)就马上停下, 交给 fight_once 重开。"""
        started = time.time()
        grace = 0
        self.switch_thread = threading.current_thread()
        while time.time() - started < COMBAT_TIME_OUT:
            try:
                self.switch_watch = True
                while self.in_combat():
                    char = self.get_current_char()
                    if char is None:
                        break
                    char.perform()
            except TeamChangedException:
                self.chars = [None, None, None]
            except CharDeadException as e:
                self.log_info('有角色倒下')
                self.note_failed_switch(e, dead=True)
            except NotInCombatException as e:
                logger.info(f'matrix combat out of combat: {e}')
                self.note_failed_switch(e)
            finally:
                self.switch_watch = False
            if self.restart_due():
                break  # 有人倒了: 出去重开
            if not self.in_team()[0]:
                break  # 队伍 HUD 没了: 出结算了
            remaining = self.get_abyss_remaining_time(force=True)
            if remaining is not None and remaining > 0:
                self.force_abyss_combat()  # 计时还在走(换怪、一时没锁到): 接着打
                continue
            if remaining is None and grace < REARM_GRACE and self.wait_until(self.in_combat, time_out=5):
                grace += 1  # 计时没读到: 等一会儿看下一只怪出来没有
                continue
            break
        self.combat_end()

    def send_key(self, key, *args, **kwargs):
        if getattr(self, 'switch_watch', False):
            index = SWITCH_KEYS.get(str(key))
            if index is not None:
                self.note_switch_key(index)
        return super().send_key(key, *args, **kwargs)

    def in_team(self, *args, **kwargs):
        result = super().in_team(*args, **kwargs)
        if getattr(self, 'switch_watch', False) and result[0]:
            self.check_switches(result[1])
        return result

    def note_switch_key(self, index, now=None):
        """打的时候按了 index 号位的号码键(谁按的都算: 框架、持宏队伍、轴自己): 还没切过去就记着。"""
        now = time.time() if now is None else now
        tries = self.switch_tries.get(index)
        if tries is None:
            self.switch_tries[index] = SwitchTries(now, now, now)
            return
        if now - tries.last > SWITCH_BURST_GAP:
            tries.bursts, tries.burst_at = tries.bursts + 1, now
        tries.last = now

    def check_switches(self, current, now=None):
        """队伍 HUD 在, 场上是 current 号位(谁读的都算): 他切过去了; 别人刚按了号码键还停在 current 上, 游戏没让切。
        有人切了两回以上、SWITCH_DEAD_AFTER 秒一直没切过去(这一回也按了 SWITCH_STUCK 秒): 当他倒了, 这一局不再算他;
        还能重开就让队伍代码停下(抛脱战, combat_loop 接住去重开)。只看持宏队伍、轴自己切人的: 框架自己切人一回按到底,
        切不上 10 秒自己会报(note_failed_switch)。"""
        now = time.time() if now is None else now
        self.switch_tries.pop(current, None)
        for index, tries in list(self.switch_tries.items()):
            if now - tries.last <= SWITCH_REFUSED_WITHIN:
                tries.refused = True
            if (index in self.fallen or tries.bursts < 2 or not tries.refused or now - tries.burst_at < SWITCH_STUCK
                    or now - tries.since < SWITCH_DEAD_AFTER):
                continue
            del self.switch_tries[index]
            char = self.chars[index] if index < len(self.chars) else None
            name = member_zh(str(char)) if char is not None else '有人'
            self.fallen.add(index)
            self.log_info(f'切不到{name}(切了 {tries.bursts} 回、{now - tries.since:.0f} 秒没切过去, 多半倒了)')
            self.note_death(name)
        if self.restart_due() and threading.current_thread() is self.switch_thread:
            raise NotInCombatException(f'{self.died}倒了, 停下重开')

    def note_failed_switch(self, error, dead=False):
        """框架切人 10 秒没切上(按了号码键队伍 HUD 一直没换到他): 那个人多半倒了(矩阵里不会复活),
        这一局不再切他, 免得每次都白等 10 秒; 记成有人倒了(还能重开就重开)。
        dead: 框架看到了「使用复苏道具」框(CharDeadException), 一定有人倒了, 刚挑的切人目标就是他。"""
        target, chosen_at = self.switch_target
        recent = target is not None and time.time() - chosen_at <= FAILED_SWITCH_WINDOW
        if dead:
            if recent:
                self.fallen.add(target.index)
            self.note_death(member_zh(str(target)) if recent else None)
            return
        if str(error) != FAILED_SWITCH or not recent:
            return
        if target.index in self.fallen:
            return
        self.fallen.add(target.index)
        self.log_info(f'切不到{member_zh(str(target))}(多半倒了), 这一局不再切他')
        self.note_death(member_zh(str(target)))

    def note_death(self, name=None):
        """这一局有人倒了(name 不知道是谁 None): 记下第一个, fight_once 拿来重开。"""
        if getattr(self, 'died', None) is None:
            self.died = name or '有人'

    def restart_due(self):
        """这一局有人倒了, 这队还能重开: 重开不到 restart_limit 次, 场内菜单没说找不到「重新挑战」。"""
        return bool(self.died) and not self.restart_off and self.restarts < self.restart_limit()

    def restart_limit(self):
        """这一局有人倒了最多重开几次: restart_cap(凑分的队少重开); 椰果轴凹分的那几局按凹的次数还剩几次(局里重开一次也算凹了一次),
        用完了就打完这一局, 接着换轮椅轴保底。"""
        budget = getattr(self, 'coco_restarts', None)
        cap = getattr(self, 'restart_cap', RESTART_LIMIT)
        return cap if budget is None else max(0, min(cap, budget))

    def restart_fight(self, job):
        """场内 esc 出菜单点「重新挑战」, 弹确认框就确认(写着会清掉别的队记录的取消), 回到进场那一步(之后 wait_arena)。
        返回点上了没有; 菜单里没有「重新挑战」就关掉菜单返回 False(还在场内)。
        矩阵场内 esc 出来的是「提示」框(12-20 实机): 「【返回】将清空当前进度并结束挑战, 【重新挑战】将重开当前队伍的挑战」,
        左「返回」右「重新挑战」, 点了再弹「是否以当前队伍配置重新进行挑战」(确认); 第一下 esc 可能先关掉了
        「使用复苏道具」框, 还在场内就再按一次。"""
        self.info_set(self.name, f'{job.label} 有人倒了, 重开')
        self.pause_combat_checks('matrix pause menu: restart')
        button = None
        for _ in range(2):
            self.send_key('esc', after_sleep=1.5)
            button = self.wait_ocr(*PAUSE_MENU_BOX, match=RESTART_TEXT, time_out=4, name='matrix_pause_restart')
            if button:
                break
            if not self.in_team()[0]:  # 菜单开着, 里面没有重新挑战: 关掉
                self.capture('unknown_pause_menu')
                self.send_key('esc', after_sleep=1.0)
                return False
        if not button:
            self.capture('unknown_pause_menu')
            return False
        # 按 esc 时正好打完了: 这是结算页左下的「重新挑战」(重打这一队), 不点。先看按钮在哪: 结算页刚出来时分数还没显示,
        # 光看读不读得出分会漏(12-30 实机点了它, 干等进场、整个任务停了)
        if (button[0].y + button[0].height / 2) / self.height >= RESULT_BUTTON_TOP or self.on_result_page():
            self.log_info('已经出结算页了, 不重开')
            return False
        self.capture(f'{job.number}_pause_menu')
        self.click_box(button[0], after_sleep=1.5)
        return self.confirm_restart()

    def on_result_page(self):
        """结算页: 左边读得出队伍得分和当前总积分(场内 esc 菜单不会有这两个数)。"""
        result = parse_result(_join(self.ocr(*RESULT_LEFT_BOX, name='matrix_result_check')))
        return result.team_score is not None and result.total is not None

    def confirm_restart(self):
        """点了场内的「重新挑战」以后: 弹了确认框就确认(写着会清掉之后队伍记录的点取消、关掉菜单, 返回 False);
        等 RESTART_CONFIRM_TIME 秒没弹框就当点上了(进场交给 wait_arena 等)。"""
        deadline = time.time() + RESTART_CONFIRM_TIME
        while time.time() < deadline:
            self.next_frame()
            texts = self.ocr(*DIALOG_BOX, name='matrix_dialog') or []
            confirm = next((item for item in texts if CONFIRM_TEXT.match(item.name)), None)
            cancel = next((item for item in texts if CANCEL_TEXT.match(item.name)), None)
            if confirm is not None and cancel is not None:
                message = _join(texts)
                self.capture('restart_dialog')
                if RECORDS_RESET_TEXT.search(message):
                    self.log_info(f'重开的确认框: {message} -> 会清掉别的队的记录, 取消, 不重开')
                    self.click_box(cancel, after_sleep=1.2)
                    self.send_key('esc', after_sleep=1.0)
                    return False
                self.log_info(f'重开的确认框: {message} -> 确认')
                self.click_box(confirm, after_sleep=1.5)
                return True
            self.sleep(0.3)
        return True

    def fight_notes(self):
        """结果行后面补的: 这一队有人倒了重开了几次, 最后那局切不上谁。"""
        notes = f' · 有人倒了重开 {self.restarts} 次' if self.restarts else ''
        fallen = self.fallen_names()
        return notes + (' · 切不上: ' + '、'.join(fallen) if fallen else '')

    def fallen_names(self):
        return [member_zh(str(char)) for char in self.chars if char is not None and char.index in self.fallen]

    # ---------------- 结算之后 ----------------

    def click_next_team(self):
        """结算页右下「下一队伍」→ 下一队的编队页。"""
        page = self.press_next_team((PAGE_TEAM, PAGE_DIALOG), after_sleep=2)
        if page is not None and page.kind == PAGE_DIALOG:
            self.handle_dialog(confirm=True)
            page = self.wait_page(lambda item: item.kind == PAGE_TEAM, time_out=8)
        return page is not None and page.kind == PAGE_TEAM

    def press_next_team(self, kinds, after_sleep):
        """点结算页的「下一队伍」, 等换到 kinds 里的一页; 没换页、按钮还在就是游戏没收到那一下, 再点(12-30 实机: 只点一次
        没点上, 当成打满了停掉)。每次都重新认到按钮才点: 编队页同一个位置是「前往」。返回换到的页; 没有按钮、没换成 None。"""
        for number in range(1, NEXT_TRIES + 1):
            buttons = self.wait_ocr(*RESULT_BUTTON_BOX, match=NEXT_TEXT, time_out=5, name='matrix_next')
            if not buttons:  # 第一次就没有: 打满了; 点过以后没有了: 正在换页, 再等等
                return self.wait_page(lambda item: item.kind in kinds, time_out=10) if number > 1 else None
            if number > 1:
                self.log_info(f'「下一队伍」没点上, 再点一次(第 {number} 次)')
            self.click_box(buttons[0], after_sleep=after_sleep)
            page = self.wait_page(lambda item: item.kind in kinds, time_out=5)
            if page is not None:
                return page
        self.log_info(f'「下一队伍」点了 {NEXT_TRIES} 次都没换页')
        return None

    def leave_result(self):
        """停下时离开结算页: 点「下一队伍」停在下一队的编队页, 下次从这接着打; 没有下一队伍才点「返回」。
        (12-14 实机: 「返回」回的是刚打完这队的编队页, 下次开始就成了重打这一队。)"""
        if not self.click_next_team():
            self.click_result_return()

    def click_result_return(self):
        """结算页右下「返回」: 回到刚打完这一队的编队页(左下的「重新挑战」会清记录, 不点)。不在结算页就不点。
        重打过的队点返回会弹「成绩确认 是否覆盖…的记录」(覆盖会重置后面所有队), 一律取消、留原记录。"""
        if self.read_page().kind != PAGE_RESULT:
            return False
        buttons = self.ocr(*RESULT_BUTTON_BOX, match=RESULT_RETURN_TEXT, name='matrix_return')
        if buttons:
            self.click_box(buttons[0], after_sleep=2)
        else:
            self.click_relative(*RESULT_RETURN_POINT, after_sleep=2)
        self.cancel_overwrite()
        return True

    def cancel_overwrite(self):
        """「成绩确认 是否覆盖奇点扩张队伍N的记录」框在就点取消(不知道是哪次重打的时候)。返回有没有这个框。"""
        return self.answer_overwrite(lambda info: False)[0]

    def read_overwrite(self):
        """覆盖框上的字; 没有这个框 None。"""
        texts = self.ocr(*OVERWRITE_BOX, name='matrix_overwrite') or []
        return texts if any(OVERWRITE_RE.search(item.name) for item in texts) else None

    def answer_overwrite(self, decide):
        """覆盖框在就读两边的队伍积分(matrix_run.parse_overwrite), decide(读到的) 为真点确认(留新记录), 不然点取消;
        两样都进下一队的编队页。点完框还在就是游戏没收到, 再点同一个, 一共 BACK_TRIES 次。
        返回 (有没有这个框, 点了确认没有, 读到的 Overwrite); 点了几次框都没关, 第二个是 None(哪边都还没定)。"""
        texts = self.read_overwrite()
        if texts is None:
            return False, False, None
        info = parse_overwrite(texts)
        keep = bool(decide(info))
        shown = '' if info.delta is None else f'({info.delta:+d})'
        self.log_info(f'成绩确认: 原记录 {info.old}, 新记录 {info.new}{shown} → '
                      + ('确认, 留新的' if keep else '取消, 留原来的'))
        name, match, point = (('确认', CONFIRM_TEXT, OVERWRITE_CONFIRM_POINT) if keep
                              else ('取消', CANCEL_TEXT, OVERWRITE_CANCEL_POINT))
        for number in range(1, BACK_TRIES + 1):
            if number > 1:
                self.log_info(f'成绩确认框的「{name}」没点上, 再点一次(第 {number} 次)')
            button = next((item for item in texts if match.match(item.name)), None)
            if button is not None:
                self.click_box(button, after_sleep=2)
            else:
                self.click_relative(*point, after_sleep=2)
            self.wait_page(lambda page: page.kind not in (PAGE_OVERWRITE, PAGE_UNKNOWN), time_out=BACK_WAIT)
            texts = self.read_overwrite()
            if texts is None:
                return True, keep, info
        self.capture('overwrite_failed')
        self.log_info(f'成绩确认框的「{name}」点了 {BACK_TRIES} 次都没反应')
        return True, None, info

    def leave_after_failure(self):
        """没打成: 还在场内就 esc 菜单里退出, 在结算页就点返回, 覆盖框点取消(留原记录)。"""
        page = self.read_page()
        if page.kind == PAGE_WORLD:
            self.leave_arena()
        elif page.kind == PAGE_RESULT:
            self.click_result_return()
        elif page.kind == PAGE_OVERWRITE:
            self.cancel_overwrite()

    def pause_combat_checks(self, reason):
        """场内要按 esc 开菜单了: 先记成脱战。菜单挡住队伍 HUD, 还记着在打的话, 按键后的等待(sleep_check)会当成脱战
        抛出来(12-20 实机: 重开时按了 esc 就报「sleep check not in combat」, 任务直接停了); 框架的
        restart_combat_in_abyss 也是先这么做。重开以后 start_round 照常重新开战。"""
        self.reset_to_false(reason=reason)

    def leave_arena(self):
        """场内 esc 出菜单, 点退出/返回, 有确认框就确认(写着重新挑战/重置的不点)。"""
        self.pause_combat_checks('matrix pause menu: leave')
        self.send_key('esc', after_sleep=1.5)
        button = self.wait_ocr(*PAUSE_MENU_BOX, match=EXIT_TEXT, time_out=4, name='matrix_pause_return')
        if not button:
            self.capture('unknown_pause_menu')
            self.send_key('esc', after_sleep=1.0)
            return False
        self.log_info('离开场内(esc 菜单里点返回)')
        self.click_box(button[0], after_sleep=1.5)
        if self.read_page().kind == PAGE_DIALOG:
            self.handle_dialog(confirm=True)
        return True

    # ---------------- 打差了重打 / 换队 ----------------

    def retry_limit(self):
        """一个位置最多多打几次; 只有全自动分析打奇点扩张才重打。"""
        return SLOT_RETRIES if self.sub == MATRIX_SINGULARITY and self.auto else 0

    def slot_retries(self, slot):
        """这个位置最多多打几次: retry_limit; 椰果、进阶、轮椅三级都有的队, 进阶轴那几次另算, 不然轮椅轴打差了没得补、
        也没得换队。"""
        limit = self.retry_limit()
        if all(job.middle is None for job in slot.jobs):
            return limit
        if slot.middle is not None:  # 进阶轴还没打: 先给它留着
            return limit + MIDDLE_TRIES
        return limit + sum(job.entry.is_middle for job in slot.jobs[slot.coco_from:])

    def luck_threshold(self):
        """打得不差的队再打一局至少要估多拿这么多分才打; 0 = 不这么打。只有全自动分析打奇点扩张才有。"""
        return LUCK_GAIN if self.retry_limit() > 0 else 0

    def coco_limit(self):
        """有椰果轴的队先用它凹几次(算上第一次, 局里倒人重开也算一次); 0 = 不凹(进阶轴也不先打)。要能重打才凹(凹不出来要留一局保底),
        「到多少分停」时不重打, 也不凹。"""
        return 0 if self.retry_limit() <= 0 or self.target_score() else COCO_TRIES

    def hard_tries(self, entry):
        """凹分时这种轴最多打几次。"""
        return MIDDLE_TRIES if entry.is_middle else self.coco_limit()

    def coco_job(self, job, label):
        """挑到的队有椰果轴(matrix_run.coco_of): 先用它凹分, 没到再换进阶轴(job.middle, 有的话), 挑到的轮椅(普通)轴留着
        保底(job.floor)。没有椰果轴、有进阶轴的: 从进阶轴开始。手选的、内置代码的队不换。"""
        limit = self.coco_limit()
        if limit <= 0 or job.manual or job.native or job.floor is not None:
            return job
        coco, middle, word = coco_of(self.pools, job.candidate), middle_of(self.pools, job.candidate), axis_word(job.entry)
        if coco is None and middle is None:
            return job
        if coco is None:
            self.log_info(f'{label}: 有进阶轴, 先用它打(最多 {MIDDLE_TRIES} 次), 没到{word}的估分再用{word}打一次保底')
            return replace(job, candidate=middle, floor=job.candidate)
        then = f'换进阶轴打(最多 {MIDDLE_TRIES} 次), 还没到' if middle is not None else ''
        self.log_info(f'{label}: 有椰果轴, 先用它凹(最多 {limit} 次), 没到{word}的估分{then}再用{word}打一次保底')
        return replace(job, candidate=coco, middle=middle, floor=job.candidate)

    def expected_points(self, job, start, card=None):
        """出分模型估这队从 start 开打能得多少分(带 card 这张增幅回路; 没给按 job.card, 再没有按这队最好的那张);
        没有模型(没读到这期的怪、进度)返回 None。"""
        return self.points_range(job, start, card)[0]

    def points_range(self, job, start, card=None):
        """-> (expected_points 估的分, 这队自己打得最差的两成在这里是多少分 matrix_model.low_points); 不知道的 None。"""
        if self.store is None or self.season is None or start is None:
            return None, None
        entry = job.entry
        members = tuple(job.order)
        try:
            profile = self.store.profile(members, self.roster, entry.rover_form, entry.play_modes, entry.kind,
                                         tuple(self.templates_for(members)), None, self.season.boosts,
                                         self.season.card_list(), card or job.card or None, code=self.code_of(entry),
                                         season=self.season.key)
            resist = self.avoid_resisted()
            low = low_points(profile, start, self.season, resist, self.roster)
            profile = raise_to_floor(profile, start, self.season, resist, self.roster)
            return simulate_fight(profile.strength, profile, start, self.season, resist=resist).points, low
        except Exception as e:  # noqa: BLE001 估不了就当没有估分
            logger.warning(f'matrix model: expect {members} failed: {e}')
            return None, None

    def improve_slot(self, job, result, index=1):
        """刚打完一队、还在结算页: 打差了(比估分少得多, 或有人倒了)就在这个位置重打, 同一队打两次还不行换一队
        (规矩见 matrix_run.next_try); 打得不差的: 最好的两张卡估得差不多先换第二张比一比(card_retry), 再估同一队
        再打一局能多拿多少分, 够设的门槛就再打(luck_retry)。每次打完在覆盖框里留分高的。
        返回 False = 出了岔子要停下; True = 接着打(重打过就已经在下一队的编队页, result_skipped = SKIPPED_NEXT)。"""
        extra = self.retry_limit()
        start = self.start_progress
        if extra <= 0 or self.season is None or start is None or not result.team_score:
            return True
        slot = SlotRun(job, result, start, self.season.full_points(start.round), self.slot_info, self.total_before,
                       len(self.results) - 1, index)
        expected, low = self.points_range(job, start, self.buff_title)
        slot.add(job, Attempt(frozenset(job.order), float(result.team_score), expected, bool(self.fallen), self.restarts,
                              self.buff_title, axis_id(job.entry), low))
        slot.ranking, slot.card = list(self.card_ranking), self.buff_title
        if job.floor is not None:  # 先用椰果轴凹的: 保底的轴从这开打(带同一张卡)估多少分
            slot.start_coco(job, self.floor_points(job, start), self.buff_title)
        moved = False  # 离开了第一次的结算页
        try:
            while True:
                extra = self.slot_retries(slot)
                step, gain = self.coco_retry(slot, extra), None
                if step is not None:
                    target, expected = self.coco_target(step, slot)
                elif (step := next_try(slot.attempts, extra, slot.unit)) is not None:
                    target, expected = self.retry_target(step, slot)
                elif (target := self.card_retry(slot, extra)) is not None:
                    step, expected = RETRY_CARD, self.expected_points(target, slot.start)
                else:
                    target, expected, gain = self.luck_retry(slot, extra)
                    step = RETRY_LUCK
                if target is None:
                    break
                self.log_info(self.retry_reason(slot, step, target, expected, gain))
                swap_coco = False  # 换上来的队也先用椰果轴凹
                if step == RETRY_SWAP:
                    target, expected, swap_coco = self.swap_coco(target, expected, slot, extra)
                if not self.back_to_slot(slot, from_result=not moved):
                    moved = moved or self.read_page().kind != PAGE_RESULT
                    missed = f'{axis_word(target.entry)}保底' if step == RETRY_FLOOR else '重打'
                    self.log_info(f'{slot.label}: 没回到这个位置的编队页(原因见上一条), {missed}没打成, '
                                  f'留 {slot.best_score:.0f} 分')
                    break
                moved = True
                prepared = self.setup_retry(target, slot)
                if prepared is None:
                    break
                self.retrying = True
                low = self.points_range(prepared, slot.start, self.buff_title)[1]  # 开打前估: 打完这局就进记录了
                tries = sum(1 + attempt.restarts for attempt in slot.stage_attempts) if step == RETRY_COCO else 0
                hard = swap_coco or step in (RETRY_COCO, RETRY_MIDDLE)
                self.coco_restarts = self.hard_tries(prepared.entry) - tries - 1 if hard else None
                outcome = self.fight_team(prepared)
                self.retrying = False
                if outcome is None:
                    return False  # 失败已经记了
                self.log_info(f'{slot.label} 第 {len(slot.attempts) + 1} 次 {prepared.team_label}: {outcome.summary()}'
                              + self.fight_notes())
                slot.add(prepared, Attempt(frozenset(prepared.order), float(outcome.team_score or 0), expected,
                                           bool(self.fallen), self.restarts, self.buff_title, axis_id(prepared.entry),
                                           low))
                if swap_coco:
                    slot.start_coco(prepared, self.floor_points(prepared, slot.start), self.buff_title)
                if self.settle_retry(prepared, outcome, slot) is None:
                    self.capture(f'{slot.number}_no_overwrite')
                    self.log_info(f'{slot.label}: 成绩确认框没认出来或者没点上, 不再重打')
                    break
        finally:
            self.retrying = False
        if not moved:
            return True
        self.note_slot(slot)
        if not self.leave_slot(slot):
            self.log_info(f'{slot.label}: 重打完回不到下一队的编队页, 停下')
            return False
        self.result_skipped = SKIPPED_NEXT
        return True

    def floor_points(self, job, start):
        """先用椰果轴凹的队 job: 保底的轴从 start 开打、带刚才那张卡估多少分。"""
        return self.expected_points(replace(job, candidate=job.floor, floor=None, middle=None), start, self.buff_title)

    def swap_coco(self, job, expected, slot, extra):
        """换上来的队有椰果轴也先用它凹(12-30 绯洛穗换上来直接打了轮椅轴, 用户要先凹): 这个位置还留得出一局凹、一局
        保底才凹, 不然照旧直接打轮椅轴。-> (MatrixJob, 估分, 是不是换成椰果轴了)。"""
        if extra - (len(slot.attempts) - 1) < 2:
            return job, expected, False
        coco = self.coco_job(job, slot.label)
        if coco is job:
            return job, expected, False
        return coco, self.expected_points(coco, slot.start), True

    def coco_retry(self, slot, extra):
        """这个位置还在用椰果(进阶)轴凹(slot.floor 是保底的轮椅轴): 再凹 RETRY_COCO / 换进阶轴 RETRY_MIDDLE /
        换轮椅轴保底 RETRY_FLOOR(规矩见 matrix_run.coco_step); 凹出来了、打满了不再凹, 返回 None。"""
        if slot.floor is None:
            return None
        step = coco_step(slot.coco_attempts, slot.floor_expected, self.hard_tries(slot.jobs[-1].entry),
                         extra - slot.coco_from, slot.middle is not None, slot.stage_attempts)
        if step is None:
            slot.floor = slot.middle = None
            index = max(range(slot.coco_from, len(slot.attempts)), key=lambda i: slot.attempts[i].score)
            best, word = slot.attempts[index].score, axis_word(slot.jobs[index].entry)
            if slot.floor_expected is not None and best >= slot.floor_expected:
                self.log_info(f'{slot.label}: {word}打出 {best:.0f}, 到了{slot.floor_word}估的 {slot.floor_expected:.0f}, '
                              '凹出来了, 不用保底')
        return step

    def coco_target(self, step, slot):
        """RETRY_COCO: 还是上一次的椰果(进阶)轴; RETRY_MIDDLE / RETRY_FLOOR: 同一队换进阶轴 / 换回轮椅(普通)轴, 带凹的时候那张卡
        (分才比得上)。
        -> (MatrixJob, 估分)。"""
        job = slot.jobs[-1]
        if step == RETRY_COCO:
            return job, slot.attempts[-1].expected
        card = slot.card or job.card
        if step == RETRY_MIDDLE:
            middle = replace(job, candidate=slot.middle, floor=None, middle=None, card=card)
            slot.middle = None
            return middle, self.expected_points(middle, slot.start)
        floor = replace(job, candidate=slot.floor, floor=None, middle=None, card=card)
        slot.floor = slot.middle = None
        return floor, slot.floor_expected

    def retry_reason(self, slot, step, target, expected, gain=None):
        if step in (RETRY_MIDDLE, RETRY_FLOOR):
            return (f'{slot.label}: {slot.tried_scores()}, 没到{slot.floor_word}估的 '
                    f'{_points(slot.floor_expected)} → 换{axis_word(target.entry)}打'
                    + ('一次保底' if step == RETRY_FLOOR else ''))
        if step == RETRY_LUCK:
            return (f'{slot.label}: {target.team_label} 打得不差(记录 {slot.best_score:.0f}), '
                    f'估同一队再打一局能多拿 {gain or 0:.0f} 分 → 再打')
        last, job = slot.attempts[-1], slot.jobs[-1]
        said = f'{slot.label}: {job.team_label} 得分 {last.score:.0f}'
        if last.expected:
            said += f', 估 {last.expected:.0f}'
        if last.fallen:
            said += ', 有人倒了'
        elif last.low is not None and step in (RETRY_SAME, RETRY_SWAP):
            said += f', 平时最差两成也有 {last.low:.0f}'
        if step == RETRY_SAME:
            return said + ' → 打差了, 同一队重打'
        if step == RETRY_COCO:
            verb = '打' if job.entry.is_middle else '凹'
            return said + f', 没到{slot.floor_word}估的 {_points(slot.floor_expected)} → {axis_word(job.entry)}再{verb}一次'
        if step == RETRY_CARD:
            return said + f' → 增幅回路「{target.card}」估得不比「{slot.card}」差多少, 同一队换它再打一次比比'
        return said + f' → 换 {target.team_label} 在这个位置打' + (f'(估 {expected:.0f})' if expected else '')

    def card_retry(self, slot, extra):
        """这个位置打得还行、还能再打: 挑卡时最好的两张估得差不多(matrix_cards.close_second), 这队这期还没带第二张
        打过(记录里), 就同一队换第二张再打一次(不多扣疲劳), 覆盖框留分高的。只比按伤害构成自己挑的卡; 每个位置只比一次,
        只在第一次打完比(已经指定卡再打过的不比)。-> 要打的 MatrixJob(card = 第二张), 不比 None。"""
        if not slot.ranking or not slot.card or len(slot.attempts) - 1 >= extra or slot.attempts[-1].fallen:
            return None
        if any(job.card for job in slot.jobs) or slot.coco:  # 椰果轴一局的分浮动大, 比不出卡
            return None
        if slot.ranking[0][0] != slot.card:  # 实际带的不是排第一的(点不上顺延了)
            return None
        job = slot.jobs[-1]
        key = profile_key(job.order, job.entry.rover_form, tuple(sorted(self.templates_for(job.order))))
        tried = {record.buff for record in self.store.records
                 if record.season == self.season.key and record.key == key and record.buff} if self.store else set()
        second = close_second(slot.ranking, tried | {slot.card})
        if second is None:
            return None
        return replace(job, card=second)

    def luck_retry(self, slot, extra):
        """这个位置打得不差、还能再打: 分最高的那次的队带同一张卡再打一局, 估比现在的记录多拿多少分(matrix_run.retry_gain:
        按这队同一张卡在同一个位置重打的浮动、模型估的分和这个位置打出来的几次; 打崩的那几次不算), 够 luck_threshold 才打。
        -> (要打的 MatrixJob, 估分, 估多拿的分); 不打 (None, None, 估多拿的分)。"""
        threshold = self.luck_threshold()
        if threshold <= 0 or len(slot.attempts) - 1 >= extra or self.store is None:
            return None, None, None
        index = max(range(len(slot.attempts)), key=lambda i: slot.attempts[i].score)
        best, job = slot.attempts[index], slot.jobs[index]
        same = [attempt for attempt in slot.attempts
                if attempt.members == best.members and attempt.card == best.card and attempt.axis == best.axis]
        expected = next((attempt.expected for attempt in same if attempt.expected), None)  # 第一次的: 那时还没记这个位置的
        # 打崩的(有人倒着、比最好那次少一成五以上)不算一局正常的浮动: 12-18 心锁莉 47587 那几局里夹着一局 34523
        scores = [attempt.score for attempt in same
                  if attempt is best or not broken(attempt.score, best.score, attempt.fallen)]
        templates = tuple(sorted(self.templates_for(job.order)))
        spread = self.store.replay_spread(profile_key(job.order, job.entry.rover_form, templates))
        gain = retry_gain(expected, scores, slot.best_score, spread)
        if gain < threshold:
            if gain >= threshold / 2:  # 差得不多的才说一声(弱队每队都说太吵)
                self.log_info(f'{slot.label}: {job.team_label} 记录 {slot.best_score:.0f}, 估再打一局多拿 {gain:.0f} 分'
                              f'(不到 {threshold}), 不再打')
            return None, None, gain
        return (replace(job, card=best.card) if best.card else job), expected, gain

    def retry_target(self, step, slot):
        """下一次在这个位置上谁: RETRY_SAME 上一次的队; 换队照挑队的规矩另挑(这个位置试过的队的主C不选,
        这个位置现在记录那队的疲劳先退回来算)。-> (MatrixJob, 估分); 挑不出、估的分比已有的高不了多少 (None, None)。"""
        if step == RETRY_SAME:
            job, expected = slot.jobs[-1], slot.attempts[-1].expected
        elif slot.attempts[-1].card == AID_TITLE:
            self.log_info(f'{slot.label}: 这个位置用了算力支援, 不换队, 不再打')
            return None, None
        else:
            view = dict(self.fatigue)
            refund(view, slot.best_job.order)
            banned = set(self.excluded())
            for tried in slot.jobs:
                lead = lead_of(tried.order, self.roster, tried.entry.rover_form)
                banned.update([lead] if lead else tried.order)
            state = MatrixState(self.season, slot.start, self.store,
                                resist=self.avoid_resisted(), templates=self.templates_for,
                                fixed=list(self.fixed_lineups), code_of=self.code_of)
            resisted = slot.info.resisted if slot.info is not None else ()
            try:
                job, _notes = choose_team(self.sub, slot.number, self.pools, view, resisted, banned, self.rover_form,
                                          (), avoid_resist=self.avoid_resisted(),
                                          remaining=self.remaining_teams(slot.index), state=state)
            except Exception as e:  # noqa: BLE001 挑不出就不换
                logger.warning(f'matrix retry: choose failed: {e}')
                job = None
            if job is None:
                self.log_info(f'{slot.label}: 没有别的队能换, 不再打')
                return None, None
            expected = self.expected_points(job, slot.start)
        if not worth_trying(expected, slot.best_score, slot.unit):
            self.log_info(f'{slot.label}: {job.team_label} 估 {expected:.0f} 分, 比这个位置已有的 {slot.best_score:.0f} '
                          f'高不了多少, 不再打')
            return None, None
        return job, expected

    def back_to_slot(self, slot, from_result):
        """回这个位置(最后打的那队)的编队页: 第一次打完还在结算页就点「返回」; 不然从下一队的编队页回主页点
        「重新挑战」。核对队号和「当前队伍得分」(打过的位置不是 0)。回不去返回 False, 卡在哪一步写进日志。"""
        if from_result:
            def result_return():
                if self.read_page().kind != PAGE_RESULT:
                    return None
                buttons = self.ocr(*RESULT_BUTTON_BOX, match=RESULT_RETURN_TEXT, name='matrix_return')
                if buttons:
                    return lambda: self.click_box(buttons[0], after_sleep=2)
                return lambda: self.click_relative(*RESULT_RETURN_POINT, after_sleep=2)

            if self.press_until(slot, '结算页的「返回」', result_return, lambda: self.came_to(PAGE_TEAM)) is None:
                return False
        elif not self.rechallenge(slot):
            return False
        info = self.read_team_info()
        _total, current = self.read_left_panel()
        same_score = current is not None and abs(current - slot.best_score) <= 1
        # 队号读出来要对上; 读不出来就要「当前队伍得分」正好是这个位置的记录(点错行进了别的队, 打了再存会清掉后面的)
        right = current is not None and current >= RECORDED_MIN and (
            info.number == slot.number or (info.number is None and same_score))
        if not right:
            self.capture(f'{slot.number}_retry_page')
            self.log_info(f'{slot.label}: 编队页上是第 {info.number} 队、当前队伍得分 {current}, 对不上要重打的位置')
            return False
        if not same_score:
            logger.warning(f'matrix retry: record shows {current}, tracked {slot.best_score:.0f}')
        return True

    def came_to(self, kind):
        """等换到 kind 这一页; 没换过去 None。"""
        return self.wait_page(lambda page: page.kind == kind, time_out=BACK_WAIT)

    def press_until(self, slot, name, find, done, missing=''):
        """回打过的位置路上的一步。find() 看要点的 name 还在不在: 在就返回点它的函数, 不在(正在换页)返回 None, 这回只等;
        done() 等点出来的结果。没等到、要点的还在, 就是游戏没收到那一下, 再点, 一共 BACK_TRIES 回(12-30 实机: 点叉那一刻
        别的窗口闪到最前面, 只点一次就放弃, 绯洛穗的轮椅轴保底没打, 日志也没写)。
        missing: 给了就是非点到不可, 没点过不看 done; 一直没认出要点的, 日志里照它写。
        返回 done() 等到的; 一直没等到 None, 卡在哪一步写进日志。"""
        clicks = 0
        for _ in range(BACK_TRIES):
            click = find()
            if click is not None:
                clicks += 1
                if clicks > 1:
                    self.log_info(f'{slot.label}: {name}没点上, 再点一次(第 {clicks} 次)')
                click()
            elif missing:
                self.sleep(1)
                continue
            got = done()
            if got:
                return got
        self.capture(f'{slot.number}_back_failed')
        why = f'{name}点了 {clicks} 次都没反应' if clicks else missing or f'没找到{name}'
        self.log_info(f'{slot.label}: 回不到这个位置, {why}')
        return None

    def rechallenge(self, slot):
        """从下一队的编队页回主页, 选中最后打的那队(第 slot.number 队, 它下面没有打过的队), 点「重新挑战」,
        提示框写着「重新挑战并保存…」(保存 = 覆盖框点确认才清记录)就确认, 进这个位置的编队页。每一步都看着页面点, 没点上再点。"""
        def close():
            if self.read_page().kind != PAGE_TEAM:
                return None
            return lambda: self.click_ref(*CLOSE_REF, after_sleep=2)

        def pick_row():
            row = find_team_row(self.ocr(*MAIN_LIST_BOX, name='matrix_main_list') or [], slot.number,
                                getattr(slot, 'best_score', None))
            if row is None:
                return None
            return lambda: self.click_relative(MAIN_ROW_CLICK_X, (row.y + row.height / 2) / self.height, after_sleep=1.2)

        def rechallenge_button():
            if self.read_page().kind == PAGE_DIALOG:  # 弹的不是「重新挑战并保存…」: 取消(框里写的什么 handle_dialog 会记)
                self.handle_dialog(confirm=False)
                return None
            buttons = self.ocr(*MAIN_BUTTON_BOX, match=RECHALLENGE_TEXT, name='matrix_rechallenge')
            return (lambda: self.click_box(buttons[0], after_sleep=1.5)) if buttons else None

        def confirm():
            texts = self.ocr(*DIALOG_BOX, name='matrix_dialog') or []
            if not any(RECHALLENGE_RE.search(item.name) for item in texts):
                return None
            button = next((item for item in texts if CONFIRM_TEXT.match(item.name)), None)
            if button is not None:
                return lambda: self.click_box(button, after_sleep=2)
            return lambda: self.click_relative(*RECHALLENGE_CONFIRM_POINT, after_sleep=2)

        if self.press_until(slot, '编队页右上角的叉', close, lambda: self.came_to(PAGE_MAIN)) is None:
            return False
        # 没点到这一行就不往下走: 主页右下就算有「重新挑战」, 也是选着的别的队的
        if self.press_until(slot, '主页列表里这一行', pick_row, lambda: self.wait_ocr(
                *MAIN_BUTTON_BOX, match=RECHALLENGE_TEXT, time_out=4, name='matrix_rechallenge'),
                missing='主页列表里没认出这一行(或者它下面还有打过的队)') is None:
            return False
        if self.press_until(slot, '主页的「重新挑战」', rechallenge_button, lambda: self.wait_ocr(
                *DIALOG_BOX, match=RECHALLENGE_RE, time_out=4, name='matrix_rechallenge_prompt')) is None:
            return False
        self.log_info(f'{slot.label}: 主页点「重新挑战」(要在覆盖框点确认才换记录, 它后面没有记录)')
        return self.press_until(slot, '重新挑战提示框的「确认」', confirm, lambda: self.came_to(PAGE_TEAM)) is not None

    def setup_retry(self, job, slot):
        """在这个位置的编队页上编 job 这队(圆圈已经是这队就不动)、切模态、选增幅。返回 job; 编不上 None(已记日志)。"""
        self.info_set(self.name, f'{slot.label} 重打')
        self.start_progress = slot.start
        self.total_before, current = self.read_left_panel()
        # 结算页总积分 = 开打前总积分 − 这个位置原来的记录 + 这一局(核对得分用); 当前队伍得分读不出用记着的
        self.slot_record = current if current is not None and current >= RECORDED_MIN else round(slot.best_score)
        ok, reason = self.check_circles(job)
        for last in (False, True):  # 没点上、圆圈对不上: 重新编一次
            if ok:
                break
            filled = sum(1 for member in self.read_circles() if member is not None)
            if self.open_list():
                ok, reason, again = self.change_members(job, filled)
            else:
                ok, reason, again = False, '打不开角色编队页', SAME_TEAM
            if ok or last or again != SAME_TEAM or self.read_page().kind != PAGE_TEAM:
                break
            self.log_info(f'{slot.label}: {reason}, 这一队重新编一次')
        if ok:
            ok, reason = self.set_modes(job)
        if ok:
            ok, reason = self.set_buff(job, retry=True)
        if not ok:
            self.capture(f'{slot.number}_retry_team_failed')
            self.log_info(f'{slot.label}: {job.team_label} 没编上({reason}), 不再打')
            return None
        return job

    def settle_retry(self, job, result, slot):
        """重打完: 点「下一队伍」弹覆盖框, 留分高的(settle_overwrite)。
        返回 True(留了新的) / False(留原来的); 没认出覆盖框、点了没反应 None(离开这个位置时再定, 见 leave_slot)。"""
        slot.unsettled = job, result
        if self.result_skipped != SKIPPED_POPUP:
            if self.press_next_team((PAGE_OVERWRITE,), after_sleep=1.5) is None:
                return None
        return self.settle_overwrite(slot)

    def settle_overwrite(self, slot):
        """覆盖框: 刚重打完的那次(slot.unsettled)分高点确认(留新的)、不然取消, 都进下一队的编队页; 框关了才记学习、改疲劳。
        没有等着定的那次就取消。返回同 settle_retry。"""
        if slot.unsettled is None:
            self.cancel_overwrite()
            return None
        job, result = slot.unsettled
        best, new = slot.best_score, result.team_score

        def decide(info):
            if info.team is not None and info.team != slot.number:  # 问的不是这个位置: 不覆盖
                self.log_info(f'{slot.label}: 覆盖框问的是第 {info.team} 队, 不覆盖')
                return False
            if info.old is not None and abs(info.old - best) > 1:
                logger.warning(f'matrix retry: overwrite shows old {info.old}, tracked {best:.0f}')
            better = info.better()
            if better is None and new is not None:
                better = new > best
            return better

        shown, keep, info = self.answer_overwrite(decide)
        if not shown or keep is None:
            return None
        slot.unsettled = None
        if result.team_score is None and info.new is not None:  # 结算页没读到这局的分: 用覆盖框里新记录的
            result = replace(result, team_score=info.new)
            slot.attempts[-1] = replace(slot.attempts[-1], score=float(info.new))
        self.wait_page(lambda page: page.kind == PAGE_TEAM, time_out=10)
        record = self.fight_record(job, result, slot.start)
        if keep:
            self.store_record(self.pending)  # 被换下来的原记录: 没有结束进度
            self.pending = record
            self.next_index = result.current - 1 if result.current else None
            refund(self.fatigue, slot.best_job.order)
            spend(self.fatigue, job.order)
            slot.best_job, slot.best_result = job, result
        else:
            self.store_record(record)
        return keep

    def note_slot(self, slot):
        """这个位置打了几次: 结果表里这一队那行换成留下的那次。"""
        count = len(slot.attempts)
        if count <= 1:
            return
        scores = '、'.join(f'{attempt.score:.0f}' for attempt in slot.attempts)
        kept = slot.best_job.team_label + (f'({axis_word(slot.best_job.entry)})' if slot.coco else '')
        reason = f'{slot.best_result.summary()} · 这个位置打了 {count} 次({scores}), 留 {kept}'
        if 0 <= slot.row < len(self.results):
            label, _team, status, _reason = self.results[slot.row]
            self.results[slot.row] = (label, slot.best_job.team_label, status, reason)
        self.log_info(f'{slot.label}: {reason}')
        self.info_set(slot.label, f'打完 {reason}')

    def leave_slot(self, slot):
        """重打完(或半路不打了): 走到下一队(没打过的)的编队页。走不到返回 False。"""
        for _ in range(5):
            page = self.read_page()
            if page.kind == PAGE_RESULT and self.click_next_team():
                continue
            if page.kind in (PAGE_RESULT, PAGE_OVERWRITE):
                if self.settle_overwrite(slot):  # 前面没点上的那次分高: 留它, 结果表那行跟着换
                    self.note_slot(slot)
                continue
            if page.kind == PAGE_TEAM:
                info = self.read_team_info()
                _total, current = self.read_left_panel()
                fresh = current < RECORDED_MIN if current is not None else info.number == slot.number + 1
                if fresh:
                    return True
                self.click_ref(*CLOSE_REF, after_sleep=2)  # 还在打过的位置: 回主页
                continue
            if page.kind == PAGE_MAIN:
                start = self.ocr(*MAIN_BUTTON_BOX, match=MAIN_START_TEXT, name='matrix_main_start')
                if start:
                    self.click_box(start[0], after_sleep=2)
                else:  # 选着打过的那行(按钮是重新挑战): 退到险境强袭页再进来, 主页会选回下一个空队
                    self.click_ref(*CLOSE_REF, after_sleep=2.5)
                continue
            try:
                self.go_to_team_page()
            except RuntimeError as e:
                logger.warning(f'matrix retry: leave failed: {e}')
                return False
        return False

    # ---------------- 记录 ----------------

    def record(self, job, status, reason=''):
        self.record_label(job.label, status, reason, job.team_label)

    def record_label(self, label, status, reason='', team=''):
        self.results.append((label, team, status, reason))
        line = f'{label} {team} {status}'.replace('  ', ' ') + (f': {reason}' if reason else '')
        self.log_info(line)
        self.info_set(label, f'{status} {reason}'.strip())

    def report(self):
        if not self.results:
            return
        done = sum(1 for _label, _team, status, _reason in self.results if status in ('打完', '编好了'))
        summary = f'自动矩阵结束: 打了 {done} 队'
        self.info_set(self.name, summary)
        save_last_run(MODE_MATRIX, self.results, rehearsal=bool(self.config.get(self.CONFIG_REHEARSAL)))
        self.log_info(summary + '\n' + '\n'.join(
            f'  {label} {team} {status} {reason}'.rstrip() for label, team, status, reason in self.results),
            notify=True)

    def capture(self, tag):
        """存一张当前画面(打开「存过程截图」才存; 认不出的画面总是存)。"""
        always = tag.startswith(('unknown', 'book_', 'zone_', 'start_', 'cards_')) or tag.endswith(
            ('_failed', '_no_marker', '_no_result'))
        if not (self.config.get(self.CONFIG_SHOTS) or always):
            return None
        frame = self.frame
        if frame is None:
            return None
        try:
            os.makedirs(CAPTURE_FOLDER, exist_ok=True)
            path = os.path.join(CAPTURE_FOLDER, f'{time.strftime("%Y%m%d_%H%M%S")}_{tag}.png')
            ok, data = cv2.imencode('.png', frame)
            if ok:
                data.tofile(path)
                logger.info(f'matrix capture {path}')
                return path
        except Exception as e:  # noqa: BLE001 截图失败不影响打本
            logger.warning(f'matrix capture failed: {e}')
        return None
