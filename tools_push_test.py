"""定时推送的真发验证：用真实的官方接口发一条消息，验证 token + HTTP + payload 全链路。

用法：
    .\\venv\\Scripts\\python.exe tools_push_test.py            # 发到自己的私聊（安全）
    .\\venv\\Scripts\\python.exe tools_push_test.py group:<openid>   # 发到群（会打扰群里的人，慎用）

⚠️ 默认只发私聊。发群会打扰真人，**跑之前先想清楚**。
"""
from __future__ import annotations

import asyncio
import sys

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import aiohttp

from bot.config import load_settings
from bot.push import parse_targets
from bot.qq.api import send_c2c, send_group_msg
from bot.qq.auth import TokenManager

TEST_TEXT = (
    "【定时推送·链路自检】普拉娜的 DeepSeek 错峰提醒已上线："
    "工作日每天 09:00 和 14:00 各推一次，"
    "提醒高峰时段 09:00–12:00 / 14:00–18:00。"
    "（这条是测试，正式推送从下周一开始）"
)


async def main() -> int:
    settings = load_settings()

    # 命令行给了目标就用它；没给就发到管理员自己的私聊（不打扰群里的人）
    if len(sys.argv) > 1:
        targets = parse_targets(sys.argv[1])
    else:
        admin = settings.admin_openid
        if not admin:
            print("ADMIN_OPENID 没配，无法确定私聊目标；请显式给 group:<openid>")
            return 1
        targets = [("c2c", admin)]
    if not targets:
        print("目标解析不出来，不发。")
        return 1
    print(f"目标：{[(k, v[:16] + '…') for k, v in targets]}")

    tokens = TokenManager(settings.app_id, settings.app_secret, settings.token_cache)
    async with aiohttp.ClientSession() as session:
        token = await tokens.get(session)
        for kind, ident in targets:
            if kind == "group":
                status = await send_group_msg(session, token, ident, TEST_TEXT)
            else:
                status = await send_c2c(session, token, ident, TEST_TEXT)
            print(f"{kind}:{ident[:16]}… → HTTP {status}")
            if status >= 400:
                print("发送失败")
                return 1
    print("发完了")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
