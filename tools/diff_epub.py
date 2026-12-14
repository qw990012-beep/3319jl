#!/usr/bin/env python3
"""把 epub 和網站資料（scripture.json）逐章逐字比對，產生報告與字表候選。

用法：
  python diff_epub.py --epub 九蓮聖經.epub --scripture scripture.json \
         --report epub_vs_site.md --candidates dict_candidates.json

報告內容：
  - 換字 / 改寫：網站與 epub 用字不同（可能是你當初為了朗讀做的調整）
  - epub 缺漏：網站有、epub 沒有的文字
  - epub 多出：epub 有、網站沒有的文字（例如你加的轉錄）
  - 空格：epub 中網站沒有的空格（可能是調整讀音用的停頓）
比對時會忽略所有空白與換行（epub 的斷行是手動複製造成的）。
"""
import argparse
import difflib
import json
import re

from common import IMG_RE, load_scripture, read_epub

WS = r'[\s\u00a0\u3000]'
NUM_RE = re.compile(r'第([〇○零一二三四五六七八九十百]+)[品]?$')


def chapter_key(title):
    m = NUM_RE.search(title.strip())
    return m.group(1) if m else title.strip()


def site_text(paragraphs):
    """網站段落 → 比對用字串。獨立一行的圖片占位符略過；夾在句中的當作一個「□」。"""
    out = []
    for p in paragraphs:
        if IMG_RE.fullmatch(p.strip()):
            continue
        out.append(IMG_RE.sub('□', p))
    return out


def norm(paragraphs):
    return re.sub(WS, '', ''.join(paragraphs).replace('\ue000', '□'))


def space_hacks(epub_paras, site_paras):
    """epub 裡有、網站同一位置沒有的空白。"""
    site_all = '\n'.join(site_paras)
    found = []
    for p in epub_paras:
        for m in re.finditer(r'(?<=\S)%s+(?=\S)' % WS, p):
            pre = re.sub(WS, '', p[:m.start()])[-4:]
            post = re.sub(WS, '', p[m.end():])[:4]
            if not pre or not post:
                continue
            if not re.search(re.escape(pre) + WS + '+' + re.escape(post), site_all):
                found.append((pre, post))
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--epub', required=True)
    ap.add_argument('--scripture', required=True)
    ap.add_argument('--report', default='epub_vs_site.md')
    ap.add_argument('--candidates', default='dict_candidates.json')
    a = ap.parse_args()

    epub = {chapter_key(t): (t, ps) for t, ps in read_epub(a.epub).items()}
    site = load_scripture(a.scripture)['chapters']
    lines = ['# epub 與網站比對報告\n']
    cands, totals = [], dict(replace=0, delete=0, insert=0, space=0)
    seen = set()
    for ch in site:
        key = chapter_key(ch['title'])
        seen.add(key)
        if key not in epub:
            lines.append('## %s\n- epub 沒有這一章\n' % ch['title'])
            totals['delete'] += 1
            continue
        _t, eps = epub[key]
        sp = site_text(ch['paragraphs'])
        S, E = norm(sp), norm(eps)
        items = []
        sm = difflib.SequenceMatcher(None, S, E, autojunk=False)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == 'equal':
                continue
            ctx = lambda txt, x, y: txt[max(0, x - 4):x] + '【' + txt[x:y] + '】' + txt[y:y + 4]
            if tag == 'replace':
                kind = '換字' if (i2 - i1 == 1 and j2 - j1 == 1) else '改寫'
                items.append('- %s：網站「%s」→ epub「%s」　…%s…' % (kind, S[i1:i2], E[j1:j2], ctx(S, i1, i2)))
                totals['replace'] += 1
                if i2 - i1 <= 6 and j2 - j1 <= 6:
                    cands.append({'chapter': ch['title'],
                                  'text': S[max(0, i1 - 3):i2 + 3],
                                  'speak': E[max(0, j1 - 3):j2 + 3],
                                  'note': 'epub 與網站用字不同，請確認是否為朗讀調整'})
            elif tag == 'delete':
                items.append('- epub 缺漏：網站有「%s」　…%s…' % (S[i1:i2][:60], ctx(S, i1, i2)))
                totals['delete'] += 1
            else:
                items.append('- epub 多出：「%s」　…%s…' % (E[j1:j2][:80], ctx(E, j1, j2)))
                totals['insert'] += 1
        hacks = space_hacks(eps, sp)
        for pre, post in hacks:
            items.append('- 空格：epub 在「%s」與「%s」之間有空格，網站沒有' % (pre, post))
            totals['space'] += 1
        lines.append('## %s\n%s\n' % (ch['title'], '\n'.join(items) if items else '- 完全一致'))
    for key, (t, _) in epub.items():
        if key not in seen:
            lines.append('## %s\n- 網站資料裡沒有這一章\n' % t)
    lines.insert(1, '換字/改寫 %(replace)d 處、缺漏 %(delete)d 處、多出 %(insert)d 處、空格 %(space)d 處\n' % totals)
    with open(a.report, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))
    with open(a.candidates, 'w', encoding='utf-8') as f:
        json.dump(cands, f, ensure_ascii=False, indent=1)
    print(lines[1])
    print('報告：%s　字表候選：%s（%d 筆）' % (a.report, a.candidates, len(cands)))


if __name__ == '__main__':
    main()
