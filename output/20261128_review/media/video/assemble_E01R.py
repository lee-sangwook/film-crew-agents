"""1화 리메이크 편집 (E01R). assemble_v06.py의 구간·자막·타자 카드 함수를 그대로 쓰고,
플래시 전환(들어갈 때 화이트 2프레임, 나올 때 블랙 2프레임)과 리메이크 음악 3큐 배치를 더한다.
실행: python3 media/video/assemble_E01R.py  → media/video/rough/E01R_v1.mp4 (+ _edl.json)"""
import os, sys, json, subprocess
sys.path.insert(0, os.path.dirname(__file__))
import assemble_v06 as A

R = A.R; V = A.V; S = A.S
M = R + '/music/remake'
rm = lambda n: f'{V}/remake/E01R_{n}.mp4'
v5 = lambda n: f'{V}/v05/{n}.mp4'
FR = 1 / 24

CARD1 = "D-90\nSUBJECT: NORA WHITFIELD\nREVIEWER: "
CARD2 = "SUBJECT: NORA WHITFIELD\nD-90\nCONFLICT OF INTEREST: [REDACTED]"
WH = ('sfx_flash_whoosh', 0, -8)

PLAN = [
 # A. 0~ 호텔의 아침 (훅)
 ('c01',  rm('c01'),  dict(dur=3.0, sfx=[('sfx_alarm', 0.2, -10)], txt=[('card', CARD1, 0.4, -0.02)])),
 ('c02',  rm('c02'),  dict(ss=0.3, sub=['No names. That was the deal.'])),
 ('c02b', rm('c02b'), dict(ss=0.9, dur=2.6, sub=['I never agreed to that.'])),
 ('c03',  v5('E01_c03'), dict(ss=2.4, dur=3.4, sub=["Big day. Don't text."])),
 ('f1',   rm('f1'),   dict(ss=0.6, dur=1.2, flash=True, sfx=[WH])),
 ('c04',  f'{V}/mm_test_E01_c04.mp4', dict(dur=2.4, speed=1.2, amb=-30, sfx=[('sfx_pen_click', 0.9, -10)])),
 # B. 로비
 ('A1',   v5('N_E01_A1'), dict(ss=3.6, dur=4.3, sub=['Eli Warren. Junior analyst. Nobody.'])),
 ('c05',  v5('E01_c05'),  dict(ss=1.3, dur=5.6, sub=['Ninety days, Mr. Ashcombe.', 'Eli. Just Eli.'])),
 ('c06',  rm('c06'),  dict(ss=1.1, dur=2.9, hold=1.0, amb=-30, sub=['Badge. Upside down.'])),
 ('f2',   rm('f2'),   dict(dur=1.2, flash=True, amb=-32, sfx=[WH])),
 ('c07',  rm('c07'),  dict(dur=4.0, sub=['...You.'])),
 ('c07b', rm('c07b'), dict(ss=1.0, sub=["Ma'am."])),
 # C. 14층과 권력
 ('c08',  rm('c08'),  dict(sub=['Everyone, Eli. Eli, everyone.', 'Try not to break anything.'])),
 ('A2',   rm('A2'),   dict(dur=5.6, sub=["New guy's cute.", "New guy's staring at Nora.", 'Everybody stares at Nora.'])),
 ('c09',  rm('c09'),  dict(ss=0.3, dur=3.6, amb=-26)),
 ('c10',  rm('c10'),  dict(sub=['Ninety days, Nora. One VP seat.', 'Bring me numbers, or bring me your resignation.'])),
 ('c11',  rm('c11'),  dict(dur=3.6, amb=-26)),
 # D. 사적 불안과 거짓말
 ('A3',   rm('A3'),   dict(ss=0.5, sub=['One night. Ninety days. Fine.'])),
 ('c12',  rm('c12'),  dict(dur=3.8, sub=['Last night never happened. Understood?'])),
 ('f3',   rm('f3'),   dict(ss=0.6, dur=1.2, flash=True, sfx=[WH])),
 ('c12b', rm('c12b'), dict()),
 ('c13',  f'{V}/mm_E01_c13.mp4', dict(dur=4.4, speed=1.2, sfx=[('sfx_phone_vibrate', 0.3, -6)],
                                    txt=[('phone', 'H.A.: Ninety days.\nReport on subject.', 0.6, -0.05)])),
 # E. 클리프행어 + H 카드
 ('c14',  rm('c14'),  dict(hold=3.0, amb=-32, sub=["...Of course it's her."], txt=[('card', CARD2, -3, -0.01)])),
]


def build(name):
    parts = []; starts = []; t = 0; vf = []; sfx = []; subs = []; txt = []; flashes = []
    for i, (cid, src, o) in enumerate(PLAN):
        o = dict(o); meta = {k: o.pop(k) for k in ['sub', 'sfx', 'txt', 'amb', 'flash'] if k in o}
        if 'dur' in o: o['dur_'] = o.pop('dur')
        out = A.seg(i, src, **o); d = A.dur(out); parts.append(out)
        hold = o.get('hold', 0)
        if meta.get('sub'):
            iv = A.voiced(out, d - hold) if A.has_audio(src) else []
            for l, a, b in A.place_subs(meta['sub'], iv, d - hold): subs.append((l, t + a, t + b))
        for s in meta.get('sfx', []):
            nm, off, db = s
            sfx.append((f'{S}/{nm}.mp3', t + (off if off >= 0 else d + off), db, None, True, True))
        for k, text, a, b in meta.get('txt', []):
            txt.append((k, text, t + (a if a >= 0 else d + a), t + (b if b > 0 else d + b)))
        if meta.get('amb'): sfx.append((f'{S}/amb_office_night.mp3', t, meta['amb'], d, True, True))
        if meta.get('flash'): flashes.append((t, t + d))
        starts.append((t, d, cid, os.path.basename(src))); t += d
    total = t
    st = {c: (a, d) for a, d, c, _ in starts}
    # ---- 음악 (경로, 시작, dB, 길이, 페이드인, 페이드아웃)
    m2a = st['c09'][0]; m2b = st['c11'][0] + st['c11'][1]
    m3a = st['c13'][0]; hcard = st['c14'][0] + st['c14'][1] - 3.0
    music = [
        (f'{M}/E01R_M1.mp3', 0.0, -9, st['c01'][1], False, False),        # c02 컷에서 끊음
        (f'{M}/E01R_M2.mp3', m2a, -17, m2b - m2a, True, True),             # 대사 아래
        (f'{M}/E01R_M3.mp3', m3a, -11, hcard - 0.8 - m3a, True, False),    # H 0.8초 전 끊고 무음
    ]
    # ---- 이어 붙이기
    lst = f'{A.T}/{name}.txt'
    open(lst, 'w').write(''.join(f"file '{p}'\n" for p in parts))
    cat = f'{A.T}/{name}_cat.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', cat], check=True)
    # ---- 화면 위 요소
    for l, a, b in subs:
        for k, line in enumerate(A.wrap(l).split('\n')):
            vf.append(A.dt(line, a, b, A.SANS, 52, '(w-text_w)/2', f'h*0.70+{k*70}', border=4))
    for k, text, a, b in txt:
        if k == 'card': vf += A.typewriter(text, a, b, 46, 90, 'h*0.40', font=A.MONOB, cps=26, box='black@0.62')
        elif k == 'phone': vf += A.typewriter(text, a, b, 40, 80, 'h*0.30', cps=20, box='0x101418@0.80')
    vf.append(A.dt('D-90', st['c05'][0], total, A.MONOB, 40, 'w-text_w-56', 150, color='white@0.92', border=2))
    for a, b in flashes:
        vf.append(f"drawbox=x=0:y=0:w=iw:h=ih:color=0xFFF4E6@1:t=fill:enable='between(t,{a:.3f},{a+2*FR-0.001:.3f})'")
        vf.append(f"drawbox=x=0:y=0:w=iw:h=ih:color=black@1:t=fill:enable='between(t,{b-2*FR:.3f},{b-0.001:.3f})'")
    # ---- 소리
    inputs = ['-i', cat]; fc = []; labs = ['[0:a]']
    for j, (f, at, db, ln, fin, fout) in enumerate(sfx + music):
        inputs += (['-stream_loop', '-1', '-i', f] if ln else ['-i', f])
        idx = j + 1; ms = int(at * 1000)
        ch = f"[{idx}:a]aresample=48000,aformat=channel_layouts=stereo"
        if ln:
            ch += f",atrim=0:{ln:.3f}"
            if fin: ch += ",afade=t=in:d=0.5"
            ch += f",afade=t=out:st={max(ln-(0.8 if fout else 0.06),0):.3f}:d={0.8 if fout else 0.06}"
        ch += f",volume={db}dB,adelay={ms}|{ms}[s{idx}]"
        fc.append(ch); labs.append(f'[s{idx}]')
    fc.append(''.join(labs) + f"amix=inputs={len(labs)}:normalize=0:duration=first,loudnorm=I=-16:TP=-1.5:LRA=11[aout]")
    fc.append('[0:v]' + ','.join(vf) + '[vout]')
    fcp = f'{A.T}/{name}_fc.txt'; open(fcp, 'w').write(';\n'.join(fc))
    out = f'{V}/rough/{name}.mp4'
    r = A.run(['ffmpeg', '-v', 'error', '-y'] + inputs + ['-filter_complex_script', fcp, '-map', '[vout]', '-map', '[aout]',
               '-c:v', 'libx264', '-preset', 'medium', '-crf', '19', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k',
               '-ar', '48000', '-movflags', '+faststart', out])
    if r.returncode: print(r.stderr[-3000:]); sys.exit(1)
    json.dump({'timeline': starts, 'subs': subs, 'music': [m[:4] for m in music], 'sfx': [s[:4] for s in sfx]},
              open(f'{V}/rough/{name}_edl.json', 'w'), indent=1, ensure_ascii=False)
    print(name, round(A.dur(out), 2), 'cuts', len(starts), 'ASL', round(total / len(starts), 2), 'subs', len(subs))
    for a, d, c, _ in starts: print(f'  {a:6.2f} {d:5.2f} {c}')
    for f in os.listdir(A.T):
        if f.endswith(('.mp4', '.txt')): os.remove(f'{A.T}/{f}')


if __name__ == '__main__':
    build(sys.argv[1] if len(sys.argv) > 1 else 'E01R_v1')
