#!/usr/bin/env python3
"""錄音：經文 → 套用字表 → 逐句合成語音 → 每章合併成一個音檔，並輸出逐句時間軸。

在 Windows 上使用（Windows 內建語音 SAPI）：
  pip install pywin32
  python record_windows.py --list-voices
  python record_windows.py --voice Hanhan --chapters 1-3 --out audio
  python record_windows.py --engine fake --chapters 1 --out audio_test   # 不需要 Windows，測流程用

輸出（--out 資料夾）：
  chNNN.wav / chNNN.mp3（有安裝 ffmpeg 才會轉 mp3）、chNNN.json（顯示文字＋時間軸）、index.json
  cache/ 是每一句的快取：字表或經文更新後再執行，只會重錄有變動的句子。

--chapters 用的是「在 scripture.json 中的順序」（1 = 第一章），可寫 1-3 或 1,5,9。
"""
import argparse
import hashlib
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import wave
from xml.sax.saxutils import escape

from common import IMG_RE, load_json, load_scripture, split_sentences
from speech import load_dict

SENT_GAP = 0.25   # 句與句之間停頓（秒）
PARA_GAP = 0.60   # 段與段之間停頓（秒）


class FakeEngine:
    """測流程用：產生與字數成比例的長度的音調，不是真的語音。"""
    name, voice = 'fake', 'fake'

    def synth(self, text, path, xml=False):
        text = re.sub(r'<[^>]*>', '', text)
        n = max(len(text.replace(' ', '')), 1)
        dur, rate = max(0.3, 0.18 * n), 22050
        frames = b''.join(struct.pack('<h', int(3000 * math.sin(2 * math.pi * 440 * i / rate)))
                          for i in range(int(dur * rate)))
        with wave.open(path, 'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
            w.writeframes(frames)


class SapiEngine:
    """Windows 內建語音（SAPI5）。這段沒有在 Windows 上測過，請先用 --selftest。"""
    name = 'sapi'

    def __init__(self, voice_hint, rate):
        import win32com.client
        self._w = win32com.client
        self.sp = win32com.client.Dispatch('SAPI.SpVoice')
        voices = self.sp.GetVoices()
        if voice_hint:
            for i in range(voices.Count):
                if voice_hint.lower() in voices.Item(i).GetDescription().lower():
                    self.sp.Voice = voices.Item(i)
                    break
            else:
                raise SystemExit('找不到名稱含「%s」的語音，請用 --list-voices 查看' % voice_hint)
        self.sp.Rate = rate
        self.voice = self.sp.Voice.GetDescription() + '|rate=%d' % rate

    @staticmethod
    def list_voices():
        import win32com.client
        v = win32com.client.Dispatch('SAPI.SpVoice').GetVoices()
        for i in range(v.Count):
            print(i, v.Item(i).GetDescription())

    def synth(self, text, path, xml=False):
        st = self._w.Dispatch('SAPI.SpFileStream')
        st.Format.Type = 22            # 22kHz 16bit 單聲道
        st.Open(path, 3, False)        # 3 = 建立並寫入
        self.sp.AudioOutputStream = st
        self.sp.Speak(text, 8 if xml else 16)  # 8 = 當 XML（含 <pron> 標記）；16 = 純文字
        st.Close()


TONES = 'ˊˇˋ˙ˉ'


def zhuyin_to_pron(zy):
    """單一音節的注音 → SAPI 發音標記。例如 ㄉㄟˇ → <pron sym="ㄉ ㄟ ˇ"/>
    （在 Hanhan 上試驗有效的寫法：每個注音符號、聲調符號都用空格分開。）"""
    zy = zy.strip()
    if not zy or ' ' in zy:
        raise ValueError('pron_zhuyin 只支援單一音節，例如 ㄉㄟˇ；多音節請直接寫 pron')
    return '<pron sym="%s"/>' % ' '.join(zy)


def parse_chapters(spec, total):
    if not spec:
        return list(range(1, total + 1))
    out = []
    for part in spec.split(','):
        if '-' in part:
            x, y = part.split('-')
            out += range(int(x), int(y) + 1)
        else:
            out.append(int(part))
    return [n for n in out if 1 <= n <= total]


def resolve(paragraph, variants, warned, glyph_speak=None):
    """把圖片占位符換成字。回傳 ('image', 檔名) 或 ('text', [(顯示句, 朗讀底稿句, {標記: pron XML}), ...])。"""
    m = IMG_RE.fullmatch(paragraph.strip())
    if m:
        return 'image', m.group(1)
    marks, toks = {}, {}

    def sub(mm):
        name = mm.group(1)
        v = variants.get(name)
        mk = chr(0xE100 + len(marks))
        pron = v and (v.get('pron') or (zhuyin_to_pron(v['pron_zhuyin']) if v.get('pron_zhuyin') else None))
        if pron:
            # 直接指定 SAPI 發音標記，例如 <pron sym="ㄉ ㄟ 3"/>；朗讀文字裡先放一個標記，最後再換成 XML
            disp = '[[IMG:%s]]' % name if v.get('kind') == 'glyph' else (v.get('char') or '□')
            tk = chr(0xE300 + len(toks))
            toks[tk] = pron
            marks[mk] = (disp, tk)
        elif v is not None and v.get('kind') == 'glyph':
            # 沒有標準 Unicode 的特殊字：顯示文字保留 [[IMG:檔名]]，由 APP 在句中以小圖顯示
            spk = v.get('speak') or (glyph_speak or {}).get(v.get('glyph'), '')
            marks[mk] = ('[[IMG:%s]]' % name, spk)
        elif v is None or v.get('kind') != 'char':
            marks[mk] = ('', '')
            if name not in warned:
                warned.add(name); print('  [警告] 圖片 %s 在 variants.json 沒有設定為文字，略過' % name)
        else:
            ch = v.get('char', '')
            if not ch and name not in warned:
                warned.add(name); print('  [警告] 圖片 %s 的字還沒填（variants.json），暫以 □ 顯示、不朗讀' % name)
            marks[mk] = (ch or '□', v['speak'] if 'speak' in v else ch)
        return mk

    text = IMG_RE.sub(sub, paragraph)

    def expand(s, idx):
        return ''.join(marks[c][idx] if c in marks else c for c in s)

    out = []
    for s in split_sentences(text):
        base = expand(s, 1)
        out.append((expand(s, 0), base, {t: x for t, x in toks.items() if t in base}))
    return 'text', out


def to_speech_xml(speech, toks):
    """有 pron 標記時，整句改成 XML（其他文字要跳脫），回傳 (文字, 是否為XML)。"""
    if not toks:
        return speech, False
    return ''.join(toks[c] if c in toks else escape(c) for c in speech), True


def read_wav(path):
    with wave.open(path, 'rb') as w:
        return w.getparams(), w.readframes(w.getnframes())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--scripture', default='scripture.json')
    ap.add_argument('--dict', default='voice_dict.json')
    ap.add_argument('--variants', default='variants.json')
    ap.add_argument('--out', default='audio')
    ap.add_argument('--chapters')
    ap.add_argument('--engine', choices=['sapi', 'fake'], default='sapi')
    ap.add_argument('--voice', help='語音名稱的一部分，例如 Hanhan')
    ap.add_argument('--rate', type=int, default=0, help='語速 -10~10')
    ap.add_argument('--list-voices', action='store_true')
    ap.add_argument('--glyph-test', action='store_true', help='只錄「含特殊字（圖片字）」的句子，方便試聽')
    ap.add_argument('--selftest', action='store_true', help='只錄一句話並顯示長度')
    a = ap.parse_args()

    if a.list_voices:
        SapiEngine.list_voices(); return
    eng = FakeEngine() if a.engine == 'fake' else SapiEngine(a.voice, a.rate)
    os.makedirs(os.path.join(a.out, 'cache'), exist_ok=True)

    if a.selftest:
        sd0 = load_dict(a.dict)
        text = '長老與道長談般若。'
        for tag, t in (('raw', text), ('dict', sd0.convert(text))):
            p = os.path.join(a.out, 'selftest_%s.wav' % tag)
            eng.synth(t, p)
            params, fr = read_wav(p)
            print('%s：朗讀文字「%s」→ %s（%.2f 秒）' % (tag, t, p, params.nframes / params.framerate))
        print('語音：%s；格式 %s。raw 是沒套字表的原文，dict 是套用字表後的結果，請兩個都聽聽看。' % (eng.voice, params[:3]))
        return

    data = load_scripture(a.scripture)['chapters']
    sd = load_dict(a.dict)
    raw_variants = load_json(a.variants)
    glyph_speak = raw_variants.get('_glyph_speak', {})
    variants = {k: v for k, v in raw_variants.items() if not k.startswith('_')}
    if a.glyph_test:
        lines, n = [], 0
        for ch in data:
            for p in ch['paragraphs']:
                kind, payload = resolve(p, variants, set(), glyph_speak)
                if kind != 'text':
                    continue
                orig = split_sentences(p)  # 和 resolve 的切句位置一致，用來判斷哪一句含圖片
                for k, (disp, base, toks) in enumerate(payload):
                    if k < len(orig) and '[[IMG:' in orig[k]:
                        n += 1
                        speech, is_xml = to_speech_xml(sd.convert(base), toks)
                        eng.synth(speech, os.path.join(a.out, 'glyph_%02d.wav' % n), xml=is_xml)
                        lines.append('%02d  %s\n    顯示：%s\n    朗讀：%s' % (n, ch['title'], disp, speech))
        with open(os.path.join(a.out, 'glyph_test.txt'), 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines))
        print('已錄 %d 句到 %s（對照 glyph_test.txt 試聽）' % (n, a.out))
        return
    has_ffmpeg = shutil.which('ffmpeg') is not None
    warned, index, fmt = set(), [], None

    for order in parse_chapters(a.chapters, len(data)):
        ch = data[order - 1]
        fid = 'ch%03d' % ch['id']
        print('[%d] %s' % (order, ch['title']))
        chunks, blocks, t = [], [], 0.0

        def add_audio(frames, params):
            nonlocal fmt, t
            fmt = fmt or params
            if params[:3] != fmt[:3]:
                raise SystemExit('各句音訊格式不一致：%s vs %s' % (params[:3], fmt[:3]))
            chunks.append(frames)
            t += len(frames) / (params.sampwidth * params.nchannels * params.framerate)

        def silence(sec):
            nonlocal t
            if fmt is None:
                return
            chunks.append(bytes(int(sec * fmt.framerate) * fmt.sampwidth * fmt.nchannels))
            t += sec

        # 章名先唸
        todo = [('text', [(ch['title'], ch['title'], {})])] + [resolve(p, variants, warned, glyph_speak) for p in ch['paragraphs']]
        for kind, payload in todo:
            if kind == 'image':
                v = variants.get(payload, {})
                blocks.append({'type': 'image', 'file': payload, 'note': v.get('note', '')})
                continue
            sents = []
            for disp, base, toks in payload:
                speech, is_xml = to_speech_xml(sd.convert(base), toks)
                if not speech.strip():
                    sents.append({'text': disp, 'start': round(t, 3), 'end': round(t, 3)}); continue
                key = hashlib.sha1(('%s|%s|%d|%s' % (eng.name, eng.voice, is_xml, speech)).encode('utf-8')).hexdigest()
                wp = os.path.join(a.out, 'cache', key + '.wav')
                if not os.path.exists(wp):
                    eng.synth(speech, wp, xml=is_xml)
                params, frames = read_wav(wp)
                start = t
                add_audio(frames, params)
                sents.append({'text': disp, 'speech': speech if speech != disp else None,
                              'start': round(start, 3), 'end': round(t, 3)})
                silence(SENT_GAP)
            silence(PARA_GAP - SENT_GAP)
            blocks.append({'type': 'text', 'sentences': sents})

        wav_path = os.path.join(a.out, fid + '.wav')
        with wave.open(wav_path, 'wb') as w:
            w.setparams(fmt); w.writeframes(b''.join(chunks))
        audio = fid + '.wav'
        if has_ffmpeg:
            subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', wav_path, '-codec:a', 'libmp3lame',
                            '-q:a', '5', os.path.join(a.out, fid + '.mp3')], check=True)
            audio = fid + '.mp3'
        meta = {'order': order, 'id': ch['id'], 'title': ch['title'], 'audio': audio,
                'duration': round(t, 3), 'engine': eng.name, 'voice': eng.voice, 'blocks': blocks}
        with open(os.path.join(a.out, fid + '.json'), 'w', encoding='utf-8') as f:
            json.dump(meta, f, ensure_ascii=False, indent=1)
        index.append({k: meta[k] for k in ('order', 'id', 'title', 'audio', 'duration')})

    with open(os.path.join(a.out, 'index.json'), 'w', encoding='utf-8') as f:
        json.dump(index, f, ensure_ascii=False, indent=1)
    print('完成：%d 章，輸出在 %s' % (len(index), a.out))


if __name__ == '__main__':
    main()
