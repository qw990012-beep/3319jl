#!/usr/bin/env python3
"""經文資料檢查：找出可能抓錯或網站本身斷行的地方，供人工確認（不會自動修改）。

用法：python lint_scripture.py scripture.json [--suggest fixes_suggested.json]
  --suggest：把「疑似網站斷行」整理成 fixes.json 格式的建議（接起來），請逐筆確認後再貼進 fixes.json
確認有問題的，在 fixes.json 加一筆修正（格式見 README）。
"""
import json
import re
import sys

from common import IMG_RE, is_junk, load_json, load_scripture

END = '。！？：；，、」』）”…!?;:,.)'


def main():
    args = sys.argv[1:]
    suggest = None
    if '--suggest' in args:
        k = args.index('--suggest')
        suggest = args[k + 1]
        del args[k:k + 2]
    sugg = []
    path = args[0] if args else 'scripture.json'
    raw = {c['title']: c['paragraphs'] for c in load_json(path)['chapters']}
    data = load_scripture(path)
    n = 0
    for ch in data['chapters']:
        ps = ch['paragraphs']

        def noend(j):
            return (0 <= j < len(ps) and ps[j][-1] not in END and not IMG_RE.fullmatch(ps[j])
                    and not ps[j].endswith(']]'))

        for i, p in enumerate(ps):
            nxt = ps[i + 1] if i + 1 < len(ps) else ''
            issues = []
            if re.search(r'[^\]]\[\[IMG:[^\]]+\]\]$', p):
                issues.append('句子結尾是圖片，圖片後面可能少了字')
            verse = bool(re.search(r'[ \u00a0\u3000]', p)) or (len(p) <= 14 and (noend(i - 1) or noend(i + 1)))
            if (noend(i) and not IMG_RE.fullmatch(nxt) and nxt and not verse):
                issues.append('句尾沒有標點，可能是網站斷行（偈語請忽略）→ 下一段：「%s」' % nxt[:12])
            if '\ue000' in p:
                issues.append('含有私用區字元')
            if suggest and any('斷行' in x for x in issues):
                text = '\n'.join(ps)
                for k in range(6, 30, 4):
                    find = p[-k:] + '\n' + nxt[:k]
                    if text.count(find) == 1:
                        sugg.append({'chapter': ch['title'], 'find': find, 'replace': p[-k:] + nxt[:k]})
                        break
            for msg in issues:
                n += 1
                print('%s ｜ %s\n    …%s\n' % (ch['title'], msg, p[-40:]))
    if suggest:
        with open(suggest, 'w', encoding='utf-8') as f:
            json.dump(sugg, f, ensure_ascii=False, indent=1)
        print('已輸出 %d 筆接行建議到 %s（偈語、條列式短句可能被誤列，請逐筆確認）' % (len(sugg), suggest))
    junk = sum(1 for t, ps in raw.items() for p in ps if is_junk(p))
    print('共 %d 項待確認；已自動略過 %d 段網頁殘留（如「回上頁」按鈕）。' % (n, junk))


if __name__ == '__main__':
    main()
