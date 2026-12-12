"""离线自测：复读机 + B站链接提取（不需要联网、不需要 QQ 网关）。

用法：
    .\\venv\\Scripts\\python.exe selftest.py
"""
from __future__ import annotations

import asyncio
import sys

# 本机 stdout 是 GBK(936)，直接打 emoji 会抛 UnicodeEncodeError
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from bot import bili
from bot.push import (
    DEFAULT_TEXT,
    MAX_TEXT_LEN,
    Pusher,
    PushSwitch,
    parse_targets,
    parse_times,
    parse_weekdays,
)
from bot.qq.mentions import detect_at_bot, split_mentions
from bot.repeat import Repeater

FAILED = 0


def check(name: str, cond: bool, extra: str = "") -> None:
    global FAILED
    if cond:
        print(f"  [OK]   {name}")
    else:
        FAILED += 1
        print(f"  [FAIL] {name} {extra}")


def test_mentions() -> None:
    print("\n== @ 占位符识别 ==")
    APP = "1905646947"

    # 1) GROUP_AT_MESSAGE_CREATE：content 是干净的（官方自动去掉了 @ 前缀）
    clean, at = detect_at_bot(
        {"content": "/time"}, APP, "GROUP_AT_MESSAGE_CREATE"
    )
    check("AT事件 → 判为@机器人", at, f"实际 at={at}")
    check("AT事件 → 正文干净", clean == "/time", f"实际 {clean!r}")

    # 2) 全量事件里带 <@!appid> 占位符 → 也要判为 @ 机器人
    clean, at = detect_at_bot(
        {"content": " <@!1905646947> /bili"}, APP, "GROUP_MESSAGE_CREATE"
    )
    check("全量事件带占位符 → @机器人", at, f"实际 at={at}")
    check("全量事件 → 占位符被剥掉", clean == "/bili", f"实际 {clean!r}")

    # 3) 全量事件里 @ 别人 → 不算 @ 机器人，但占位符也要剥
    clean, at = detect_at_bot(
        {"content": " <@7A3B9C1D5E2F4A6B8C0D1E3F5A7B9C2D> 你好"}, APP, "GROUP_MESSAGE_CREATE"
    )
    check("@别人 → 不算@机器人", not at, f"实际 at={at}")
    check("@别人 → 占位符被剥掉", clean == "你好", f"实际 {clean!r}")

    # 4) <@all> → 算 @ 机器人（该响应）
    clean, at = detect_at_bot(
        {"content": " <@all> 大家看看"}, APP, "GROUP_MESSAGE_CREATE"
    )
    check("@全体成员 → 算@机器人", at, f"实际 at={at}")
    check("@全体成员 → 占位符被剥掉", clean == "大家看看", f"实际 {clean!r}")

    # 5) mentions 里含自己的 AppID → 双保险判为 @
    clean, at = detect_at_bot(
        {"content": " 在吗", "mentions": [{"id": APP}]}, APP, "GROUP_MESSAGE_CREATE"
    )
    check("mentions 命中 → @机器人", at, f"实际 at={at}")

    # 6) 普通群消息 → 不算 @ 机器人
    clean, at = detect_at_bot(
        {"content": "今天天气不错"}, APP, "GROUP_MESSAGE_CREATE"
    )
    check("普通消息 → 不算@机器人", not at, f"实际 at={at}")
    check("普通消息 → 正文不变", clean == "今天天气不错", f"实际 {clean!r}")

    # 7) 单独一个 @（后面没字）→ 剥完是空的
    clean, at = split_mentions(" <@!1905646947> ", APP)
    check("单独@ → 正文为空", clean == "", f"实际 {clean!r}")

    # 8) 多个 @ 混在一起
    clean, at = split_mentions(" <@!1905646947> <@ABC123> 帮我看看", APP)
    check("多个@ → 都剥掉", clean == "帮我看看", f"实际 {clean!r}")
    check("多个@ → 机器人仍被识别", at, f"实际 at={at}")


async def test_repeat() -> None:
    print("\n== 复读机 ==")
    sent: list[tuple[str, str]] = []

    async def send(gid: str, text: str) -> None:
        sent.append((gid, text))

    # 1) 一个人刷 3 条 → 不复读
    r = Repeater(0.05, send, min_count=3)
    for _ in range(3):
        r.observe("g1", "顶", "u1")
    await asyncio.sleep(0.2)
    check("同一人刷屏不复读", sent == [], f"实际发了 {sent}")

    # 2) 两个不同的人刷 3 条 → 复读一次
    sent.clear()
    r = Repeater(0.05, send, min_count=3)
    r.observe("g1", "顶", "u1")
    r.observe("g1", "顶", "u2")
    r.observe("g1", "顶", "u1")
    await asyncio.sleep(0.2)
    check("两人刷够条数会复读", sent == [("g1", "顶")], f"实际发了 {sent}")

    # 3) 同一串只复读一次
    sent.clear()
    r.observe("g1", "顶", "u3")
    r.observe("g1", "顶", "u4")
    await asyncio.sleep(0.2)
    check("同一串不复读第二次", sent == [], f"实际发了 {sent}")

    # 4) 话题变了 → 旧串取消，新串重新开始
    sent.clear()
    r = Repeater(0.2, send, min_count=3)
    r.observe("g1", "aaa", "u1")
    r.observe("g1", "aaa", "u2")
    r.observe("g1", "aaa", "u3")   # 够条数，上弦
    r.observe("g1", "bbb", "u1")   # 话题变了 → 取消
    await asyncio.sleep(0.35)
    check("话题变了取消待发", sent == [], f"实际发了 {sent}")

    # 5) 不同群互不串扰
    sent.clear()
    r = Repeater(0.05, send, min_count=3)
    r.observe("g1", "x", "u1")
    r.observe("g2", "x", "u2")
    r.observe("g1", "x", "u3")
    r.observe("g2", "x", "u4")
    r.observe("g1", "x", "u5")
    r.observe("g2", "x", "u6")
    await asyncio.sleep(0.2)
    check("两个群各自触发", sorted(sent) == [("g1", "x"), ("g2", "x")], f"实际发了 {sent}")

    # 6) 命令不参与复读
    sent.clear()
    r = Repeater(0.05, send, min_count=2)
    r.observe("g1", "/help", "u1")
    r.observe("g1", "/help", "u2")
    await asyncio.sleep(0.2)
    check("命令不触发复读", sent == [], f"实际发了 {sent}")

    await r.close()


def test_bili_extract() -> None:
    print("\n== B站链接提取 ==")

    # 1) 纯文本里的 b23 短链
    links = bili.extract_links({"content": "这个视频好看 https://b23.tv/abcdef"})
    check("文本里的短链", links == ["https://b23.tv/abcdef"], f"实际 {links}")

    # 2) 文本里的完整 BV 链接
    links = bili.extract_links(
        {"content": "https://www.bilibili.com/video/BV1xx411c7mD?p=1"}
    )
    check("文本里的完整链接", len(links) == 1 and "BV1xx411c7mD" in links[0], f"实际 {links}")

    # 3) ark_data 里的 jump_url
    links = bili.extract_links({
        "content": " ",
        "ark_data": {
            "ark_type": "tuwen",
            "fields": {"title": "视频", "jump_url": "https://b23.tv/xyz123"},
        },
    })
    check("ark_data 里的短链", links == ["https://b23.tv/xyz123"], f"实际 {links}")

    # 4) msg_elements 嵌套里的链接（引用消息）
    links = bili.extract_links({
        "content": " ",
        "message_type": 103,
        "msg_elements": [
            {"content": "看看这个 https://www.bilibili.com/video/BV1aa411a7aa"},
        ],
    })
    check("引用消息里的链接", len(links) == 1 and "BV1aa411a7aa" in links[0], f"实际 {links}")

    # 5) 无关消息不误报
    links = bili.extract_links({"content": "今天天气不错"})
    check("无关消息不误报", links == [], f"实际 {links}")

    # 6) 非 B 站链接不认
    links = bili.extract_links({"content": "https://example.com/foo"})
    check("非 B 站链接不认", links == [], f"实际 {links}")

    # 7) 卡片构造
    card = bili.build_card({
        "title": "标题", "owner": "UP主", "duration": "3:21",
        "url": "https://www.bilibili.com/video/BV1xx411c7mD",
        "pic": "https://i0.hdslb.com/cover.jpg",
    })
    check("卡片构造成功", card is not None and card["type"] == "tuwen", f"实际 {card}")
    check("卡片字段完整",
          card is not None and set(card["content"]) == {"title", "description", "url", "pic_url"},
          f"实际 {card}")

    # 8) 没封面 → 不发卡片（走文本兜底）
    card = bili.build_card({
        "title": "标题", "url": "https://www.bilibili.com/video/BV1xx411c7mD", "pic": "",
    })
    check("缺封面不构造卡片", card is None, f"实际 {card}")

    # 9) 文本兜底格式
    text = bili.format_video({
        "title": "某视频", "owner": "某UP", "duration": "1:02",
        "url": "https://www.bilibili.com/video/BV1xx411c7mD",
    })
    check("文本格式含标题和链接",
          "某视频" in text and "BV1xx411c7mD" in text, f"实际 {text}")

    # 10) 默认**不带** URL（QQ 会把链接渲染成小程序预览）
    check("默认不带链接", "https://" not in text, f"实际 {text}")

    # 11) BV 号单独一行、不带前缀（双击就能复制）
    lines = text.split("\n")
    check("BV号单独一行", "BV1xx411c7mD" in lines, f"实际 {lines}")
    check("BV号行无前缀", all(
        not l.startswith("BV号") for l in lines
    ), f"实际 {lines}")

    # 12) with_link=True 才带链接
    text2 = bili.format_video({
        "title": "某视频", "url": "https://www.bilibili.com/video/BV1xx411c7mD",
    }, with_link=True)
    check("with_link=True 带链接", "https://www.bilibili.com" in text2, f"实际 {text2}")


async def test_admin_ids() -> None:
    print("\n== 管理员 openid 多值匹配 ==")
    from bot.commands import CommandContext, handle

    # 群里的 member_openid 和私聊的 user_openid 不一样，
    # 白名单里填哪个都得能匹配上
    ctx = CommandContext(
        openid="MEMBER_OPENID",
        is_admin=True,
        author_ids=("AUTHOR_ID", "USER_OPENID", "MEMBER_OPENID"),
    )
    out = await handle("/whoami", ctx)
    check("whoami 列出所有标识",
          "AUTHOR_ID" in out and "USER_OPENID" in out and "MEMBER_OPENID" in out,
          f"实际 {out}")
    check("whoami 没有空行异常", "\n\n\n" not in out, f"实际 {out}")

    # 非管理员跑 /bili → 拒绝
    ctx2 = CommandContext(openid="X", is_admin=False, is_group=True, group_openid="G")
    out2 = await handle("/bili", ctx2)
    check("非管理员 /bili 被拒", "管理员" in out2, f"实际 {out2}")

    # 管理员跑 /bili → 正常
    ctx3 = CommandContext(openid="X", is_admin=True, is_group=True, group_openid="G")
    out3 = await handle("/bili", ctx3)
    check("管理员 /bili 正常", "B站识别" in out3, f"实际 {out3}")

    # /whoami 是公开命令，非管理员也能用
    ctx4 = CommandContext(openid="X", is_admin=False, author_ids=("U2",))
    out4 = await handle("/whoami", ctx4)
    check("非管理员可用 /whoami", "U2" in out4, f"实际 {out4}")

    # quiet_unknown：群里不 @ 时未知命令静默（返回空串，不刷屏）
    ctx5 = CommandContext(openid="X", is_admin=True, quiet_unknown=True)
    out5 = await handle("/nonexistent_cmd", ctx5)
    check("quiet_unknown → 未知命令返回空", out5 == "", f"实际 {out5!r}")

    # 但 quiet_unknown 下已知命令照样回
    ctx6 = CommandContext(openid="X", is_admin=True, quiet_unknown=True)
    out6 = await handle("/time", ctx6)
    check("quiet_unknown → 已知命令正常回", "本地时间" in out6, f"实际 {out6!r}")

    # 非 quiet 时未知命令给提示（老行为不变）
    ctx7 = CommandContext(openid="X", is_admin=True)
    out7 = await handle("/nonexistent_cmd", ctx7)
    check("非 quiet → 未知命令给提示", "未知命令" in out7, f"实际 {out7!r}")

    # 非管理员用管理类命令 + quiet_unknown → 也静默
    ctx8 = CommandContext(openid="X", is_admin=False, quiet_unknown=True)
    out8 = await handle("/restart", ctx8)
    check("quiet_unknown → 无权限命令静默", out8 == "", f"实际 {out8!r}")


async def test_media() -> None:
    print("\n== 富媒体（纯函数部分，不联网）==")
    from bot import media, attachments
    from bot.commands import CommandContext, handle

    # 1) 从回复文本里提取「整行就是图片 URL」的行
    urls = media.extract_image_urls(
        "看图\nhttps://pic.example.com/a.png?x=1\n正文里提到 https://x.com/b.jpg 不算",
        ("example.com",),
    )
    check("提取整行图片 URL", urls == ["https://pic.example.com/a.png?x=1"], f"实际 {urls}")

    # 2) 域名不在白名单 → 不提取（防 SSRF）
    urls = media.extract_image_urls(
        "https://evil.com/a.png", ("example.com",)
    )
    check("白名单外域名不提取", urls == [], f"实际 {urls}")

    # 3) strip 把整行图片 URL 删掉
    text = media.strip_image_lines(
        "看图\nhttps://pic.example.com/a.png\n结尾",
        ("example.com",),
    )
    check("strip 删掉整行 URL", text == "看图\n结尾", f"实际 {text!r}")

    # 4) 非整行的 URL 不删
    text = media.strip_image_lines(
        "见 https://x.com/b.jpg 详情", ("x.com",)
    )
    check("非整行 URL 保留", text == "见 https://x.com/b.jpg 详情", f"实际 {text!r}")

    # 5) file_type 推断：png/jpg 走真图片，gif 降级成文件
    check("png → file_type 1", media.file_type_for("image", "a.png") == 1)
    check("jpg → file_type 1", media.file_type_for("image", "a.jpg") == 1)
    check("gif → file_type 4（降级）", media.file_type_for("image", "a.gif") == 4)
    check("video → file_type 2", media.file_type_for("video", "a.mp4") == 2)
    check("voice → file_type 3", media.file_type_for("voice", "a.silk") == 3)

    # 6) host_allowed 子域名匹配
    check("子域名命中", media.host_allowed("https://a.example.com/x", ("example.com",)))
    check("同级域名不命中", not media.host_allowed("https://nexample.com/x", ("example.com",)))

    # 7) 入站图片提取：只认 image/*
    imgs = attachments.extract_images({
        "content": "",
        "attachments": [
            {"content_type": "image/png", "url": "https://qq.com/1.png"},
            {"content_type": "audio/ogg", "url": "https://qq.com/2.og"},
        ],
    })
    check("只提取图片附件", len(imgs) == 1 and imgs[0].content_type == "image/png", f"实际 {imgs}")

    # 8) 入站图片：引用消息里的图也能提
    imgs = attachments.extract_images({
        "content": "",
        "msg_elements": [
            {"attachments": [{"content_type": "image/jpeg", "url": "https://qq.com/r.jpg"}]},
        ],
    })
    check("引用消息里的图能提", len(imgs) == 1 and imgs[0].content_type == "image/jpeg", f"实际 {imgs}")

    # 9) /image 命令：URL 形式（加进 pending_media）
    ctx = CommandContext(openid="X", is_admin=True, media_enabled=True,
                         image_domains=("example.com",))
    out = await handle("/image https://pic.example.com/a.png", ctx)
    check("/image URL 形式", out == "图来了。" and len(ctx.pending_media) == 1, f"实际 {out} {ctx.pending_media}")

    # 10) /image 命令：白名单外域名拒绝
    ctx = CommandContext(openid="X", is_admin=True, media_enabled=True,
                         image_domains=("example.com",))
    out = await handle("/image https://evil.com/a.png", ctx)
    check("/image 白名单外拒绝", "不在允许" in out and not ctx.pending_media, f"实际 {out}")

    # 11) /image 命令：总闸关了
    ctx = CommandContext(openid="X", is_admin=True, media_enabled=False)
    out = await handle("/image https://pic.example.com/a.png", ctx)
    check("/image 总闸关", "已关闭" in out and not ctx.pending_media, f"实际 {out}")

    # 12) /image 命令：本地文件形式（临时目录）
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        (p / "cat.png").write_bytes(b"fake")
        ctx = CommandContext(openid="X", is_admin=True, media_enabled=True,
                             media_dir=p, image_domains=("example.com",))
        out = await handle("/image cat", ctx)
        check("/image 本地文件", out == "图来了。" and len(ctx.pending_media) == 1, f"实际 {out} {ctx.pending_media}")

        # 13) 本地文件不存在
        ctx = CommandContext(openid="X", is_admin=True, media_enabled=True,
                             media_dir=p, image_domains=("example.com",))
        out = await handle("/image dog", ctx)
        check("/image 本地文件不存在", "没找到" in out and not ctx.pending_media, f"实际 {out}")

        # 14) 目录穿越防御
        ctx = CommandContext(openid="X", is_admin=True, media_enabled=True,
                             media_dir=p, image_domains=("example.com",))
        out = await handle("/image ../secret.png", ctx)
        check("/image 目录穿越拒绝", "不接受路径" in out and not ctx.pending_media, f"实际 {out}")


async def test_pool() -> None:
    print("\n== 随机图片池（/img）==")
    import tempfile
    from pathlib import Path

    from bot.commands import CommandContext, handle
    from bot.pool import POOLS, PoolError, parse_aliases

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "表情包").mkdir()
        (root / "壁纸").mkdir()
        (root / "空池").mkdir()
        # 两张能发的 png + 一张发不了的 gif + 一个非图片文件
        (root / "表情包" / "a.png").write_bytes(b"x")
        (root / "表情包" / "b.jpg").write_bytes(b"x")
        (root / "表情包" / "c.gif").write_bytes(b"x")
        (root / "表情包" / "readme.txt").write_text("x", encoding="utf-8")
        (root / "壁纸" / "w.png").write_bytes(b"x")

        POOLS.configure(root, aliases=parse_aliases("表情=表情包"), default_pool="表情包")

        # 1) 扫池子：gif 不算可发图片，txt 不算
        pools = POOLS.pools(force=True)
        check("扫到两个池子", set(pools) == {"表情包", "壁纸", "空池"}, f"实际 {list(pools)}")
        check("png/jpg 算可发", pools["表情包"].count == 2, f"实际 {pools['表情包'].count}")
        check("gif 单独归类", len(pools["表情包"].others) == 1, f"实际 {pools['表情包'].others}")
        check("txt 被跳过", pools["表情包"].skipped == 1, f"实际 {pools['表情包'].skipped}")

        # 2) 别名解析
        check("别名能命中", POOLS.resolve("表情") == "表情包", f"实际 {POOLS.resolve('表情')}")
        check("完全同名能命中", POOLS.resolve("壁纸") == "壁纸")
        check("忽略大小写能命中", POOLS.resolve("表情包") == "表情包")
        check("找不到返回 None", POOLS.resolve("不存在的池子") is None)

        # 3) 唯一包含匹配
        check("唯一包含匹配", POOLS.resolve("壁") == "壁纸", f"实际 {POOLS.resolve('壁')}")

        # 4) /img 命令：随机抽一张
        ctx = CommandContext(openid="X", is_admin=True, media_enabled=True)
        out = await handle("/img 表情包", ctx)
        check("/img 抽到图", len(ctx.pending_media) == 1, f"实际 {out} {ctx.pending_media}")
        if ctx.pending_media:
            src = Path(ctx.pending_media[0]["source"])
            check("/img 图存在", src.is_file(), f"实际 {src}")
            check("/img 图在池子里", src.parent.name == "表情包", f"实际 {src}")
            check("/img 图是可发格式", src.suffix.lower() in (".png", ".jpg", ".jpeg"), f"实际 {src}")

        # 5) /img 不带参数 → 用默认池子
        ctx = CommandContext(openid="X", is_admin=True, media_enabled=True)
        out = await handle("/img", ctx)
        check("/img 默认池子", len(ctx.pending_media) == 1, f"实际 {out}")

        # 6) /img list → 列出池子
        ctx = CommandContext(openid="X", is_admin=True, media_enabled=True)
        out = await handle("/img list", ctx)
        check("/img list 列出池子", "表情包" in out and "壁纸" in out, f"实际 {out}")

        # 7) 池子不存在 → 友好提示（带相近名字）
        ctx = CommandContext(openid="X", is_admin=True, media_enabled=True)
        out = await handle("/img 不存在", ctx)
        check("/img 池子不存在有提示", "没有叫" in out and not ctx.pending_media, f"实际 {out}")

        # 8) 空池子 → 提示
        ctx = CommandContext(openid="X", is_admin=True, media_enabled=True)
        out = await handle("/img 空池", ctx)
        check("/img 空池提示", "空的" in out and not ctx.pending_media, f"实际 {out}")

        # 9) 发图总闸关了
        ctx = CommandContext(openid="X", is_admin=True, media_enabled=False)
        out = await handle("/img 表情包", ctx)
        check("/img 总闸关", "已关闭" in out and not ctx.pending_media, f"实际 {out}")

        # 10) 别名解析函数本身
        al = parse_aliases("a=b, c = d ,,=x,y=")
        check("别名解析", al == {"a": "b", "c": "d"}, f"实际 {al}")

        POOLS.configure(None)


async def test_pool_gif_only() -> None:
    print("\n== 图片池：只有 gif 的池子 ==")
    import tempfile
    from pathlib import Path

    from bot.pool import POOLS, PoolError

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "动图").mkdir()
        (root / "动图" / "a.gif").write_bytes(b"x")
        POOLS.configure(root)
        try:
            POOLS.pick("动图")
            check("只有 gif → 报错", False, "居然没报错")
        except PoolError as exc:
            check("只有 gif → 提示转格式", "gif" in str(exc) and "png" in str(exc), f"实际 {exc}")
        POOLS.configure(None)


def test_ecust_vision() -> None:
    print("\n== ECUST 视觉（构造请求体，不联网）==")
    from bot.ecust import EcustClient

    client = EcustClient("https://x/api/v1", "key", "glm-4.7")
    # ask_images 会构造多模态内容块 —— 这里只验证它不报错、能构造
    import asyncio

    # 用一个假的 session 跑不通，所以只验证方法存在和签名
    check("ask_images 存在", hasattr(client, "ask_images"))
    check("ask_content 存在", hasattr(client, "ask_content"))


def test_render() -> None:
    print("\n== 文字渲染成图 ==")
    from bot import render

    check("Pillow 可用", render.PIL_AVAILABLE)

    # 1) emoji 要被去掉（雅黑渲染不了，会变豆腐块）
    out = render.clean_text("emoji 🐟 测试")
    check("emoji 被清理", "\U0001F41F" not in out, f"实际 {out!r}")
    check("emoji 清理后文字还在", "测试" in out, f"实际 {out!r}")

    # 2) 换行符统一
    out = render.clean_text("a\r\nb\rc")
    check("换行符统一为 \\n", out == "a\nb\nc", f"实际 {out!r}")

    # 3) 英文单词不被拆开
    toks = render._tokenize("Mixed 中英文 content 混排")
    check("英文单词完整", "Mixed" in toks and "content" in toks, f"实际 {toks}")
    check("中文逐字", "中" in toks and "排" in toks, f"实际 {toks}")

    # 4) 繁简转换
    check("繁转简可用", render.HAS_LCMAP)
    if render.HAS_LCMAP:
        check("繁体转简体", render.to_simplified("僅顯示幫助資訊") == "仅显示帮助资讯",
              f"实际 {render.to_simplified('僅顯示幫助資訊')!r}")
        check("简体保持不变", render.to_simplified("仅显示帮助") == "仅显示帮助",
              f"实际 {render.to_simplified('仅显示帮助')!r}")
        # ⚠️ 回归：emoji（非 BMP）不能被截断
        #    Windows 那边按 UTF-16 code unit 算长度，Python len() 会少算
        for case in ["\U0001F600 test", "\U0001F600\U0001F600 abc", "a\U0001F600b",
                     "hello \U0001F600 world end"]:
            check(f"emoji 不被截断 {case!r}", render.to_simplified(case) == case,
                  f"实际 {render.to_simplified(case)!r}")
        check("英文数字不受影响", render.to_simplified("hello world 123 /help img")
              == "hello world 123 /help img")

    # 5) 字体统一：正文和标题必须来自同一个家族
    regular, bold = render._resolve_family()
    check("字体家族有 Regular", bool(regular), f"实际 {regular!r}")
    check("字体家族有 Bold", bool(bold), f"实际 {bold!r}")
    # ⚠️ 判据是字体**家族名**（getname），不是文件名：
    #    雅黑 Regular 是 msyh.ttc、Bold 是 msyhbd.ttc，文件名不同但同源。
    if regular and bold and render.PIL_AVAILABLE:
        from PIL import ImageFont

        fam_r = ImageFont.truetype(regular, 20).getname()
        fam_b = ImageFont.truetype(bold, 20).getname()
        check("正文标题同源（家族名一致）", fam_r[0] == fam_b[0],
              f"实际 {fam_r} vs {fam_b}")

    # 6) 渲染出图（尺寸合理、不报错）
    if render.PIL_AVAILABLE:
        img = render.render_text("hello 普拉娜\n第二行", title="测试")
        check("渲染出图", img.width > 0 and img.height > 0, f"实际 {img.size}")
        check("有标题栏时图更高",
              render.render_text("x", title="T").height >
              render.render_text("x").height,
              "标题栏高度不对")

        # 7) 长文本会折行（行数变多）
        img2 = render.render_text("很长的文字" * 100)
        check("长文本折行后变高", img2.height > render.render_text("短").height,
              f"实际 {img2.size}")

        # 8) 存文件
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "t.png"
            render.render_to_file("测试", p, title="T")
            check("存成 PNG", p.is_file() and p.stat().st_size > 0, f"实际 {p}")

            # 9) 缓存：同一内容只渲染一次（路径相同）
            p1 = render.render_cached("同样的内容", title="T", cache_dir=Path(td))
            p2 = render.render_cached("同样的内容", title="T", cache_dir=Path(td))
            check("渲染缓存命中", p1 == p2 and p1.is_file(), f"实际 {p1} vs {p2}")

            # 10) 内容不同 → 缓存不串
            p3 = render.render_cached("不同的内容", title="T", cache_dir=Path(td))
            check("不同内容缓存不串", p3 != p1, f"实际 {p3}")


async def test_help_image() -> None:
    print("\n== /help 默认出图 ==")
    import tempfile
    from pathlib import Path

    from bot import render
    from bot.commands import CommandContext, handle

    cache = Path(tempfile.gettempdir()) / "purana_selftest_cache"

    # 1) /help → 图片（空文本回复）
    ctx = CommandContext(openid="X", is_admin=True, media_enabled=True,
                         render_available=render.PIL_AVAILABLE,
                         render_theme="dark", render_dir=cache)
    out = await handle("/help", ctx)
    check("/help 默认出图", len(ctx.pending_media) == 1, f"实际 {ctx.pending_media}")
    check("/help 文本回复为空（不刷屏）", out == "", f"实际 {out!r}")
    if ctx.pending_media:
        import os
        p = ctx.pending_media[0]["source"]
        check("/help 图已生成", os.path.isfile(p) and os.path.getsize(p) > 0, f"实际 {p}")

    # 2) /help text → 纯文本，不出图
    ctx2 = CommandContext(openid="X", is_admin=True, media_enabled=True,
                          render_available=render.PIL_AVAILABLE)
    out2 = await handle("/help text", ctx2)
    check("/help text 是纯文本", "可用命令" in out2, f"实际 {out2[:40]!r}")
    check("/help text 不出图", not ctx2.pending_media, f"实际 {ctx2.pending_media}")

    # 3) 没装 Pillow → 退回纯文本（不能失败）
    ctx3 = CommandContext(openid="X", is_admin=True, media_enabled=True,
                          render_available=False)
    out3 = await handle("/help", ctx3)
    check("没 Pillow → 退回纯文本", "可用命令" in out3, f"实际 {out3[:40]!r}")

    # 4) 发图总闸关了 → 退回纯文本
    ctx4 = CommandContext(openid="X", is_admin=True, media_enabled=False,
                          render_available=render.PIL_AVAILABLE)
    out4 = await handle("/help", ctx4)
    check("发图关闭 → 退回纯文本", "可用命令" in out4, f"实际 {out4[:40]!r}")


def test_phigros() -> None:
    print("\n== Phigros（不依赖存档的那部分）==")
    import os
    import tempfile
    from pathlib import Path

    from bot.phigros import commands as pgr, data, illus, notes, paths

    # 1) 没配 PGR_DATA_ROOT → 状态提示明确
    paths.configure("")
    paths._ROOT = None
    err = paths.status()
    check("没配资源根 → 有明确提示", "PGR_DATA_ROOT" in err, f"实际 {err!r}")

    # 2) 配了但目录不存在 → 提示明确
    with tempfile.TemporaryDirectory() as td:
        paths.configure(td)
        err2 = paths.status()
        check("目录不存在 → 有明确提示", "不存在" in err2, f"实际 {err2!r}")

    # 3) 没配时命令不崩，给提示
    r = pgr.handle(["song", "test"])
    check("没配时命令有提示不崩", bool(r.text), f"实际 {r.text!r}")

    # 4) 如果本机有共享曲库（.env 里的 PGR_DATA_ROOT），跑真实查询
    root = os.getenv("PGR_DATA_ROOT", "").strip()
    if not root:
        print("  (跳过：本机未配 PGR_DATA_ROOT)")
        return
    paths.configure(root)
    check("配了 → 状态正常", paths.status() == "", f"实际 {paths.status()!r}")

    data.maybe_reload()
    check("曲库有歌", len(data.SONGS) > 0, f"实际 {len(data.SONGS)}")

    # 5) 查曲
    hits = data.find("a")
    check("模糊查曲有结果", len(hits) > 0, f"实际 {len(hits)}")

    # 6) 查不存在的歌 → 空
    check("查不存在 → 空", data.find("zzzzzzzznotexist") == [])

    # 7) random 返回合法歌曲
    s = data.random_song()
    check("random 有结果", s is not None and bool(s.name), f"实际 {s}")

    # 8) hardest 按定数降序
    rows = data.hardest("IN", 5)
    check("hardest 返回 5 首", len(rows) == 5, f"实际 {len(rows)}")
    if len(rows) >= 2:
        check("hardest 按定数降序",
              rows[0].const_of("IN") >= rows[1].const_of("IN"),
              f"实际 {rows[0].const_of('IN')} vs {rows[1].const_of('IN')}")

    # 9) 曲绘能查到
    check("曲绘目录有内容", illus.count() > 0, f"实际 {illus.count()}")

    # 10) 命令层：help
    r = pgr.handle(["help"])
    check("/pgr help 有内容", "Phigros" in r.text, f"实际 {r.text[:40]!r}")

    # 11) 命令层：未知子命令
    r2 = pgr.handle(["zzzz"])
    check("未知子命令有提示", "不认识" in r2.text, f"实际 {r2.text!r}")

    # 12) 命令层：cover 返回图 + caption
    with_img = None
    for song in data.SONGS:
        res = pgr.handle(["cover", song.name])
        if res.image:
            with_img = res
            break
    check("cover 能找到曲绘", with_img is not None and bool(with_img.image),
          f"实际 {with_img}")
    if with_img:
        check("cover 图文件存在", Path(with_img.image).is_file(), f"实际 {with_img.image}")
        check("cover 有 caption", bool(with_img.caption), f"实际 {with_img.caption!r}")

    # 13) alias 非管理员被拒
    r3 = pgr.handle(["alias", "x", "y"], is_admin=False)
    check("alias 非管理员被拒", "管理员" in r3.text, f"实际 {r3.text!r}")

    # 14) notes 未覆盖的难度要说清楚（不显示 0/0/0/0）
    empty = None
    for song in data.SONGS:
        res = pgr.handle(["notes", song.name, "AT"])
        if "未覆盖" in res.text:
            empty = res
            break
    if empty:
        check("未覆盖难度不显示 0/0/0/0", "0/0/0/0" not in empty.text, f"实际 {empty.text!r}")


def test_switch() -> None:
    print("\n== B站开关 ==")
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "bili_off.json"
        sw = bili.BiliSwitch(p, enabled=True, mode="black")
        check("黑名单模式默认开", sw.allowed("group", "g1"))
        sw.set_group("g1", False)
        check("关掉后不再识别", not sw.allowed("group", "g1"))
        check("其他群不受影响", sw.allowed("group", "g2"))
        check("私聊不受按群开关影响", sw.allowed("c2c", ""))

        # 重新加载要能读回
        sw2 = bili.BiliSwitch(p, enabled=True, mode="black")
        check("名单持久化", not sw2.allowed("group", "g1"))

        sw3 = bili.BiliSwitch(Path(td) / "w.json", enabled=True, mode="white")
        check("白名单模式默认关", not sw3.allowed("group", "g1"))
        sw3.set_group("g1", True)
        check("白名单开启后可用", sw3.allowed("group", "g1"))

        sw4 = bili.BiliSwitch(p, enabled=False, mode="black")
        check("全局关闸时不识别", not sw4.allowed("c2c", ""))


def test_push() -> None:
    print("\n== 定时推送 ==")
    import datetime as dt

    # 1) 时刻解析
    check("时刻解析", parse_times("09:00,14:00") == [(9, 0), (14, 0)],
          f"实际 {parse_times('09:00,14:00')}")
    check("时刻去重+排序", parse_times("14:00,09:00,14:00") == [(9, 0), (14, 0)],
          f"实际 {parse_times('14:00,09:00,14:00')}")
    check("时刻空串 → 空列表", parse_times("") == [])
    check("时刻容错（带空格/单数字）", parse_times(" 9:00 , 14:30 ") == [(9, 0), (14, 30)],
          f"实际 {parse_times(' 9:00 , 14:30 ')}")

    # 2) 星期解析
    check("星期区间", parse_weekdays("1-5") == {1, 2, 3, 4, 5},
          f"实际 {parse_weekdays('1-5')}")
    check("星期枚举", parse_weekdays("1,3,5") == {1, 3, 5},
          f"实际 {parse_weekdays('1,3,5')}")
    check("星期乱写 → 默认工作日", parse_weekdays("xyz") == {1, 2, 3, 4, 5},
          f"实际 {parse_weekdays('xyz')}")

    # 3) 目标解析（官方协议用 openid）
    tg = parse_targets("group:ABC123,c2c:DEF456")
    check("目标解析", tg == [("group", "ABC123"), ("c2c", "DEF456")], f"实际 {tg}")
    check("目标去重保序",
          parse_targets("group:A,group:A,c2c:B") == [("group", "A"), ("c2c", "B")],
          f"实际 {parse_targets('group:A,group:A,c2c:B')}")
    check("目标缺 kind → 丢掉", parse_targets("ABC123") == [],
          f"实际 {parse_targets('ABC123')}")
    check("目标空 → 空列表", parse_targets("") == [])

    # 4) next_fire
    tz = dt.timezone(dt.timedelta(hours=8))
    p = Pusher(lambda t, g: None, times="09:00,14:00", weekdays="1-5",
               text="", targets=[("group", "A")])
    # 2026-12-11 是周五
    wed = dt.datetime(2026, 12, 9, 10, 0, tzinfo=tz)   # 周三 10:00 → 下一次是 14:00
    nxt = p.next_fire(wed)
    check("下一次触发 = 当天 14:00",
          nxt == dt.datetime(2026, 12, 9, 14, 0, tzinfo=tz), f"实际 {nxt}")
    # 周五 23:00 → 下一个工作日（周一）09:00
    fri = dt.datetime(2026, 12, 11, 23, 0, tzinfo=tz)
    nxt2 = p.next_fire(fri)
    check("周末跳过 → 下周一 09:00",
          nxt2 == dt.datetime(2026, 12, 14, 9, 0, tzinfo=tz), f"实际 {nxt2}")

    # 5) 文案：留空用内置默认（提到高峰时段）
    check("默认文案非空", bool(DEFAULT_TEXT))
    check("默认文案提到高峰", "高峰" in DEFAULT_TEXT, f"实际 {DEFAULT_TEXT!r}")
    check("默认文案不超长", len(DEFAULT_TEXT) <= MAX_TEXT_LEN,
          f"实际 {len(DEFAULT_TEXT)}")
    p2 = Pusher(lambda t, g: None, times="09:00", weekdays="1-5",
                text="", targets=[("group", "A")])
    check("留空文案 → 用默认值", p2._text == DEFAULT_TEXT, f"实际 {p2._text!r}")
    p3 = Pusher(lambda t, g: None, times="09:00", weekdays="1-5",
                text="自定义", targets=[("group", "A")])
    check("自定义文案优先", p3._text == "自定义", f"实际 {p3._text!r}")


def test_push_switch() -> None:
    print("\n== 定时推送开关 ==")
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "push_switch.json"
        sw = PushSwitch(p, enabled=True)
        check("默认全开", sw.allowed("group:A"))
        check("默认总闸开", sw.enabled)

        sw.set_target("group:A", False)
        check("关掉单目标", not sw.allowed("group:A"))
        check("其他目标不受影响", sw.allowed("group:B"))

        # 重新加载要能读回
        sw2 = PushSwitch(p, enabled=True)
        check("名单持久化", not sw2.allowed("group:A"))

        # 总闸关了谁都别发
        sw2.set_global(False)
        check("总闸关 → 全不发", not sw2.allowed("group:B"))
        sw3 = PushSwitch(p, enabled=True)
        check("总闸状态持久化（文件优先于构造参数）", not sw3.enabled)

        # 白名单模式下再打开单目标（先把总闸打开）
        sw3.set_global(True)
        sw3.set_target("group:A", True)
        sw4 = PushSwitch(p, enabled=True)
        check("重开单目标生效", sw4.allowed("group:A"), f"实际 {sw4.off_targets}")


async def test_push_command() -> None:
    print("\n== /push 命令 ==")
    import tempfile
    from pathlib import Path

    from bot.commands import CommandContext, handle

    with tempfile.TemporaryDirectory() as td:
        sw = PushSwitch(Path(td) / "push_switch.json", enabled=True)
        info = {
            "times": "09:00,14:00",
            "weekdays": "1-5",
            "targets": ["group:AAA", "c2c:BBB"],
        }

        # 非管理员 → 拒绝
        ctx0 = CommandContext(openid="X", is_admin=False, push_switch=sw, push_info=info)
        out0 = await handle("/push", ctx0)
        check("非管理员 /push 被拒", "管理员" in out0, f"实际 {out0}")

        # 管理员看状态
        ctx = CommandContext(openid="X", is_admin=True, push_switch=sw, push_info=info)
        out = await handle("/push", ctx)
        check("/push 显示总闸", "总闸" in out, f"实际 {out}")
        check("/push 列出目标", "group:AAA" in out and "c2c:BBB" in out, f"实际 {out}")
        check("/push 显示时刻", "09:00" in out, f"实际 {out}")

        # 关单个目标（按序号）
        out = await handle("/push off 1", ctx)
        check("/push off 1 关掉第一个目标", "group:AAA" in out, f"实际 {out}")
        check("开关状态生效", not sw.allowed("group:AAA"), f"实际 {out}")
        check("第二个目标不受影响", sw.allowed("c2c:BBB"))

        # 再打开
        out = await handle("/push on 1", ctx)
        check("/push on 1 重新打开", sw.allowed("group:AAA"), f"实际 {out}")

        # 总闸
        out = await handle("/push off", ctx)
        check("/push off 关总闸", not sw.enabled, f"实际 {out}")
        check("总闸关掉后状态提示", "已关闭" in out, f"实际 {out}")

        out = await handle("/push on", ctx)
        check("/push on 开总闸", sw.enabled, f"实际 {out}")

        # 认不出的目标 → 报错不崩
        out = await handle("/push off 99", ctx)
        check("序号越界 → 提示", "认不出" in out, f"实际 {out}")

        # 没配目标的情况
        ctx2 = CommandContext(
            openid="X", is_admin=True, push_switch=sw,
            push_info={"times": "", "weekdays": "1-5", "targets": []},
        )
        out = await handle("/push", ctx2)
        check("无目标 → 提示未启用", "PUSH_TARGET" in out, f"实际 {out}")


async def test_push_fire() -> None:
    print("\n== 定时推送：实际发送 ==")
    sent: list[tuple[str, str]] = []

    async def fake_send(text: str, target: str) -> None:
        sent.append((text, target))

    p = Pusher(fake_send, times="09:00", weekdays="1-5", text="测试文案",
               targets=[("group", "G1"), ("c2c", "U1")])
    await p._fire()
    check("发到所有目标", len(sent) == 2, f"实际 {len(sent)}")
    check("目标格式正确",
          sent == [("测试文案", "group:G1"), ("测试文案", "c2c:U1")], f"实际 {sent}")

    # 超长文案要截断（官方接口 content 长度上限）
    sent.clear()
    p2 = Pusher(fake_send, times="09:00", weekdays="1-5", text="长" * 900,
                targets=[("group", "G1")])
    await p2._fire()
    check("超长文案被截断", len(sent) == 1 and len(sent[0][0]) == MAX_TEXT_LEN,
          f"实际 {len(sent[0][0]) if sent else 0}")

    # 某个目标失败不能影响其他目标
    sent.clear()

    async def flaky(text: str, target: str) -> None:
        if target.startswith("group"):
            raise RuntimeError("boom")
        sent.append((text, target))

    p3 = Pusher(flaky, times="09:00", weekdays="1-5", text="x",
                targets=[("group", "G1"), ("c2c", "U1")])
    await p3._fire()
    check("单个目标失败不影响其他", sent == [("x", "c2c:U1")], f"实际 {sent}")

    # 开关：关掉的目标不发，其他照发
    sent.clear()
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as td:
        sw = PushSwitch(Path(td) / "push_switch.json", enabled=True)
        sw.set_target("group:G1", False)
        p4 = Pusher(fake_send, times="09:00", weekdays="1-5", text="x",
                    targets=[("group", "G1"), ("c2c", "U1")], switch=sw)
        await p4._fire()
        check("开关关掉的目标不发", sent == [("x", "c2c:U1")], f"实际 {sent}")

        # 总闸关了 → 一个都不发
        sent.clear()
        sw.set_global(False)
        await p4._fire()
        check("总闸关 → 一个都不发", sent == [], f"实际 {sent}")


async def main() -> int:
    await test_repeat()
    test_bili_extract()
    await test_media()
    await test_pool()
    await test_pool_gif_only()
    test_render()
    await test_help_image()
    test_phigros()
    test_ecust_vision()
    test_switch()
    test_push()
    test_push_switch()
    await test_push_command()
    await test_push_fire()
    await test_admin_ids()
    test_mentions()
    print()
    if FAILED:
        print(f"❌ {FAILED} 项失败")
        return 1
    print("✅ 全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
