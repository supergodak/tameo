#!/usr/bin/env python3
"""Tameo/Fuseo アクセス集計（Sparkle の更新確認から日次の利用台数を推計する）。

使い方:
  ssh sakura 'cd /var/log/nginx/ati && for f in $(ls -tr tameo.access.log*); do zcat -f $f; done' > tameo.log
  ssh sakura 'for f in $(ls -tr /var/log/fuseo/access.log*); do zcat -f $f; done' > fuseo.log
  python3 -I scripts/access-stats.py Tameo tameo.log 2026-11-11T16:32

除外ルール（2026-10-23 見直し）:
  - UA が "<App>/" で始まる appcast 取得だけを数える（Pearcleaner 等の他アプリを除く）
  - 1IP1日10回以上の appcast 取得は bot（7/26〜の中国からの30分間隔ポーリング）
  - 開発者の Mac = 検証用 curl/8.7.1 と同じ IP
"""
import collections
import datetime as dt
import re
import sys

LINE = re.compile(r'(\S+) \S+ \S+ \[([^\]]+)\] "(\S+) (\S+)[^"]*" (\d+) \S+ "([^"]*)" "([^"]*)"')
PROBE = re.compile(r'\.env|\.git|\.aws|php|config|credential|admin|wp-|\.json|\.yml|Dockerfile|/api/|/rest/|actuator')
BOT_UA = re.compile(r'bot|crawl|spider|slurp|curl|python|wget|go-http|scan|semrush|ahrefs|headless|preview|httpx'
                    r'|java|okhttp|axios|node|on-behalf-of|compatible', re.I)
STATIC = re.compile(r'^/_next/static/|\.(css|js|png|webp|jpg|svg)(\?|$)')


def load(path):
    rows = []
    for m in map(LINE.match, open(path, errors='replace')):
        if m:
            ip, ts, _meth, p, st, ref, ua = m.groups()
            rows.append((ip, dt.datetime.strptime(ts.split()[0], '%d/%b/%Y:%H:%M:%S'), p, st, ref, ua))
    return rows


def main(app, path, since):
    rows = load(path)
    owner = {r[0] for r in rows if r[5].startswith('curl/8.7.1')}
    sp = [r for r in rows if r[5].startswith(app + '/') and 'appcast' in r[2]]
    per = collections.Counter((r[0], r[1].date()) for r in sp)
    bot = {ip for (ip, _d), c in per.items() if c >= 10}
    daily, first = collections.defaultdict(set), {}
    for ip, t, *_ in sorted(sp, key=lambda r: r[1]):
        if ip in bot or ip in owner:
            continue
        daily[t.date()].add(ip)
        first.setdefault(ip, t.date())

    print('[sparkle daily]  date devices new')
    for d in sorted(daily):
        if d >= since.date() - dt.timedelta(2):
            print(' ', d, len(daily[d]), sum(1 for i in daily[d] if first[i] == d))
    if daily:
        start = dt.date(2026, 10, 26)
        while start + dt.timedelta(6) < max(daily):
            days = [start + dt.timedelta(i) for i in range(7)]
            avg = sum(len(daily[x]) for x in days) / 7
            new = sum(1 for x in days for i in daily[x] if first[i] == x)
            print(f'  week {start} avg {avg:.1f} new {new}')
            start += dt.timedelta(7)

    probers = {r[0] for r in rows if PROBE.search(r[2])}
    static = collections.Counter(r[0] for r in rows if STATIC.search(r[2]))
    human = [r for r in rows
             if r[0] not in probers and r[0] not in owner and not BOT_UA.search(r[5]) and static[r[0]] >= 2
             and re.search(r'Macintosh|iPhone|iPad|Windows|Android|Linux', r[5])
             and not r[2].startswith('/_next') and not re.search(r'\.\w{2,5}$', r[2].split('?')[0])]
    by_day = collections.defaultdict(set)
    for r in human:
        by_day[r[1].date()].add(r[0])
    print('[human visitors/day]', ' '.join(f'{d:%m/%d}:{len(v)}' for d, v in sorted(by_day.items())[-14:]))
    print('[human hits since]', since)
    for ip, t, p, _st, ref, ua in human:
        if t >= since:
            dev = next((k for k in ('iPhone', 'Android', 'Windows', 'Macintosh', 'Linux') if k in ua), '?')
            print(f'  {t:%m/%d %H:%M} {ip} {p[:32]} ref={re.sub(r"^https?://", "", ref)[:50]} | {dev}')


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], dt.datetime.fromisoformat(sys.argv[3]))
