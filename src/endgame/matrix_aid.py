"""奇点扩张的「特殊回路 · 算力支援」(12-30 起, S3): 献祭三个没消耗过疲劳的限定五星(他们的疲劳全扣掉), 这队打的敌人
受到伤害最终提升 45%, 顶掉这队的普通增幅; 每期能用两次。

只有全自动分析用, 开打前弹窗问用户用几次、献祭谁(用户 12-30 定的, gui/MatrixAidDialog); 这里算建议:
- 要不要用: 角色少的人献祭了反而可能更低, 弹窗里写估的总分差多少, 由玩家定; 估着不划算就默认不用(AidEstimate.worthwhile)。
- 献祭谁(用户 12-30 说的): 大家一般献祭洛可可、相里要、丽贝卡; 越老的越先献祭, 然后是没练的、没有队伍的; 命座高的
  (今汐、长离很多人是满命)往后排, 不是一定不选, 看这个人有多少角色。所以拿这三个、排不上队的、最弱几队里的(强队的人不拿)三个三个试: 留出他们、照平常的
  办法把剩下的人重新排队, 估整轮总分, 再减去每个人有多舍不得(reluctance)。估的总分差一两千说明不了什么, 所以照这个顺序排最前的
  三个就是建议, 别的组合高出 SUGGEST_SLACK 才换。没读过这期的怪、估不了时只看这个顺序。
  献祭了要少上一支现成的队(有轴的标准队, 用户 12-30 要先保住的)的, 每少一支按少整轮的 BREAK_GAIN 算, 也不默认勾上。
- 给哪队: 估多拿最多的那队(matrix_model.aid_targets)。打的时候每队开打前按当时的进度重算(matrix_run.aid_note),
  弹窗里写的是开打前估的。
"""
from dataclasses import dataclass, replace
from itertools import combinations

from src.endgame.axis_catalog import MODE_MATRIX, build_catalog
from src.endgame.characters import CHEAP_CHAINS, all_characters, matrix_stamina
from src.endgame.matrix_cards import AID_GAIN
from src.endgame.matrix_model import (
    MatrixState, MatrixStore, Progress, aid_targets, candidate_profiles, forecast, plan_order,
)
from src.endgame.matrix_run import BREAK_GAIN, FULL_LEVEL, compare_lineups, planned_now
from src.endgame.planner import MATRIX_SINGULARITY, candidate_pools, matrix_team_counts, release_rank
from src.endgame.roster import load_roster
from src.endgame.settings import load_settings, plan_options
from src.endgame.workshop_sync import sync_workshop

AID_MEMBERS = 3  # 一次献祭几个人
AID_USES = 2  # 每期最多用几次
USUAL_OFFER = ('Roccia', 'Xiangliyao', 'Rebecca')  # 大家一般献祭的三个
OFTEN_BUILT = ('Jinhsi', 'Changli')  # 老角色里很多人练到满命的: 没填命座时当满命
# 有多舍不得, 合成分(整轮总分十几万时一次支援多拿五六千; 重新排一遍队估的总分本来就有几百分的出入)
NEW_COST = 2000.0  # 最新的角色; 最老的 0
CHAIN_COST = 1000.0  # 每一链
UNTRAINED_BONUS = 1000.0  # 没练到 FULL_LEVEL 的
WORTH_SHARE = 0.01  # 估的整轮总分多出这么多成才算划算(模型不准, 小差别不折腾)
SUGGEST_POOL = 7  # 从最不亏的这么多个人里三个三个试
SUGGEST_FINAL = 3  # 粗估最高的这么多组再细估
SUGGEST_SLACK = 2000.0  # 别的组合比最先献祭的三个高出这么多才换


def aid_groups(names):
    """按顺序三个一组(凑不满三个的不要)。"""
    names = tuple(names)
    whole = len(names) // AID_MEMBERS * AID_MEMBERS
    return [names[index:index + AID_MEMBERS] for index in range(0, whole, AID_MEMBERS)]


def full_fatigue(name, boosts=None):
    """这人没上过场时有几点疲劳(这期的共鸣者强化会多给, 丽贝卡 12-30 实机 2 点)。"""
    boost = (boosts or {}).get(name)
    return matrix_stamina(name) + (boost.fatigue if boost is not None else 0)


def fatigue_spent(name, fatigue, boosts=None):
    """读到的疲劳比没上过场时少: 消耗过了, 不能献祭。没读到的当没消耗过。"""
    value = fatigue.get(name)
    return value is not None and value < full_fatigue(name, boosts)


def can_offer(name):
    """限定五星才能献祭(四星、常驻五星、漂泊者不行)。"""
    return name not in CHEAP_CHAINS


def offer_chain(name, roster):
    """看舍不舍得献祭用的命座: 没填的当 0 链, OFTEN_BUILT 的没填当满命。"""
    chain = roster.chain(name)
    if chain is None:
        return 6 if name in OFTEN_BUILT else 0
    return chain


def reluctance(name, roster, levels=None):
    """献祭这人有多舍不得(合成分, 越小越先献祭): 越新、命座越高越舍不得, 没练的反过来; 大家一般献祭的那三个不看新旧。"""
    cost = CHAIN_COST * offer_chain(name, roster)
    if name not in USUAL_OFFER:
        cost += NEW_COST * release_rank().get(name, 0.5)
    level = (levels or {}).get(name)
    return cost - (UNTRAINED_BONUS if level is not None and level < FULL_LEVEL else 0.0)


@dataclass(frozen=True)
class AidEstimate:
    """献祭 members 用几次: 给哪几队 ((队名, 估多拿的分), …)、留出他们重新排队再用上以后, 整轮总分比不用多多少
    (估不了 None)。"""
    members: tuple = ()
    targets: tuple = ()
    net: float | None = 0.0
    base: float = 0.0  # 不用时的整轮总分
    broken: int = 0  # 献祭了要少上几支现成的队

    @property
    def even(self):
        """用不用总分差不多(差不到 WORTH_SHARE)。"""
        return self.net is not None and abs(self.net) <= self.base * WORTH_SHARE

    @property
    def worthwhile(self):
        """估着划算、不用拆现成的队: 弹窗默认勾上; 不划算、估不了就默认不用。"""
        return self.net is not None and self.net > self.base * WORTH_SHARE and not self.broken


class AidAdvisor:
    """按现在的角色库、疲劳、这期的怪和学到的实力, 估献祭谁、给哪队。state 是 None(还没读过怪)时只有名单, 估不了总分。
    listed: 上次在游戏的角色列表里看到的人(用人里没勾的限定五星只要有, 也能献祭); levels: 那时读到的等级。"""

    def __init__(self, pools, roster, state=None, fatigue=None, remaining=None, boosts=None, rover_form=None,
                 listed=(), levels=None):
        self.pools, self.roster, self.state = pools, roster, state
        self.boosts = boosts if boosts is not None else getattr(getattr(state, 'season', None), 'boosts', None)
        self.known = dict(fatigue or {})
        self.fatigue = {name: full_fatigue(name, self.boosts) for name in roster.owned_classes()} | self.known
        self.remaining, self.rover_form = remaining, rover_form
        self.listed, self.levels = set(listed or ()), dict(levels or {})
        self.profiles = {}
        self.base = None  # 不用算力支援的整轮总分
        self.base_ready = 0  # 那时排上几支现成的队
        self.suggested = {}  # 用几次 -> suggest 的结果

    @property
    def candidates(self):
        """能献祭的人: 用人里勾了的、上次在游戏列表里看到的限定五星; 最先献祭的在前。"""
        names = self.roster.owned_classes() | (self.listed & set(all_characters()))
        return tuple(sorted((name for name in names if can_offer(name)), key=lambda name: (self.cost(name), name)))

    @property
    def spent(self):
        """上次读到疲劳消耗过的人。"""
        return {name for name in self.candidates if fatigue_spent(name, self.known, self.boosts)}

    def cost(self, *names):
        return sum(reluctance(name, self.roster, self.levels) for name in names)

    def _plan(self, held=(), compare=False):
        """留出 held 以后排的队 -> [TeamProfile](从弱到强); compare: 同一个主C的几支标准队也比一遍(和打的时候一样;
        要半秒多, 只在最后报数时比)。"""
        planned, _rest = planned_now(self.pools, self.fatigue, set(held), self.rover_form, self.remaining)
        state = replace(self.state, fixed=[])
        if compare and planned:
            planned = compare_lineups(planned, self.pools, self.fatigue, set(held), self.rover_form, self.remaining,
                                      state).after
        return sorted(candidate_profiles(planned, state, self.roster, self.profiles), key=lambda item: item.strength)

    @staticmethod
    def _ready(profiles):
        return sum(profile.candidate.ready for profile in profiles)

    def _measure_base(self):
        if self.base is None:
            plan = self._plan((), True)
            self.base, self.base_ready = self._total(plan, True)[1], self._ready(plan)

    def _forecast(self, order):
        return forecast(order, self.state.progress, self.state.season, self.state.resist)

    def _total(self, profiles, careful):
        """-> (出场顺序, 总分)。不细算时就按从弱到强。"""
        if careful:
            order, total, _rule = plan_order(profiles, self.state.progress, self.state.season, self.state.resist)
            return order, total
        return profiles, sum(result.points for _profile, result in self._forecast(profiles))

    def _with_aid(self, held, uses, careful, compare=False):
        """-> (整轮总分, 给哪几队, 比不献祭少上几支现成的队)。"""
        order, _total = self._total(self._plan(held, compare), careful)
        targets = aid_targets(self._forecast(order), uses)
        chosen = {id(profile) for profile, _gain in targets}
        aided = [replace(profile, strength=profile.strength * AID_GAIN / profile.card_gain)
                 if id(profile) in chosen else profile for profile in order]
        aided.sort(key=lambda item: item.strength)
        return self._total(aided, careful)[1], targets, max(0, self.base_ready - self._ready(order))

    def estimate(self, members):
        """献祭 members(三个一组, 几组就是用几次) -> AidEstimate; 估不了 None。"""
        members = tuple(members)
        uses = len(aid_groups(members))
        if self.state is None or not uses:
            return None
        self._measure_base()
        total, targets, broken = self._with_aid(members, uses, True, compare=True)
        return AidEstimate(members, tuple((profile.label, gain) for profile, gain in targets), total - self.base,
                           self.base, broken)

    def cheap(self):
        """建议从这些人里挑(最先献祭的在前, 疲劳用过的不要): 大家一般献祭的三个, 排不上队的, 最弱的一半队里的
        (在现成的队里的放最后)。"""
        spent = self.spent
        free = [name for name in self.candidates if name not in spent]
        usual = [name for name in USUAL_OFFER if name in free]
        if self.state is None:
            return list(dict.fromkeys(usual + free))
        plan = self._plan()
        weak = {name for profile in plan[:len(plan) // 2] for name in profile.members}
        busy = {name for profile in plan for name in profile.members}
        ready = {name for profile in plan if profile.candidate.ready for name in profile.members}
        return list(dict.fromkeys(usual + [name for name in free if name not in busy]
                                  + [name for name in free if name in weak - ready]
                                  + [name for name in free if name in weak & ready]))

    def suggest(self, uses=1):
        """建议献祭谁 -> AidEstimate(估不了的 net 是 None); 凑不出人 None。用两次 = 先挑好第一组再挑第二组。"""
        if uses not in self.suggested:
            self.suggested[uses] = self._suggest(uses)
        return self.suggested[uses]

    def _suggest(self, uses):
        before = self.suggest(uses - 1) if uses > 1 else AidEstimate()
        if before is None:
            return None
        chosen = before.members
        pool = [name for name in self.cheap() if name not in chosen][:SUGGEST_POOL]
        groups = [chosen + group for group in combinations(pool, AID_MEMBERS)]
        if not groups:
            return None
        if self.state is None:
            return AidEstimate(groups[0], (), None)

        self._measure_base()

        def worth(group, careful):
            total, _targets, broken = self._with_aid(group, uses, careful, compare=careful)
            return total - self.cost(*group) - broken * BREAK_GAIN * self.base

        first = groups[0]  # 最先献祭的三个
        rough = sorted(groups[1:], key=lambda group: -worth(group, False))[:SUGGEST_FINAL]
        totals = {group: worth(group, True) for group in [first] + rough}
        best = max(totals, key=totals.get)
        return self.estimate(best if totals[best] >= totals[first] + SUGGEST_SLACK else first)


def load_advisor(max_teams=0, fatigue=None, progress=None, listed=(), levels=None):
    """照「自动打本」页存的设置、角色库和学习文件建一个(后台线程里调)。max_teams: 「最多打几队」; 后面几个: 这次开着
    程序时上一回打本读到的疲劳、打到哪(没有就当从头打)、列表里有谁、各人几级。"""
    sync_workshop()  # 和开打时用同一份索引算
    settings, roster = load_settings(), load_roster()
    options = plan_options(settings, MODE_MATRIX)
    pools = candidate_pools(build_catalog(), roster, MODE_MATRIX, options)
    limits = [limit for limit in (max_teams, matrix_team_counts(options.matrix_teams).get(MATRIX_SINGULARITY)) if limit]
    store = MatrixStore.load()
    store.fill_chains(roster)
    season = list(store.seasons.values())[-1] if store.seasons else None
    state = MatrixState(season, progress or Progress(1, 0, 1.0), store) if season is not None and pools.ranked else None
    return AidAdvisor(pools, roster, state, fatigue, min(limits) if limits else None, listed=listed, levels=levels)
