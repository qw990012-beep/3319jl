#!/usr/bin/env python3
"""字表檢查：重複、沒命中、長短詞包含、跨越衝突。

用法：
  python check_dict.py --dict voice_dict.json --scripture scripture.json
  python check_dict.py --dict voice_dict.json --epub 九蓮聖經.epub
注意：epub 裡的「著」有些被改成「着」，所以請以 --scripture（網站資料）為準。
"""
import argparse
import collections

from common import corpus_paragraphs, load_json
from speech import load_dict


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dict', default='voice_dict.json')
    ap.add_argument('--scripture')
    ap.add_argument('--epub')
    a = ap.parse_args()
    if not (a.scripture or a.epub):
        ap.error('請至少給 --scripture 或 --epub')

    raw = load_json(a.dict)
    sd = load_dict(a.dict)
    paras = corpus_paragraphs(a.scripture, a.epub)
    full = '\n'.join(paras)
    print('詞條 %d 條、規則 %d 條；語料 %d 段、%d 字\n'
          % (len(sd.entries), len(raw.get('rules', [])), len(paras), len(full)))

    # 1. 重複
    cnt = collections.Counter(t for t, _ in sd.entries)
    dup = [t for t, c in cnt.items() if c > 1]
    print('【重複的詞條】', dup if dup else '無')

    # 2. 沒命中 / 無作用
    zero = [t for t, _ in sd.entries if t not in full]
    print('\n【在語料中找不到的詞條】%d 條' % len(zero))
    for t in zero:
        print('  ', t)
    same = [t for t, s in sd.entries if t == s]
    print('\n【替換前後相同（沒作用）】', same if same else '無')

    # 3. 長短詞包含（資訊用：最長詞優先會處理）
    keys = [t for t, _ in sd.entries]
    nest = [(x, y) for x in keys for y in keys if x != y and x in y]
    print('\n【長短詞包含】%d 組（最長詞優先會處理，僅供參考）' % len(nest))
    for x, y in nest:
        print('   「%s」被包含在「%s」' % (x, y))

    # 4. 跨越衝突：兩個詞條在文中只重疊一部分，先開始的會生效，另一個被擠掉
    print('\n【跨越衝突（請人工確認）】')
    n = 0
    for p in paras:
        cands = sd.all_candidates(p)
        for i, (s1, e1, k1) in enumerate(cands):
            for s2, e2, k2 in cands[i + 1:]:
                if s2 >= e1:
                    break
                if s2 > s1 and e2 > e1:
                    n += 1
                    print('   「%s」與「%s」重疊 …%s…  → 生效：「%s」，被擠掉：「%s」'
                          % (k1, k2, p[max(0, s1 - 3):e2 + 3], k1, k2))
    if n == 0:
        print('   無')

    # 5. 命中次數前 10
    hits = sorted(((full.count(t), t) for t, _ in sd.entries), reverse=True)[:10]
    print('\n【命中次數前 10】', ', '.join('%s×%d' % (t, c) for c, t in hits))


if __name__ == '__main__':
    main()
