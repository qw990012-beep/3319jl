#!/usr/bin/env python3
"""診斷：在「你的電腦」上，用 raw_html 裡存好的網頁，測試各種抽取方法會不會吞字。

直接執行：  python diagnose_page.py
結果存成 diagnose_out.txt，請把全部內容貼給我（或附加檔案）。
需要先跑過 crawl_site.py（要有 raw_html\\3.html、91.html、98.html）。
"""
import os
import platform
import re
import sys
import warnings

warnings.filterwarnings('ignore')
import bs4
from bs4 import BeautifulSoup

from crawl_site import parse_chapter, parse_chapter_regex

# 網站 id → 檢查「這段文字有沒有被抓到」
CHECKS = {
    '3': ('第一品：「同報」圖片後面的「情。」', lambda t: bool(re.search(r'同報\[\[IMG:[^\]]+\]\]情。', t))),
    '91': ('無字品：圖片後面的「母曰：鳥鳴振翅」', lambda t: '母曰：鳥鳴振翅' in t),
    '98': ('善中邪品：「露心欲，抑惡以遮機心」', lambda t: '露心欲，抑惡以遮機心' in t),
}


def naive_text(html):
    """最簡單的做法：整頁直接把標籤拿掉。"""
    h = re.sub(r'<(script|style)\b.*?</\1>', '', html, flags=re.S | re.I)
    h = re.sub(r'<img\b[^<>]*>?', lambda m: '[[IMG:%s]]' % re.search(r'/([^/"\'\s]+\.\w+)["\']', m.group(0)).group(1)
               if re.search(r'/([^/"\'\s]+\.\w+)["\']', m.group(0)) else '', h, flags=re.I)
    h = re.sub(r'<[A-Za-z/!][^<>]*>?', '', h)
    return re.sub(r'\s', '', h)


def main():
    out = ['Python %s ｜ bs4 %s ｜ %s' % (sys.version.split()[0], bs4.__version__, platform.platform())]
    for mod in ('lxml', 'html5lib'):
        try:
            __import__(mod); out.append('%s：已安裝' % mod)
        except ImportError:
            out.append('%s：未安裝' % mod)
    for pid, (label, ok) in CHECKS.items():
        path = os.path.join('raw_html', '%s.html' % pid)
        out.append('\n##### id=%s  檢查：%s' % (pid, label))
        if not os.path.exists(path):
            out.append('  找不到 %s' % path); continue
        with open(path, encoding='utf-8') as f:
            html = f.read()
        methods = {}
        for feat in ('html.parser', 'lxml', 'html5lib'):
            try:
                methods['bs4+' + feat] = parse_chapter(html, feat)[2]
            except Exception as e:  # noqa: BLE001
                methods['bs4+' + feat] = 'ERR %s' % type(e).__name__
        methods['正規式'] = parse_chapter_regex(html)[2]
        for name, paras in methods.items():
            if isinstance(paras, str):
                out.append('  %-16s %s' % (name, paras)); continue
            joined = '\n'.join(paras)
            out.append('  %-16s %s（%d 段、%d 字）' % (name, '有抓到' if ok(joined) else '【沒抓到】', len(paras), len(joined)))
        out.append('  %-16s %s' % ('整頁拿掉標籤', '有抓到' if ok(naive_text(html).replace('[[IMG:', '[[IMG:')) else '【沒抓到】'))
        soup = BeautifulSoup(html, 'html.parser')
        nested = [(i.get('src', '')[-26:], [str(c)[:20] for c in i.contents][:3]) for i in soup.find_all('img') if i.contents]
        out.append('  html.parser 解析後，「圖片標籤裡面包著東西」的有 %d 個：%s' % (len(nested), nested[:3]))
        out.append('  網頁中「九蓮聖道白陽三盤民主辦道」出現 %d 次' % html.count('九蓮聖道白陽三盤民主辦道'))
    with open('diagnose_out.txt', 'w', encoding='utf-8') as f:
        f.write('\n'.join(out))
    print('完成。請用記事本打開同資料夾的 diagnose_out.txt，把全部內容貼給我（或附加檔案）。')


if __name__ == '__main__':
    main()
