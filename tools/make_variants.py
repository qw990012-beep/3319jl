#!/usr/bin/env python3
"""掃描 scripture.json 裡所有內文圖片，補進 variants.json（已填的不會被覆蓋）。

用法：python make_variants.py scripture.json variants.json
句中的圖片 → kind=glyph（APP 以小圖顯示，speak 先空白，請填朗讀用字）
獨立一行的圖片 → kind=image（保留為圖片，不朗讀）
"""
import json
import re
import sys

from common import IMG_RE, load_json, load_scripture


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else 'scripture.json'
    dst = sys.argv[2] if len(sys.argv) > 2 else 'variants.json'
    try:
        v = load_json(dst)
    except FileNotFoundError:
        v = {}
    added = []
    for ch in load_scripture(src)['chapters']:
        for i, p in enumerate(ch['paragraphs']):
            for m in IMG_RE.finditer(p):
                name = m.group(1)
                if name in v:
                    continue
                inline = p.strip() != m.group(0)
                a, b = p[max(0, m.start() - 6):m.start()], p[m.end():m.end() + 6]
                ctx = '%s[圖]%s' % (re.sub(IMG_RE, '[圖]', a), re.sub(IMG_RE, '[圖]', b))
                note = '%s 第%d段：…%s…' % (ch['title'], i + 1, ctx) if inline else '%s 第%d段：獨立圖片' % (ch['title'], i + 1)
                v[name] = ({'kind': 'glyph', 'speak': '', 'note': note + '（待確認這是什麼字、朗讀用字）'} if inline
                           else {'kind': 'image', 'note': note})
                added.append((ch['title'], name, v[name]['kind'], ctx if inline else ''))
    with open(dst, 'w', encoding='utf-8') as f:
        json.dump(v, f, ensure_ascii=False, indent=1)
    print('新增 %d 筆到 %s' % (len(added), dst))
    for t, n, k, c in added:
        print('  %-12s %-6s %s  %s' % (t[:10], k, n, c))


if __name__ == '__main__':
    main()
