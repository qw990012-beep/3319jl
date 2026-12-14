#!/usr/bin/env python3
"""查看某幾頁的「原始網頁碼」在指定文字附近長什麼樣，結果存成 debug_out.txt。

直接執行（不用加任何參數）：
    python debug_page.py
  會自動查三個有問題的位置：第一品「同報」、無字品「攀椽」、善中邪品「雙目」。

也可以自己指定：
    python debug_page.py 91 攀椽
  （91 是網站 id；後面可給多個關鍵字，預設 同報、回上頁）

如果同資料夾有 raw_html\\<id>.html（抓取時存的），會直接讀它，不用上網。
"""
import os
import sys

import requests

from crawl_site import BASE, HEADERS, PARAMS

DEFAULT_JOBS = [('3', ['同報']), ('91', ['攀椽']), ('98', ['雙目'])]


def get_html(pid):
    path = os.path.join('raw_html', '%s.html' % pid)
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            return f.read(), '本機 ' + path
    r = requests.get(BASE + 'shu_page.php', params=dict(PARAMS, id=pid), headers=HEADERS, timeout=30)
    r.encoding = 'utf-8'
    return r.text, '網站'


def main():
    args = sys.argv[1:]
    jobs = [(args[0], args[1:] or ['同報', '回上頁'])] if args else DEFAULT_JOBS
    out = []
    for pid, keys in jobs:
        try:
            h, src = get_html(pid)
        except Exception as e:  # noqa: BLE001
            out.append('##### id=%s 讀取失敗：%s\n' % (pid, e))
            continue
        out.append('##### id=%s（來源：%s，長度 %d 字元）' % (pid, src, len(h)))
        for k in keys:
            i = h.find(k)
            out.append('\n===== 「%s」%s =====' % (k, '' if i >= 0 else '（找不到）'))
            if i >= 0:
                out.append(h[max(0, i - 200): i + 700])
        out.append('\n')
    with open('debug_out.txt', 'w', encoding='utf-8') as f:
        f.write('\n'.join(out))
    print('完成。請用記事本打開同資料夾的 debug_out.txt，把全部內容貼給我（或直接附加檔案）。')


if __name__ == '__main__':
    main()
