"""共用函式：讀 JSON、讀 epub、切句。"""
import html
import json
import os
import re
import zipfile

# 網站抓取時，內文圖片會變成 [[IMG:檔名]] 這種占位符
IMG_RE = re.compile(r'\[\[IMG:([^\]]+)\]\]')


def load_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def is_junk(p):
    """網頁殘留（例如每章最後的「回上頁」按鈕原始碼），不是經文。"""
    t = p.lstrip()
    return t.startswith('<') or '回上頁' in t


def load_scripture(path):
    """讀 scripture.json，並套用同資料夾的 fixes.json（人工修正）。

    fixes.json 格式：[{"chapter": "待時品第二", "find": "復\\n見一年之始", "replace": "復見一年之始"}]
    find 會在「該章所有段落用換行串起來」的文字中尋找，必須剛好出現一次才會套用。
    """
    data = load_json(path)
    for ch in data['chapters']:
        ch['paragraphs'] = [p for p in ch['paragraphs'] if not is_junk(p)]
    fp = os.path.join(os.path.dirname(os.path.abspath(path)), 'fixes.json')
    if os.path.exists(fp):
        for fx in load_json(fp):
            if 'find' not in fx:
                continue
            for ch in data['chapters']:
                if ch['title'] != fx['chapter']:
                    continue
                text = '\n'.join(ch['paragraphs'])
                n = text.count(fx['find'])
                if n != 1:
                    print('[提示] fixes.json：「%s」在「%s」找到 %d 處，略過（0 處通常表示網站已修正）'
                          % (fx['find'].replace('\n', '⏎')[:20], ch['title'], n))
                    continue
                ch['paragraphs'] = text.replace(fx['find'], fx['replace']).split('\n')
    return data


def read_epub(path):
    """回傳 {章名: [段落, ...]}。只讀章節檔（Text/SectionNNNN.xhtml）。"""
    out = {}
    with zipfile.ZipFile(path) as z:
        names = sorted(n for n in z.namelist() if re.search(r'Text/Section\d+\.xhtml$', n))
        for n in names:
            s = z.read(n).decode('utf-8')
            s = re.sub(r'<style.*?</style>', '', s, flags=re.S)
            s = re.sub(r'</(div|p|h\d)>', '\n', s)
            s = re.sub(r'<br\s*/?>', '\n', s)
            s = re.sub(r'<[^>]+>', '', s)
            s = html.unescape(s)
            lines = [ln.strip() for ln in s.split('\n') if ln.strip()]
            if lines:
                out[lines[0]] = lines[1:]
    return out


def corpus_paragraphs(scripture=None, epub=None):
    """把經文資料或 epub 攤平成段落清單（給字表檢查用）。"""
    paras = []
    if scripture:
        for ch in load_scripture(scripture)['chapters']:
            paras.append(ch['title'])  # 章名也會被朗讀
            paras += [IMG_RE.sub('□', p) for p in ch['paragraphs']]
    if epub:
        for title, ps in read_epub(epub).items():
            paras.append(title)
            paras += ps
    return paras


_SENT = re.compile(r'[^。！？]*[。！？]+[」』）”]*|[^。！？]+$')


def split_sentences(text):
    """依 。！？ 切句（句末的引號、括號留在該句）。"""
    return [s.strip() for s in _SENT.findall(text) if s.strip()]
