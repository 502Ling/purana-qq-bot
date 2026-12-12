"""定时推送：bot 常驻进程内的小调度器 —— 不烧 token，不依赖外部闹钟。

功能来自 Nico_21599 的同名模块（bot/push.py），搬过来适配**QQ 官方机器人协议**。

和 Nico 版的差别（重要，别照抄 Nico 的配置）：
1. **目标标识不一样**：Nico 走 OneBot，目标是 QQ 号（``group:713844735``）；
   本项目走官方开放平台，目标是 **openid**（``group:<32位大写hex>`` / ``c2c:<openid>``）。
   openid 可以在 ``data/logs/purana.log`` 里搜「收到群聊 group=」拿到。
2. **目标可以多个**：逗号分隔，逐个发。
3. **文本要截断**：官方接口 content 长度上限 400（超了直接 40054007）。
4. **文案可留空**：留空就用内置的 DeepSeek 错峰提醒（见 DEFAULT_TEXT）。

配置（.env）：
    PUSH_TIMES=09:00,14:00            # 触发时刻，多个用逗号
    PUSH_WEEKDAYS=1-5                 # 1=周一 … 7=周日；支持 1-5 或 1,3,5
    PUSH_TARGET=group:<群openid>      # 或 c2c:<私聊openid>，多个用逗号
    PUSH_TEXT=要推送的内容            # 留空 = 用内置文案

⚠️ 主动消息受频控限制（未认证 30 条/分、单群 20 条/分），所以一天两条完全够用。
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
import re
from pathlib import Path
from typing import Awaitable, Callable, Iterable

log = logging.getLogger("purana.push")

# 中国没有夏令时，用固定 +08:00（比 ZoneInfo 稳，Windows 上免 tzdata）
TZ = dt.timezone(dt.timedelta(hours=8))

# send(文本, 目标) —— 目标形如 "group:xxx" / "c2c:xxx"
Send = Callable[[str, str], Awaitable[None]]

# 官方接口 content 的长度上限（保守取 400，超了会被截 / 报错）
MAX_TEXT_LEN = 400

# 内置文案：DeepSeek 官方错峰定价。
# 高峰时段 = UTC 01:00–04:00 与 06:00–10:00（周一至周五，不含中国法定节假日）
#           = 北京时间 09:00–12:00 与 14:00–18:00
# 其余时段（含周末、节假日）半价。
DEFAULT_TEXT = (
    "DeepSeek 高峰时段 09:00–12:00 / 14:00–18:00（工作日）。"
    "这两个窗口之外调用半价，重活建议留到 18:00 以后或周末做。"
)


def parse_weekdays(spec: str) -> set[int]:
    """解析星期：``1-5`` 或 ``1,3,5`` → {1..5}。解析不出来就默认工作日。"""
    days: set[int] = set()
    for part in (spec or "").split(","):
        part = part.strip()
        if not part:
            continue
        m = re.match(r"^(\d)\s*-\s*(\d)$", part)
        if m:
            days.update(range(int(m.group(1)), int(m.group(2)) + 1))
        elif part.isdigit():
            days.add(int(part))
    return days or {1, 2, 3, 4, 5}


def parse_times(spec: str) -> list[tuple[int, int]]:
    """解析时刻：``09:00,14:00`` → [(9, 0), (14, 0)]（去重 + 排序）。"""
    out: list[tuple[int, int]] = []
    for part in (spec or "").split(","):
        m = re.match(r"^\s*(\d{1,2}):(\d{2})\s*$", part)
        if m:
            out.append((int(m.group(1)), int(m.group(2))))
    return sorted(set(out))


def parse_targets(spec: str) -> list[tuple[str, str]]:
    """解析推送目标：``group:OPENID,c2c:OPENID`` → [("group", "OPENID"), ...]。

    认不出来（没写 kind / 冒号）的整段丢掉 —— 宁可不发，也别把消息发到
    「空目标」这种莫名其妙的地方去。
    """
    out: list[tuple[str, str]] = []
    for part in (spec or "").split(","):
        part = part.strip()
        if not part or ":" not in part:
            continue
        kind, _, ident = part.partition(":")
        kind = kind.strip().lower()
        ident = ident.strip()
        if kind in ("group", "c2c") and ident:
            out.append((kind, ident))
    # 去重但保序
    seen: set[tuple[str, str]] = set()
    uniq: list[tuple[str, str]] = []
    for t in out:
        if t not in seen:
            seen.add(t)
            uniq.append(t)
    return uniq


class PushSwitch:
    """定时推送的开关：全局总闸 + 按目标的黑名单（运行时可改，不用重启）。

    和 ``bot.bili.BiliSwitch`` 同一套思路：
    - 总闸初值来自 .env 的 ``PUSH_ENABLE``（0/false/off = 全关）
    - 运行时改过的状态存在 ``data/push_switch.json``（总闸 + 关掉的目标）
    - **文件里的总闸优先于 .env** —— 想要回 .env 的设置就删掉这个文件

    目标键就是 ``kind:id``（如 ``group:330204FC…``），和 Pusher 发消息时用的
    目标串完全一致，避免两处写法对不上。
    """

    def __init__(
        self,
        path,
        enabled: bool = True,
        off_targets: Iterable[str] = (),
    ) -> None:
        self.path = Path(path)
        self.enabled = bool(enabled)
        self.off_targets: set[str] = {
            str(t).strip() for t in off_targets if str(t).strip()
        }
        self._load()

    def _load(self) -> None:
        try:
            data = json.loads(self.path.read_text("utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(data, dict):
            return
        if "enabled" in data:
            self.enabled = bool(data["enabled"])
        targets = data.get("off_targets")
        if isinstance(targets, list):
            self.off_targets = {
                str(t).strip() for t in targets if str(t).strip()
            }

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "enabled": self.enabled,
                "off_targets": sorted(self.off_targets),
            }
            self.path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        except OSError:
            log.warning("推送开关状态写入失败：%s", self.path, exc_info=True)

    def allowed(self, target: str) -> bool:
        """这个目标现在要不要发。总闸关了谁都别发。"""
        if not self.enabled:
            return False
        return str(target).strip() not in self.off_targets

    def set_global(self, on: bool) -> None:
        self.enabled = bool(on)
        self._save()

    def set_target(self, target: str, on: bool) -> None:
        t = str(target).strip()
        if not t:
            return
        if on:
            self.off_targets.discard(t)
        else:
            self.off_targets.add(t)
        self._save()


class Pusher:
    """到点推送文字。纯 asyncio，不烧 token。"""

    def __init__(
        self,
        send: Send,
        *,
        times: str,
        weekdays: str,
        text: str,
        targets: Iterable[tuple[str, str]],
        switch: "PushSwitch | None" = None,
    ) -> None:
        self._send = send
        self._times = parse_times(times)
        self._days = parse_weekdays(weekdays)
        self._text = (text or "").strip() or DEFAULT_TEXT
        self._targets = list(targets)
        self._switch = switch

    @property
    def times(self) -> list[tuple[int, int]]:
        return list(self._times)

    @property
    def targets(self) -> list[tuple[str, str]]:
        return list(self._targets)

    def next_fire(self, now: dt.datetime | None = None) -> dt.datetime | None:
        """下一次触发时间（本地 +08:00）。"""
        now = now or dt.datetime.now(TZ)
        if not self._times:
            return None
        for offset in range(0, 8):
            day = now + dt.timedelta(days=offset)
            if day.isoweekday() not in self._days:
                continue
            for h, m in self._times:
                cand = day.replace(hour=h, minute=m, second=0, microsecond=0)
                if cand > now:
                    return cand
        return None

    async def run(self) -> None:
        if not self._times:
            log.warning("PUSH_TIMES 解析为空，定时推送不启用")
            return
        if not self._targets:
            log.warning("PUSH_TARGET 解析为空，定时推送不启用")
            return
        log.info(
            "定时推送已启用：每天 %s（周%s）→ %s",
            [f"{h:02d}:{m:02d}" for h, m in self._times],
            "".join(str(d) for d in sorted(self._days)),
            ", ".join(f"{k}:{v[:12]}…" for k, v in self._targets),
        )
        while True:
            nxt = self.next_fire()
            if nxt is None:
                return
            wait = max(1.0, (nxt - dt.datetime.now(TZ)).total_seconds())
            log.info("下次推送：%s", nxt.strftime("%Y-%m-%d %H:%M"))
            await asyncio.sleep(wait)
            await self._fire()
            await asyncio.sleep(1)  # 越过这一分钟，别重复触发

    async def _fire(self) -> None:
        text = self._text
        if len(text) > MAX_TEXT_LEN:
            text = text[:MAX_TEXT_LEN]
        for kind, ident in self._targets:
            target = f"{kind}:{ident}"
            # 开关（总闸 / 按目标）在这里生效 —— 改了立刻见效，不用重启。
            if self._switch is not None and not self._switch.allowed(target):
                log.info("定时推送跳过（已关闭）：%s", target)
                continue
            try:
                await self._send(text, target)
                log.info("已推送（%s）：%s", target, text[:40])
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                log.exception("定时推送失败（%s）", target)
