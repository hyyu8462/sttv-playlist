# -*- coding: utf-8 -*-
"""每日刷新汕头台直播源订阅文件（GitHub Actions / 本地均可运行）。

生成 4 个文件：
  playlist.m3u  今日官方直连（任意 M3U 播放器）
  vstv.txt      VsTV / TVBox / 猫影视 多线路（30 天，推荐）
  vstv.m3u      标准 M3U 多线路（同名频道自动合并为多条线路）
  status.json   生成时间与今日 pathname，便于排查

用法：
  python refresh_playlist.py
  python refresh_playlist.py --days 30 --out .
本脚本只依赖 Python 标准库，不联网也能生成；t 取当前时间 + 365 天，
服务器只校验 t >= 当前时间、不校验上限，因此生成的地址在对应日期一定有效。
"""
import argparse
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

KEY = "bf9b2cab35a9c38857b82aabf99874aa96b9ffbb"
HOST = "https://sttv-hls.strtv.cn"
TZ = timezone(timedelta(hours=8))  # Asia/Shanghai
T_OFFSET = 365 * 86400
DIGITS = "0123456789abcdefghijklmnopqrstuvwxyz"

# (内部代号, 官方频道 ID, 码率, 显示名, tvg-id)
CHANNELS = [
    ("st1", "lKGXIQa", "500", "汕头新闻综合", "gdsttv1"),
    ("st2", "7xjJK9d", "500", "汕头经济生活", "gdsttv2"),
]


def b36(n):
    if n == 0:
        return "0"
    s = ""
    while n:
        n, r = divmod(n, 36)
        s = DIGITS[r] + s
    return s


def pathname(e, today_ms, weekday):
    """官方 pathname 算法：频道 ID 字符累加 + 当天 0 点毫秒时间戳的 base36 变换。"""
    r = 0
    d = -1
    l = 0
    for ch in e:
        p = ord(ch)
        r += p
        if d != -1:
            l += d - p
        d = p
    r += l
    s = b36(r)
    c = b36(today_ms)
    u = sum(ord(x) for x in c)
    c = c[5:] + c[:5]
    f = abs(u - r)
    c = s[::-1] + c
    g = c[:4]
    w = c[4:]
    b = weekday % 2
    m = []
    for a in range(len(e)):
        if a % 2 == b:
            m.append(c[a % len(c)])
        else:
            h = a - 1
            if h >= 0:
                v = g.find(e[h])
                m.append(e[h] if v < 0 else w[v])
            else:
                m.append(g[a % len(g)])
    return (b36(f)[::-1] + "".join(m))[:len(e)]


def make_url(cid, rate, now):
    today0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
    today_ms = int(today0.timestamp()) * 1000
    weekday = int(now.strftime("%w"))  # 0=周日，与 PHP date('w') 一致
    t = format(int(now.timestamp()) + T_OFFSET, "x")
    pn = pathname(cid, today_ms, weekday)
    path = "/%s/%s/%s.m3u8" % (cid, rate, pn)
    sign = hashlib.md5((KEY + path + t).encode()).hexdigest()
    return "%s%s?sign=%s&t=%s" % (HOST, path, sign, t), pn


def build(out_dir, days):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(TZ)

    data = []
    for key, cid, rate, name, tvg in CHANNELS:
        urls = []
        pns = []
        for i in range(days):
            url, pn = make_url(cid, rate, now + timedelta(days=i))
            urls.append(url)
            pns.append(pn)
        data.append((key, name, tvg, urls, pns))

    # 1. 今日直连 M3U
    m3u = ["#EXTM3U"]
    for _, name, tvg, urls, _ in data:
        m3u.append('#EXTINF:-1 tvg-id="%s" group-title="汕头",%s' % (tvg, name))
        m3u.append(urls[0])
    (out_dir / "playlist.m3u").write_text("\n".join(m3u) + "\n", encoding="utf-8")

    # 2. VsTV / TVBox 多线路 TXT（不要加 # 注释行，会被当数据行解析）
    txt = ["汕头,#genre#"]
    for _, name, _, urls, _ in data:
        txt.append("%s,%s" % (name, "#".join(urls)))
    (out_dir / "vstv.txt").write_text("\n".join(txt) + "\n", encoding="utf-8")

    # 3. 标准 M3U 多线路（VsTV 会把同名条目合并成多条线路）
    multi = ["#EXTM3U"]
    for _, name, tvg, urls, _ in data:
        for u in urls:
            multi.append('#EXTINF:-1 tvg-id="%s" group-title="汕头",%s' % (tvg, name))
            multi.append(u)
    (out_dir / "vstv.m3u").write_text("\n".join(multi) + "\n", encoding="utf-8")

    # 4. 状态文件（便于确认定时任务真的跑过）
    status = {
        "generated_at": now.strftime("%Y-%m-%d %H:%M:%S %z"),
        "days": days,
        "channels": {
            key: {"name": name, "today_pathname": pns[0], "today_url": urls[0]}
            for key, name, _, urls, pns in data
        },
    }
    (out_dir / "status.json").write_text(
        json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print("生成时间:", status["generated_at"])
    print("已写出:", ", ".join(["playlist.m3u", "vstv.txt", "vstv.m3u", "status.json"]))
    for key, name, _, urls, pns in data:
        print("  %s (%s) 今日 pathname=%s" % (name, key, pns[0]))
        print("    %s" % urls[0])
    return status


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=30, help="预生成天数，默认 30")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent),
                    help="输出目录，默认脚本所在目录")
    args = ap.parse_args()
    build(args.out, args.days)
