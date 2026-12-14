"""字表套用：把「顯示用經文」轉成「朗讀用文字」。

規則：
1. 最長詞優先（例如「聖域佛土」比「佛土」優先）。
2. 從左到右掃描，每個位置只取一個詞條，替換結果不會被再次替換。
3. 只用在朗讀文字，顯示的經文永遠不動。
"""
import re

from common import load_json


class SpeechDict:
    def __init__(self, entries, rules=()):
        self.entries = []
        for e in entries:
            if not e.get('text'):
                raise ValueError('字表有空的 text 欄位：%r' % (e,))
            self.entries.append((e['text'], e['speak']))
        self.by_first = {}
        for t, s in self.entries:
            self.by_first.setdefault(t[0], []).append((t, s))
        for v in self.by_first.values():
            v.sort(key=lambda x: -len(x[0]))
        self.rules = [(r.get('id', r['pattern']), re.compile(r['pattern']), r['replace'])
                      for r in rules]

    def match_at(self, text, i):
        """回傳 (長度, 替換文字, 來源名稱)，沒有則 None。同位置取最長。"""
        best = None
        for t, s in self.by_first.get(text[i], ()):
            if text.startswith(t, i):
                best = (len(t), s, t)
                break
        for name, rx, rep in self.rules:
            m = rx.match(text, i)
            if m and m.end() > i and (best is None or m.end() - i > best[0]):
                best = (m.end() - i, m.expand(rep), name)
        return best

    def convert(self, text):
        out, i = [], 0
        while i < len(text):
            m = self.match_at(text, i)
            if m:
                out.append(m[1])
                i += m[0]
            else:
                out.append(text[i])
                i += 1
        return ''.join(out)

    def all_candidates(self, text):
        """列出每個詞條、規則在文字中的所有出現位置：[(start, end, 名稱)]。"""
        res = []
        for t, _ in self.entries:
            for m in re.finditer('(?=%s)' % re.escape(t), text):
                res.append((m.start(), m.start() + len(t), t))
        for name, rx, _ in self.rules:
            for m in rx.finditer(text):
                res.append((m.start(), m.end(), name))
        return sorted(res)


def load_dict(path):
    d = load_json(path)
    return SpeechDict(d['entries'], d.get('rules', []))
