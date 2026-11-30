import subprocess,sys,os,re,json
R='/home/user/film-crew-agents/output/20261128_review/media'
V=R+'/video'; S=R+'/sfx'
T='/tmp/claude-0/-home-user-film-crew-agents/c5010245-e847-5a0b-ba35-01b12e12ffb6/scratchpad/asm6'
os.makedirs(T,exist_ok=True)
VF="scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=24,setsar=1"
SANS='/usr/share/fonts/opentype/inter/Inter-SemiBold.otf'
MONO='/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf'
MONOB='/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf'
def run(a): return subprocess.run(a,capture_output=True,text=True)
def dur(f): return float(run(['ffprobe','-v','error','-show_entries','format=duration','-of','csv=p=0',f]).stdout.strip())
def has_audio(f): return 'audio' in run(['ffprobe','-v','error','-show_entries','stream=codec_type','-of','csv=p=0',f]).stdout

def seg(i,src,ss=0,dur_=None,speed=1.0,hold=0):
  out=f'{T}/{i:03d}.mp4'
  vf=VF+(f",setpts=PTS/{speed}" if speed!=1 else "")
  if hold: vf+=f",tpad=stop_mode=clone:stop_duration={hold}"
  a=['ffmpeg','-v','error','-y']
  if ss: a+=['-ss',str(ss)]
  if dur_: a+=['-t',str(dur_*speed)]
  a+=['-i',src]
  if has_audio(src) and speed==1:
    af="aresample=48000,aformat=channel_layouts=stereo"+(f",apad=pad_dur={hold}" if hold else "")
    a+=['-vf',vf,'-af',af]
  else:
    a+=['-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-vf',vf,'-map','0:v','-map','1:a','-shortest']
  a+=['-c:v','libx264','-preset','veryfast','-crf','18','-c:a','aac','-b:a','192k',out]
  subprocess.run(a,check=True)
  return out

def voiced(f,limit):
  """non-silent intervals in the segment's audio (dialogue timing for subtitles)"""
  e=run(['ffmpeg','-i',f,'-af','highpass=f=200,lowpass=f=3500,silencedetect=noise=-32dB:d=0.3','-f','null','-']).stderr
  st=[float(x) for x in re.findall(r'silence_start: ([\d.]+)',e)]
  en=[float(x) for x in re.findall(r'silence_end: ([\d.]+)',e)]
  iv=[];cur=0.0
  for s,t in zip(st,en+[None]*(len(st)-len(en))):
    if s-cur>0.25: iv.append([cur,s])
    cur=t if t is not None else limit
  if limit-cur>0.25: iv.append([cur,limit])
  return [[a,min(b,limit)] for a,b in iv if a<limit]

def place_subs(lines,iv,d):
  if not lines: return []
  if not iv: iv=[[0.3,d-0.3]]
  if len(iv)==len(lines): spans=iv
  else:
    a,b=iv[0][0],iv[-1][1]
    if b-a<0.8*len(lines): a,b=0.2,d-0.2
    w=[len(l)+6 for l in lines]; tot=sum(w); spans=[];x=a
    for k in w: spans.append([x,x+(b-a)*k/tot]); x+=(b-a)*k/tot
  out=[]
  for l,(a,b) in zip(lines,spans):
    b=max(b+0.25,a+1.0)
    out.append((l,a,min(b,d)))
  # no overlaps
  for k in range(len(out)-1):
    if out[k][2]>out[k+1][1]: out[k]=(out[k][0],out[k][1],out[k+1][1]-0.02)
  return out

def wrap(s,n=26):
  w=s.split(' ');lines=[''];
  for x in w:
    if len(lines[-1])+len(x)+1>n and lines[-1]: lines.append(x)
    else: lines[-1]=(lines[-1]+' '+x).strip()
  return '\n'.join(lines)

TXT=[0]
def tf(text):
  TXT[0]+=1; p=f'{T}/t{TXT[0]:03d}.txt'; open(p,'w').write(text); return p

def dt(text,t0,t1,font,size,x,y,color='white',border=0,box=None,extra=''):
  s=f"drawtext=fontfile={font}:textfile={tf(text)}:fontsize={size}:fontcolor={color}:x={x}:y={y}:line_spacing=14"
  if border: s+=f":borderw={border}:bordercolor=black@0.85"
  if box: s+=f":box=1:boxcolor={box}:boxborderw=28"
  s+=f":enable='between(t,{t0:.3f},{t1:.3f})'"+extra
  return s

def typewriter(text,t0,t1,size,x,y,font=MONO,cps=22,box='black@0.55'):
  """typed monospace text with a red block cursor (red only on the cursor)"""
  f=[];n=len(text);cw=0.602*size
  lines=text.split('\n')
  for k in range(1,n+1):
    a=t0+(k-1)/cps; b=t0+k/cps if k<n else t1
    if a>=t1: break
    f.append(dt(text[:k],a,min(b,t1),font,size,x,y,box=box))
  # cursor position after last char typed
  typed_end=t0+n/cps
  last=lines[-1]; ln=len(lines)-1
  cx=f"{x}+{len(last)*cw:.0f}"; cy=f"{y.replace('h*','ih*') if isinstance(y,str) else y}+{ln*(size*1.18+14):.0f}"
  f.append(f"drawbox=x={cx}:y={cy}:w={cw*0.9:.0f}:h={size*1.1:.0f}:color=red@0.95:t=fill:enable='between(t,{typed_end:.3f},{t1:.3f})*lt(mod(t,1),0.55)'")
  return f

def build(name,plan,extra):
  parts=[];starts=[];t=0;vf=[];sfx=[];subs=[]
  for i,p in enumerate(plan):
    src,o=(p if isinstance(p,tuple) else (p,{}))
    o=dict(o); meta={k:o.pop(k) for k in ['sub','sfx','txt','amb'] if k in o}
    if 'dur' in o: o['dur_']=o.pop('dur')
    out=seg(i,src,**o); d=dur(out); parts.append(out)
    hold=o.get('hold',0)
    if meta.get('sub'):
      for l,a,b in place_subs(meta['sub'],voiced(out,d-hold) if has_audio(src) else [],d-hold): subs.append((l,t+a,t+b))
    for s in meta.get('sfx',[]):
      nm,off,db=(s+(0,))[:3] if len(s)==2 else s
      sfx.append((nm,t+(off if off>=0 else d+off),db,None))
    for x in meta.get('txt',[]):
      k,text,a,b=x
      a=t+(a if a>=0 else d+a); b=t+(b if b>0 else d+b)
      extra.setdefault('_txt',[]).append((k,text,a,b))
    if meta.get('amb'): sfx.append(('amb_office_night',t,meta['amb'] if meta['amb'] is not True else -22,d))
    starts.append((t,d,os.path.basename(src))); t+=d
  total=t
  if '_post' in extra: extra['_post']([x[0] for x in starts],total,extra)
  open(f'{T}/{name}.txt','w').write(''.join(f"file '{p}'\n" for p in parts))
  cat=f'{T}/{name}_cat.mp4'
  subprocess.run(['ffmpeg','-v','error','-y','-f','concat','-safe','0','-i',f'{T}/{name}.txt','-c','copy',cat],check=True)
  # ---- video overlays
  for l,a,b in subs:
    ls=wrap(l).split('\n')
    for k,line in enumerate(ls):
      vf.append(dt(line,a,b,SANS,52,'(w-text_w)/2',f'h*0.70+{k*70}',border=4))
  for k,text,a,b in extra.get('_txt',[]):
    if k=='card': vf+=typewriter(text,a,b,46,90,'h*0.40',font=MONOB,cps=26,box='black@0.62')
    elif k=='memo': vf+=typewriter(text,a,b,40,80,'h*0.80',cps=24)
    elif k=='phone': vf+=typewriter(text,a,b,40,80,'h*0.30',cps=20,box='0x101418@0.80')
    elif k=='caption': vf.append(dt(text,a,b,SANS,58,'(w-text_w)/2','h*0.16',border=4))
    elif k=='clock': vf.append(dt(text,a,b,MONO,40,'w-text_w-60','h*0.86',color='white@0.9',box='black@0.45'))
  for text,a,b in extra.get('counter',[]):
    b=total if b is None else b
    vf.append(dt(text,a,b,MONOB,40,'w-text_w-56',150,color='white@0.92',border=2))
  # ---- audio mix
  inputs=['-i',cat]; fc=[]; labs=['[0:a]']
  for j,(nm,at,db,ln) in enumerate(sfx+[(m[0],m[1],m[2],m[3]) for m in extra.get('music',[])]):
    f=f'{S}/{nm}.mp3'
    if ln: inputs+=['-stream_loop','-1','-i',f]
    else: inputs+=['-i',f]
    idx=j+1; ms=int(at*1000)
    chain=f"[{idx}:a]aresample=48000,aformat=channel_layouts=stereo"
    if ln: chain+=f",atrim=0:{ln:.3f},afade=t=in:d=0.6,afade=t=out:st={max(ln-0.8,0):.3f}:d=0.8"
    chain+=f",volume={db}dB,adelay={ms}|{ms}[s{idx}]"
    fc.append(chain); labs.append(f'[s{idx}]')
  fc.append(''.join(labs)+f"amix=inputs={len(labs)}:normalize=0:duration=first,loudnorm=I=-16:TP=-1.5:LRA=11[aout]")
  vchain='[0:v]'+(','.join(vf) if vf else 'null')+'[vout]'
  fc.append(vchain)
  open(f'{T}/{name}_fc.txt','w').write(';\n'.join(fc))
  out=f'{V}/rough/{name}.mp4'
  r=run(['ffmpeg','-v','error','-y']+inputs+['-filter_complex_script',f'{T}/{name}_fc.txt','-map','[vout]','-map','[aout]','-c:v','libx264','-preset','medium','-crf','19','-pix_fmt','yuv420p','-c:a','aac','-b:a','192k','-ar','48000','-movflags','+faststart',out])
  if r.returncode: print(r.stderr[-3000:]); sys.exit(1)
  json.dump({'timeline':starts,'subs':subs,'sfx':sfx},open(f'{V}/rough/{name}_edl.json','w'),indent=1,ensure_ascii=False)
  print(name,round(dur(out),2),'subs',len(subs),'sfx',len(sfx),'overlays',len(vf))
  for f in os.listdir(T):
    if f.endswith(('.mp4','.txt')): os.remove(f'{T}/{f}')

v5=lambda n:f'{V}/v05/{n}.mp4'
mm=lambda n:f'{V}/mm_{n}.mp4'
old=lambda n:f'{V}/{n}.mp4'
CARD1="D-90\nSUBJECT: NORA WHITFIELD\nREVIEWER: [REDACTED]"
CARD2="SUBJECT: NORA WHITFIELD\nD-90\nCONFLICT OF INTEREST: [REDACTED]"

PL={}
PL['E01_v06']=([
 (old('E01_c01'),dict(dur=3,speed=1.3,sfx=[('sfx_alarm',0,-4)],txt=[('card',CARD1,0.2,-0.05)])),
 (v5('E01_c02'),dict(sub=['No names. That was the deal.','I never agreed to that.'])),
 (old('E01_f1'),dict(ss=0.3,dur=1.2,sfx=[('sfx_flash_whoosh',-0.2,-8)])),
 (v5('E01_c03'),dict(sub=["Big day. Don't text."])),
 (old('E01_f2'),dict(ss=0.3,dur=1.2,sfx=[('sfx_flash_whoosh',-0.2,-8)])),
 (f'{V}/mm_test_E01_c04.mp4',dict(dur=4,speed=1.2,sfx=[('sfx_pen_click',1.2,-10)])),
 (v5('N_E01_A1'),dict(sub=['Eli Warren. Junior analyst. Nobody.'])),
 (v5('E01_c05'),dict(sub=['Ninety days, Mr. Ashcombe.','Eli. Just Eli.'])),
 (v5('E01_c06'),dict(hold=2,sub=['Badge. Upside down.'])),
 (v5('E01_c07'),dict(sub=['...You.',"Ma'am."])),
 (v5('E01_c08'),dict(sub=['Everyone, Eli. Eli, everyone.','Try not to break anything.'])),
 (v5('N_E01_A2'),dict(sub=["New guy's cute.","New guy's staring at Nora.",'Everybody stares at Nora.'])),
 (mm('E01_c09'),dict(dur=4,speed=1.2,amb=-26)),
 (v5('E01_c10'),dict(sub=['Ninety days, Nora. One VP seat.','Bring me numbers, or bring me your resignation.'])),
 (mm('E01_c11'),dict(dur=3.5,speed=1.2,amb=-26)),
 (v5('N_E01_A3'),dict(sub=['One night. Ninety days. Fine.'])),
 (v5('E01_c12'),dict(sub=['Last night never happened. Understood?'])),
 (old('E01_f3'),dict(ss=0.3,dur=1.2,sfx=[('sfx_flash_whoosh',-0.2,-8)])),
 (mm('E01_c13'),dict(dur=4,speed=1.2,sfx=[('sfx_phone_vibrate',0.3,-6)],txt=[('phone','H.A.: Ninety days.\nReport on subject.',0.6,-0.05)])),
 (v5('E01_c14'),dict(hold=3,sub=["...Of course it's her."],txt=[('card',CARD2,-3,-0.01)])),
],{'counter':'E01'})

PL['E02_v06']=([
 (mm('E02_c09'),dict(dur=3,speed=1.2,sfx=[('sfx_error_beep',0.1,-6)],txt=[('caption','FILE CORRUPTED — 38 slides',0.1,-0.05)],amb=-24)),
 (v5('E02_c01'),dict(sub=["Everyone, go home. I'll handle it."])),
 (v5('N_E02_B1'),dict(sub=["You can't fix thirty-eight slides alone.",'Watch me.','That includes you, Warren.','Going.'])),
 (mm('E02_c02'),dict(dur=4,speed=1.2,amb=-24)),
 (v5('E02_c03'),dict(sub=['Corrupted files the night before Halcyon. Unfortunate.'])),
 (v5('E02_c04'),dict(sub=['Unfortunate? Is that your word for sabotage?',"Careful. That's a serious word."])),
 (mm('E02_x1'),dict(dur=4,speed=1.2,amb=-24)),
 (old('E02_c05'),dict(dur=3.5,speed=1.3,amb=-24)),
 (v5('N_E02_B2'),dict(sub=["It's done."])),
 (v5('E02_c06'),dict(sub=['Ruth. I need the archive restored. By morning.'])),
 (v5('E02_c07'),dict(sub=['On whose authority?',"Anyone's but mine. Please."])),
 (mm('E02_x2'),dict(dur=4,speed=1.2,amb=-24)),
 (mm('N_E02_B3'),dict(dur=5,speed=1.15,sfx=[('sfx_phone_typing_send',0,-8)],amb=-24)),
 (mm('E02_c08'),dict(dur=3,speed=1.2,sfx=[('sfx_pen_click',0.4,-6),('sfx_pen_click',1.1,-6)],amb=-24)),
 (mm('E02_c09'),dict(ss=3,dur=2,hold=2,sfx=[('sfx_mouse_complete',0,-10)],amb=-24,
   txt=[('memo','Judgment 8/10 — Note: slide 12 wrong.',0.1,-2.0),('memo',"Judgment 8/10 — Note: she's tired.",-1.9,-0.05)])),
 (mm('E02_c10'),dict(dur=3.5,speed=1.2,sfx=[('sfx_mouse_complete',0.5,-10),('sfx_distant_elevator_steps',1.2,-12)],txt=[('clock','4:02 AM',0,-0.01)],amb=-24)),
 (v5('E02_c11'),dict(sub=['Mr. Ashcombe, the archive is complete.'])),
 (mm('E02_x3'),dict(dur=4,speed=1.2,amb=-24)),
 (mm('E02_c12'),dict(dur=4,speed=1.2,sfx=[('sfx_distant_elevator_steps',0.2,-14)],amb=-24)),
 (mm('E02_c13'),dict(dur=3,speed=1.2,sfx=[('sfx_palm_slap',0.9,-4)],amb=-24)),
 (v5('E02_c14'),dict(hold=3,sub=['...Mr. who?'],txt=[('memo','Day 2 — Observed:\nsubject caught me.',-3,-0.01)])),
],{'counter':'E02'})

PL['E03_v06']=([
 (v5('E03_c01'),dict(sub=["It's a joke. New guy. Company man.",'At four a.m.?'])),
 (v5('E03_c02'),dict(sub=['IT fixed it?','Must have. Lucky.'])),
 (v5('E03_c03'),dict(hold=2,sub=['Go home, Eli.'],txt=[('memo','Warmth: +1 (unexpected)',-2,-0.01)])),
 (v5('E03_c04'),dict(sub=['Nice pen.','Found it. In the lobby.'])),
 (old('E03_c05'),dict(ss=1,dur=1.2,sfx=[('sfx_pen_scratch',0.1,-6)])),
 (v5('N_E03_C1'),dict(sub=['Did anyone restore the Halcyon archive last night?','...No ticket on our end.'])),
 (old('E03_c06'),dict(dur=3,speed=1.3,sfx=[('sfx_office_applause',0,-8)],txt=[('caption','Deal signed',0.2,-0.05)])),
 (old('E03_c07'),dict(dur=3,speed=1.3)),
 (v5('N_E03_C2'),dict(sub=['So. Four a.m., huh? Nora never stays for anyone.','She stayed for the deck.','Sure she did.'])),
 (v5('E03_c08'),dict(sub=["When you don't know, ask me.",'Not IT. Me.'],txt=[('memo','Leadership 9/10 · Team Trust 9/10',0.4,-0.05)])),
 (f'{V}/audio_test/E03_c09_audio.mp4',dict(sub=['Yes, boss.','Nora.'])),
 (v5('N_E03_C3'),dict(sub=['You took the stairs this morning.','You were in the elevator.'])),
 (old('E03_c10'),dict(dur=4,speed=1.2,sfx=[('sfx_elevator_blackout',2.4,-4)])),
 (mm('E03_c11'),dict(dur=4,speed=1.2)),
 (v5('E03_c12'),dict(sub=['Tell me one thing you hate about this company.','...Elevators.'])),
 (mm('E03_c13'),dict(dur=4,speed=1.2)),
 (v5('E03_c14'),dict(hold=3,sub=["Don't tell anyone. About any of it."])),
],{'counter':'E03'})

def counters(name,plan_len_starts):
  pass

if __name__=='__main__':
  for n in sys.argv[1:]:
    plan,ex=PL[n]
    # counters: E01 shows D-90 from c05 (index 7); E02 D-90 then D-89 from c08 (index 13); E03 D-89 throughout
    ex=dict(ex); ep=ex.pop('counter')
    # music: end sting at every episode's final hold; E03 elevator cue from c11 to end
    ex['_ep']=ep
    def post(st,tot,ex,ep=ep):
      if ep=='E01': ex['counter']=[('D-90',st[7],None)]
      if ep=='E02': ex['counter']=[('D-90',0,st[13]+1.2),('D-89',st[13]+1.2,None)]
      if ep=='E03': ex['counter']=[('D-89',0,None)]
      ex['music']=[('music_end_sting',tot-3.4,-12,4.2)]
      if ep=='E03': ex['music'].append(('music_E03_elevator',st[13],-20,tot-st[13]-3.2))
    ex['_post']=post
    build(n,plan,ex)
