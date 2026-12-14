#!/usr/bin/env python3
"""試驗：在你的語音上，哪一種「直接指定讀音」的寫法有效。

用法：python try_pron.py --voice Hanhan --out pron_test
會錄好幾個檔案，每個檔案用不同寫法讀「有愚婦興［得］，言多語失三寸舌。」，目標是把「得」讀成 ㄉㄟˇ。
錄完請打開 pron_test 資料夾，依序聽，告訴我哪幾個編號唸成 ㄉㄟˇ（有些寫法語音可能完全不認得，會唸出怪聲或直接略過）。
"""
import argparse
import os

from record_windows import FakeEngine, SapiEngine

PRE, POST = '有愚婦興', '，言多語失三寸舌。'
VARIANTS = [
    ('plain', '一般寫法（對照用）', '得'),
    ('pron_zhuyin_space', 'pron 注音（分開）', '<pron sym="ㄉ ㄟ 3"/>'),
    ('pron_zhuyin_join', 'pron 注音（連寫）', '<pron sym="ㄉㄟ 3"/>'),
    ('pron_zhuyin_mark', 'pron 注音（用聲調符號）', '<pron sym="ㄉ ㄟ ˇ"/>'),
    ('pron_pinyin_space', 'pron 拼音（分開）', '<pron sym="d ei 3"/>'),
    ('pron_pinyin_join', 'pron 拼音（連寫）', '<pron sym="dei3"/>'),
    ('phoneme_ipa', 'phoneme IPA', '<phoneme alphabet="ipa" ph="tei˨˩˦">得</phoneme>'),
    ('phoneme_ups', 'phoneme UPS', '<phoneme alphabet="ups" ph="tei˨˩˦">得</phoneme>'),
    ('phoneme_sapi', 'phoneme SAPI 注音', '<phoneme alphabet="sapi" ph="ㄉ ㄟ 3">得</phoneme>'),
    ('other_char', '改用「嘚」', '嘚'),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--voice')
    ap.add_argument('--rate', type=int, default=0)
    ap.add_argument('--engine', choices=['sapi', 'fake'], default='sapi')
    ap.add_argument('--out', default='pron_test')
    a = ap.parse_args()
    eng = FakeEngine() if a.engine == 'fake' else SapiEngine(a.voice, a.rate)
    os.makedirs(a.out, exist_ok=True)
    lines = []
    for i, (key, label, frag) in enumerate(VARIANTS, 1):
        path = os.path.join(a.out, '%02d_%s.wav' % (i, key))
        try:
            eng.synth(PRE + frag + POST, path, xml=True)
            lines.append('%02d  %s    寫法：%s' % (i, label, frag))
        except Exception as e:  # noqa: BLE001  語音不接受這種寫法時會丟錯誤
            lines.append('%02d  %s    【這種寫法出錯：%s】' % (i, label, str(e)[:60]))
    with open(os.path.join(a.out, 'index.txt'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))
    print('\n'.join(lines))
    print('\n已存到 %s。請依編號試聽，告訴我哪幾個把「得」唸成 ㄉㄟˇ。' % a.out)


if __name__ == '__main__':
    main()
