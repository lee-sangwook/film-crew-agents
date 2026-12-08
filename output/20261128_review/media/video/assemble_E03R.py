"""3화 리메이크 편집 (E03R). assemble_E02R.py 구조를 따른다 (2패스 렌더, crop/still/pre).
PD 결정(31_3화리메이크_견적.md): 2화 c14 끝 프레임 0.6초 브리지 → 301 새벽 → 302 낮 → 305 복도·엘리베이터 → 307 비상등.
카운터 D-89는 c11(암전)에서 꺼지고 끝까지 안 나옴. c14 마지막 1초 조명 복귀는 후반 램프. 화면 글자는 후반 합성, 빨강은 커서만.
실행: python3 media/video/assemble_E03R.py [이름]  → media/video/rough/<이름>.mp4 (+ _edl.json)"""
import os, sys, json, subprocess
sys.path.insert(0, os.path.dirname(__file__))
import assemble_v06 as A
from assemble_E02R import precrop, prefilter, still_push

R = A.R; V = A.V; S = A.S
M = R + '/music/remake'
IMG = R + '/images/remake'
rm = lambda n: f'{V}/remake/E03R_{n}.mp4'
v5 = lambda n: f'{V}/v05/{n}.mp4'
AMBER = 'colorbalance=rs=0.10:gs=0.02:bs=-0.10:rm=0.08:bm=-0.08,eq=brightness=-0.06:saturation=0.9'   # 비상등 호박색 통일
DAY = 'colorbalance=rs=-0.02:bs=0.03,eq=saturation=0.92'                                             # 재사용 낮 컷 톤
DAWN_DN = 'eq=brightness=-0.04'
DAWN_UP = 'eq=brightness=0.04:saturation=1.03'
DAWN_C03 = 'colorbalance=rs=-0.05:bs=0.05:rm=-0.03:bm=0.03,eq=brightness=-0.02'   # c03 피부 온기는 남기고 배경 색온도만 새벽 톤에
DAY_DN = 'eq=brightness=-0.05'
DAY_COOL = 'colorbalance=rs=-0.03:bs=0.03:rm=-0.02:bm=0.02'   # v2: Nora 낮 컷 색온도를 펜 인서트·Eli 컷에 맞춤
AMBER2 = 'colorbalance=rs=0.15:gs=0.03:bs=-0.15:rm=0.10:bm=-0.10,eq=brightness=-0.04:saturation=0.9'
AMBER_C13 = 'colorbalance=rs=0.04:bs=-0.02:rm=0.02,eq=brightness=-0.13:saturation=0.78'
LIGHT_BACK = ("eq=eval=frame:brightness='min(max(t-5.2,0),1)*0.10':saturation='1-min(max(t-5.2,0),1)*0.30',"
              "colorbalance=bs=0.0")                                                                 # c14 마지막 1초 형광등 복귀

PLAN = [
 # A. 301 새벽 — 2화 c14에서 이어짐
 ('BR',   None,        dict(still=f'{IMG}/E03R_bridge_E02c14_end.png', dur=0.6, push=0.0)),
 ('c01a', rm('c01a'),  dict(ss=0.0, dur=2.4, pre=DAWN_DN, sub=["It's a joke. New guy.\nCompany man."])),
 ('c02a', rm('c02'),   dict(ss=0.4, dur=1.4, pre=DAWN_UP, sub=['At four a.m.?'])),
 ('c01r', rm('c01a'),  dict(ss=2.5, dur=0.8, pre=DAWN_DN)),                  # v2: 점프컷 방지 — Eli 리액션
 ('c02b', rm('c02'),   dict(ss=4.6, dur=1.3, pre=DAWN_UP, crop=(0.78, 0.78, 0.12, 0.08), sub=['IT fixed it?'])),   # v2: 펀치인
 ('c01b', rm('c01a'),  dict(ss=4.15, dur=1.5, pre=DAWN_DN, sub=['Must have. Lucky.'])),
 ('c03',  rm('c03'),   dict(ss=0.9, dur=4.1, hold=2.0, pre=DAWN_C03, sub=['Go home, Eli.'],
                            txt=[('memo', 'Note — Warmth: +1 (unexpected)', -2.0, -0.01)])),
 # B. 302 낮 — 펜·전화
 ('c04a', rm('c04a'),  dict(ss=0.3, dur=1.7, pre=DAY_DN, txt=[('clock', '9:14 AM', 0.0, 1.4)])),
 ('c04n', rm('c04n'),  dict(ss=2.6, dur=1.4, pre=DAY_COOL, sub=['Nice pen.'])),
 ('c04e', v5('E03_c04'), dict(ss=4.2, dur=1.7, pre=DAY + ',hflip', sub=['Found it. In the lobby.'])),
 ('c05',  rm('c05'),   dict(ss=2.0, dur=1.0, sfx=[('sfx_pen_scratch', 0.1, -8)])),
 ('C1a',  rm('C1a'),   dict(ss=0.2, dur=5.6, pre=DAY_COOL, sub=['Did anyone restore the\nHalcyon archive last night?', '...No ticket on our end.'])),
 ('C1b',  rm('C1b'),   dict(ss=0.0, dur=2.6, pre=DAY_DN)),
 ('c06',  f'{V}/E03_c06.mp4', dict(dur=2.0, speed=1.3, pre=DAY_DN + ',eq=brightness=-0.03', crop=(0.72, 0.72, 0.0, 0.14), sfx=[('sfx_office_applause', 0, -8)],
                                   txt=[('caption', 'Deal signed', 0.2, -0.05)])),
 ('c07',  f'{V}/E03_c07.mp4', dict(dur=2.0, speed=1.3)),
 ('C2',   v5('N_E03_C2'), dict(ss=1.15, dur=7.9, crop=(0.86, 0.86, 0.10, 0.08),
                               sub=['So. Four a.m., huh?\nNora never stays for anyone.', 'She stayed for the deck.', 'Sure she did.'])),
 # C. 305 복도 → 엘리베이터 앞
 ('c08',  rm('c08'),   dict(ss=0.2, dur=5.4, crop=(0.84, 0.84, 0.0, 0.10), sub=["When you don't know, ask me.", 'Not IT. Me.'],
                            txt=[('memo', 'Note — Leadership 9/10 · Team Trust 9/10', -1.6, -0.01)])),
 ('c09a', rm('c09a'),  dict(ss=0.2, dur=1.3, sub=['Yes, boss.'])),
 ('c09b', rm('c09b'),  dict(ss=0.3, dur=1.6, sub=['Nora.'])),
 ('C3',   rm('C3_r2'), dict(ss=0.4, dur=4.8, pre=DAY_DN, sub=['You took the stairs this morning.', 'You were in the elevator.'])),
 # D. 306~307 엘리베이터
 ('c10',  rm('c10'),   dict(ss=0.4, dur=3.2)),
 ('BLK',  None,        dict(still=f'{IMG}/E03R_black.png', dur=0.5, push=0.0, sfx=[('sfx_elevator_blackout', 0.0, -4)])),   # v2: 암전 컷
 ('c11',  rm('c11_r1'), dict(ss=0.3, dur=2.4, pre=AMBER)),
 ('c12a', rm('c12a'),  dict(ss=0.8, dur=2.0, pre=AMBER, crop=(0.76, 0.76, 0.24, 0.06),
                            sub=['Tell me one thing\nyou hate about this company.'])),
 ('c12b', rm('c12b'),  dict(ss=1.3, dur=2.2, pre=AMBER2, sub=['...Elevators.'])),
 ('c13',  f'{V}/mm_E03_c13.mp4', dict(dur=1.9, pre=AMBER_C13, crop=(0.74, 0.74, 0.0, 0.26))),
 ('c14',  rm('c14'),   dict(ss=1.6, dur=4.6, hold=3.0, pre=LIGHT_BACK, sub=["Don't tell anyone.", 'About any of it.'])),
]


def build(name):
    os.makedirs(A.T, exist_ok=True)
    parts = []; starts = []; t = 0; vf = []; sfx = []; subs = []; txt = []
    for i, (cid, src, o) in enumerate(PLAN):
        o = dict(o); meta = {k: o.pop(k) for k in ['sub', 'sfx', 'txt', 'subs_at'] if k in o}
        if 'still' in o:
            src = still_push(o.pop('still'), o['dur'], i, o.pop('push', 0.06)); o.pop('dur')
        if 'pre' in o: src = prefilter(src, o.pop('pre'), i)
        if 'crop' in o: src = precrop(src, o.pop('crop'), i)
        if 'dur' in o: o['dur_'] = o.pop('dur')
        out = A.seg(i, src, **o); d = A.dur(out); parts.append(out)
        hold = o.get('hold', 0)
        if meta.get('sub'):
            iv = A.voiced(out, d - hold) if A.has_audio(src) else []
            for l, a, b in A.place_subs(meta['sub'], iv, d - hold): subs.append((l, t + a, t + b))
        for l, a, b in meta.get('subs_at', []): subs.append((l, t + a, t + b))
        for nm, off, db in meta.get('sfx', []):
            sfx.append((nm if nm.startswith('/') else f'{S}/{nm}.mp3', t + (off if off >= 0 else d + off), db, None, True, True))
        for k, text, a, b in meta.get('txt', []):
            txt.append((k, text, t + (a if a >= 0 else d + a), t + (b if b > 0 else d + b)))
        starts.append((t, d, cid, os.path.basename(src))); t += d
    total = t
    subs.sort(key=lambda x: x[1])
    for k in range(len(subs) - 1):
        if subs[k][2] > subs[k + 1][1] - 0.02: subs[k] = (subs[k][0], subs[k][1], subs[k + 1][1] - 0.02)
    st = {c: (a, d) for a, d, c, _ in starts}
    end = lambda c: st[c][0] + st[c][1]
    # ---- 음악 (경로, 시작, dB, 길이, 페이드인, 페이드아웃) — 시작은 룸톤만, 대사 구간 낮게
    music = [
        (f'{M}/E03R_M1.mp3', st['c04n'][0], -21, end('C1b') - st['c04n'][0], True, True),         # 펜·IT 거짓말 — 낮은 펄스
        (f'{M}/E03R_M3.mp3', st['c11'][0], -17, st['c14'][0] + 1.0 - st['c11'][0], True, True),   # 정전 — c14 대사 전에 빠짐
        (f'{M}/E03R_M3_tail.mp3', end('c14') - 3.5, -13, 3.5, True, True),                       # 마지막 홀드
    ]
    # ---- 룸톤: 새벽 사무실 한 줄(브리지~c03), 낮 구간은 클립 원음, 엘리베이터 저음 한 줄
    sfx.append((f'{S}/amb_office_night.mp3', 0, 2, end('c03'), True, True))
    sfx.append((f'{S}/amb_office_night.mp3', st['c06'][0], -6, end('c07') - st['c06'][0] + 0.3, True, True))   # v3: c07 원음 없음 — 무음 구간 메움
    sfx.append((f'{S}/amb_office_night.mp3', st['c11'][0], -2, total - st['c11'][0], True, True))
    # ---- 이어 붙이기
    lst = f'{A.T}/{name}.txt'
    open(lst, 'w').write(''.join(f"file '{p}'\n" for p in parts))
    cat = f'{A.T}/{name}_cat.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', cat], check=True)
    # ---- 화면 위 요소
    for l, a, b in subs:
        for k, line in enumerate((l if '\n' in l else A.wrap(l)).split('\n')):
            vf.append(A.dt(line, a, b, A.SANS, 52, '(w-text_w)/2', f'h*0.70+{k*70}', border=4))
    for k, text, a, b in txt:
        if k == 'memo': vf += A.typewriter(text, a, b, 40, 80, 'h*0.82', cps=24)
        elif k == 'caption': vf.append(A.dt(text, a, b, A.SANS, 58, '(w-text_w)/2', 'h*0.16', border=4))
        elif k == 'clock': vf.append(A.dt(text, a, b, A.MONO, 40, 'w-text_w-60', 'h*0.62', color='white@0.9', box='black@0.45'))
    vf.append(A.dt('D-89', 0, st['BLK'][0], A.MONOB, 40, 'w-text_w-56', 150, color='white@0.92', border=2))
    # ---- 소리 (2패스)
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
    fcp = f'{A.T}/{name}_fc.txt'; open(fcp, 'w').write(';\n'.join(fc))
    wav = f'{A.T}/{name}_mix.wav'
    r = A.run(['ffmpeg', '-v', 'error', '-y'] + inputs + ['-filter_complex_script', fcp, '-map', '[aout]', '-ar', '48000', wav])
    if r.returncode: print(r.stderr[-3000:]); sys.exit(1)
    vfp = f'{A.T}/{name}_vf.txt'; open(vfp, 'w').write('[0:v]' + ','.join(vf) + '[vout]')
    out = f'{V}/rough/{name}.mp4'
    r = A.run(['ffmpeg', '-v', 'error', '-y', '-i', cat, '-i', wav, '-filter_complex_script', vfp, '-map', '[vout]', '-map', '1:a',
               '-c:v', 'libx264', '-preset', 'medium', '-crf', '19', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k',
               '-ar', '48000', '-shortest', '-movflags', '+faststart', out])
    if r.returncode: print(r.stderr[-3000:]); sys.exit(1)
    json.dump({'timeline': starts, 'subs': subs, 'music': [m[:4] for m in music], 'sfx': [s[:4] for s in sfx]},
              open(f'{V}/rough/{name}_edl.json', 'w'), indent=1, ensure_ascii=False)
    print(name, round(A.dur(out), 2), 'cuts', len(starts), 'ASL', round(total / len(starts), 2), 'subs', len(subs))
    for a, d, c, _ in starts: print(f'  {a:6.2f} {d:5.2f} {c}')
    for f in ([] if os.environ.get('KEEP') else os.listdir(A.T)):
        if f.endswith(('.mp4', '.txt', '.wav')): os.remove(f'{A.T}/{f}')


if __name__ == '__main__':
    build(sys.argv[1] if len(sys.argv) > 1 else 'E03R_v1')
