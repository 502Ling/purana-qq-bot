"""真机验证 /push 命令：读真实 .env + 真实开关文件，**不发任何消息**。

用法：
    .\\venv\\Scripts\\python.exe tools_push_switch_check.py

只打印 /push 会输出什么、以及开关会不会生效 —— 不碰 QQ 接口。
"""
from __future__ import annotations

import asyncio
import sys

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from bot.commands import CommandContext, handle
from bot.config import load_settings
from bot.push import PushSwitch, parse_targets


async def main() -> int:
    settings = load_settings()
    targets = parse_targets(settings.push_target)
    sw = PushSwitch(settings.data_dir / "push_switch.json", settings.push_enabled)
    info = {
        "times": settings.push_times,
        "weekdays": settings.push_weekdays,
        "text": settings.push_text,
        "targets": [f"{k}:{v}" for k, v in targets],
    }
    ctx = CommandContext(
        openid="CHECK", is_admin=True, push_switch=sw, push_info=info,
    )

    lines: list[str] = []
    lines.append("===== /push =====")
    lines.append(await handle("/push", ctx))
    lines.append("")
    lines.append("===== 开关状态 =====")
    lines.append(f"总闸 enabled = {sw.enabled}")
    lines.append(f"关掉的目标 = {sorted(sw.off_targets) or '（无）'}")
    lines.append(f"开关文件 = {sw.path} 存在 = {sw.path.exists()}")

    # 真机验一遍：关单个目标 → 看文件 → 再打开（结束时状态复原）
    lines.append("")
    lines.append("===== 落盘验证（结束时复原）=====")
    lines.append(await handle("/push off 1", ctx))
    lines.append(f"关掉后文件内容 = {sw.path.read_text('utf-8').strip().replace(chr(10), ' ')}")
    lines.append(await handle("/push on 1", ctx))
    lines.append(f"复原后文件内容 = {sw.path.read_text('utf-8').strip().replace(chr(10), ' ')}")
    lines.append("")
    lines.append("===== 最终 /push =====")
    lines.append(await handle("/push", ctx))

    out = "\n".join(lines)
    # 自己写 UTF-8 文件（PowerShell 的 > 会按 GBK 误解码，中文会花）
    from pathlib import Path
    Path("push_check_out.txt").write_text(out, encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
