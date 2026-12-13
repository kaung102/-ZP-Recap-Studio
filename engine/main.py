import os, re, shutil, subprocess, tempfile, uuid, base64, json, time
from pathlib import Path
from threading import Lock
from fastapi import FastAPI, UploadFile, File, HTTPException, BackgroundTasks, Form
from fastapi.responses import FileResponse
import requests

app = FastAPI(title="ZP Recap Studio Engine", version="2.0.0")
ROOT = Path("/tmp/zp-recap")
INBOX, OUT = ROOT / "inbox", ROOT / "out"
for p in (INBOX, OUT): p.mkdir(parents=True, exist_ok=True)
JOBS = {}
LOCK = Lock()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

def run(cmd, timeout=7200):
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout)
    if p.returncode: raise RuntimeError((p.stderr or p.stdout)[-4000:])
    return p

def duration(path):
    p=run(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(path)])
    return float(p.stdout.strip())

def scene_cuts(path):
    p=subprocess.run(["ffmpeg","-hide_banner","-i",str(path),"-vf","select='gt(scene,0.32)',showinfo","-an","-f","null","-"],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=1800)
    vals=[0.0]+[float(x) for x in re.findall(r"pts_time:([0-9.]+)",p.stderr)]
    return sorted(set(round(x,3) for x in vals if x>=0))

def speech_boundaries(path,total):
    p=subprocess.run(["ffmpeg","-hide_banner","-i",str(path),"-af","silencedetect=noise=-32dB:d=0.45","-f","null","-"],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=1800)
    starts=[float(x) for x in re.findall(r"silence_start: ([0-9.]+)",p.stderr)]
    ends=[float(x) for x in re.findall(r"silence_end: ([0-9.]+)",p.stderr)]
    pauses=[(s+e)/2 for s,e in zip(starts,ends) if e-s>=0.45]
    points=sorted(set(round(x,3) for x in ([0.0]+[x for x in pauses if 0.25<x<total-0.25]+[total])))
    if len(points)<=2:
        # Narration may have no long silences; divide it into ordered semantic windows.
        segments=min(20,max(4,int(total/8)))
        points=[round(total*i/segments,3) for i in range(segments+1)]
    elif len(points)>21:
        stride=(len(points)-1)/20
        points=[points[round(i*stride)] for i in range(21)]
    return points

def extract_candidates(video,cuts,work,vd):
    # Limit candidates to a manageable but representative set across the full film.
    times=cuts
    if len(times)>24:
        times=[times[round(i*(len(times)-1)/23)] for i in range(24)]
    frames=[]
    for i,t in enumerate(times):
        ts=min(max(t+0.35,0),max(0,vd-0.05))
        fp=work/f"scene_{i:02d}.jpg"
        p=subprocess.run(["ffmpeg","-y","-ss",str(ts),"-i",str(video),"-frames:v","1","-vf","scale=384:-2","-q:v","6",str(fp)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=90)
        if p.returncode==0 and fp.exists() and fp.stat().st_size:
            frames.append((round(t,2),fp))
    if not frames: raise RuntimeError("ဗီဒီယိုမှ ရုပ်ကွက်ပုံများ မထုတ်နိုင်ပါ")
    return frames

def gemini_match(audio,bounds,frames,api_key):
    selected=[0.0]
    headers={"Content-Type":"application/json","x-goog-api-key":api_key}
    endpoint=f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    for idx in range(1,len(bounds)-1):
        start,end=bounds[idx],bounds[idx+1]
        clip=audio.parent/f"speech_{idx:02d}.mp3"
        run(["ffmpeg","-y","-ss",str(start),"-i",str(audio),"-t",str(max(0.2,end-start)),"-vn","-ac","1","-ar","16000","-b:a","48k",str(clip)],timeout=180)
        parts=[{"text":"ဤအသံဖိုင်သည် မြန်မာဘာသာဖြင့် ဇာတ်ကြောင်းပြောသံဖြစ်သည်။ အောက်ပါဗီဒီယိုရုပ်ကွက်ပုံများထဲမှ အသံထဲတွင် ပြောထားသော အကြောင်းအရာနှင့် အဓိပ္ပာယ်အရ အကိုက်ညီဆုံး ရုပ်ကွက်ကို ရွေးပါ။ ပုံတစ်ပုံချင်းစီ၏ အချိန်ကို စာသားဖြင့် ဖော်ပြထားသည်။ ဇာတ်လမ်းအစဉ်လိုက်ကို ထိန်းပါ။ JSON သာပြန်ပါ: {\"best_timestamp\": number, \"confidence\": number, \"reason\": \"short Burmese reason\"}. Timestamp သည် ပေးထားသော candidate များထဲမှ တစ်ခုတည်းဖြစ်ရမည်."}]
        with clip.open("rb") as f: audio_b64=base64.b64encode(f.read()).decode()
        parts.append({"inline_data":{"mime_type":"audio/mpeg","data":audio_b64}})
        for t,fp in frames:
            parts.append({"text":f"ရုပ်ကွက်အချိန် {t:.2f} seconds"})
            with fp.open("rb") as f: img=base64.b64encode(f.read()).decode()
            parts.append({"inline_data":{"mime_type":"image/jpeg","data":img}})
        payload={"contents":[{"role":"user","parts":parts}],"generationConfig":{"temperature":0.1,"responseMimeType":"application/json"}}
        try:
            response=requests.post(endpoint,headers=headers,json=payload,timeout=150)
            if response.status_code!=200:
                detail=response.text[:800]
                raise RuntimeError(f"Gemini API ({response.status_code}): {detail}")
            data=response.json()
            raw=data["candidates"][0]["content"]["parts"][0]["text"]
            result=json.loads(raw)
            stamp=float(result.get("best_timestamp",bounds[idx]))
            confidence=float(result.get("confidence",0.0))
            choices=[t for t,_ in frames]
            stamp=min(choices,key=lambda x:abs(x-stamp))
            # Preserve narration order and reject low-confidence or backward jumps.
            floor=selected[-1]+0.35
            if confidence>=0.45 and stamp>=floor and stamp<max(0,frames[-1][0]):
                selected.append(stamp)
            else:
                ideal=(bounds[idx]/bounds[-1])*frames[-1][0]
                options=[t for t,_ in frames if t>=floor]
                selected.append(min(options,key=lambda x:abs(x-ideal)) if options else floor)
        except Exception:
            raise
        finally:
            try: clip.unlink()
            except OSError: pass
        with LOCK:
            # Progress is updated by caller through shared job context.
            pass
    selected.append(bounds[-1] if bounds[-1] <= frames[-1][0] else max(frames[-1][0]+0.5, bounds[-1]))
    return selected

def render_synced(audio,video,out,vd,ad,bounds,mapped):
    # Ensure strictly increasing anchors and keep all intervals within the video.
    anchors=[0.0]
    for x in mapped[1:-1]:
        anchors.append(max(anchors[-1]+0.35,min(vd-0.35,float(x))))
    anchors.append(vd)
    graph=[]; labels=[]
    for i in range(len(bounds)-1):
        src_d=bounds[i+1]-bounds[i]
        dst_d=anchors[i+1]-anchors[i]
        rate=max(0.65,min(1.5,src_d/max(dst_d,0.1)))
        label=f"a{i}"
        graph.append(f"[1:a]atrim=start={bounds[i]:.3f}:end={bounds[i+1]:.3f},asetpts=PTS-STARTPTS,atempo={rate:.5f},apad,atrim=duration={dst_d:.3f},adelay={int(anchors[i]*1000)}|{int(anchors[i]*1000)}[{label}]")
        labels.append(f"[{label}]")
    graph.append("".join(labels)+f"amix=inputs={len(labels)}:duration=longest:dropout_transition=0,atrim=duration={vd:.3f}[aout]")
    run(["ffmpeg","-y","-i",str(video),"-i",str(audio),"-filter_complex",";".join(graph),"-map","0:v:0","-map","[aout]","-vf","scale='min(1920,iw)':-2","-c:v","libx264","-preset","veryfast","-crf","24","-c:a","aac","-b:a","160k","-movflags","+faststart","-t",f"{vd:.3f}",str(out)],timeout=7200)
    return {"matching":"Gemini multimodal semantic scene matching","scene_candidates":len(mapped)-1,"speech_segments":len(bounds)-1,"matched_scene_times":mapped,"video_seconds":round(vd,2),"narration_seconds":round(ad,2),"note":"Gemini compares each Burmese narration audio segment with sampled scene images. Matches are constrained to preserve narration order; speed fitting remains bounded."}

def process_job(job_id,v,a,work,api_key):
    try:
        with LOCK: JOBS[job_id]={"status":"analyzing","progress":12,"message":"ဗီဒီယိုရုပ်ကွက်များနှင့် မြန်မာအသံအပိုင်းများကို ခွဲနေသည်"}
        vd,ad=duration(v),duration(a)
        if vd<=0 or ad<=0: raise RuntimeError("Media duration is invalid")
        cuts=scene_cuts(v)
        frames=extract_candidates(v,cuts,work,vd)
        bounds=speech_boundaries(a,ad)
        with LOCK: JOBS[job_id]={"status":"matching","progress":28,"message":"Gemini AI က မြန်မာအသံအဓိပ္ပာယ်နှင့် ရုပ်ကွက်များကို တိုက်ဆိုင်စစ်ဆေးနေသည်"}
        mapped=gemini_match(a,bounds,frames,api_key)
        with LOCK: JOBS[job_id]={"status":"rendering","progress":75,"message":"AI ရွေးချယ်ထားသော ရုပ်ကွက်အချိန်များနှင့် အသံအမြန်နှုန်းကို ညှိနေသည်"}
        out=OUT/f"{job_id}.mp4"
        meta=render_synced(a,v,out,vd,ad,bounds,mapped)
        with LOCK: JOBS[job_id]={"status":"complete","progress":100,"message":"AI Scene Matching ဖြင့် MP4 ပြီးပါပြီ","metadata":meta}
    except Exception as e:
        with LOCK: JOBS[job_id]={"status":"failed","progress":0,"message":str(e)[-1200:]}
    finally: shutil.rmtree(work,ignore_errors=True)

@app.get("/")
def root():
    return {"ok":True,"service":"ZP Recap Studio Engine","features":["AssemblyAI Chinese speech transcription","Gemini Burmese recap rewriting","Microsoft Edge Burmese neural TTS","visual scene semantic matching","ordered scene alignment","automatic narration speed fitting","mp4 export"],"model":GEMINI_MODEL}

@app.get("/health")
def health(): return {"ok":True}

@app.post("/process")
async def process(background_tasks:BackgroundTasks,video:UploadFile=File(...),narration:UploadFile=File(...),gemini_api_key:str=Form(...)):
    if not gemini_api_key.strip(): raise HTTPException(400,"Gemini API Key လိုအပ်ပါသည်")
    vid_ext=Path(video.filename or "movie.mp4").suffix.lower()
    aud_ext=Path(narration.filename or "voice.mp3").suffix.lower()
    if vid_ext not in {".mp4",".mov",".mkv",".webm",".m4v"}: raise HTTPException(400,"Unsupported video format")
    if aud_ext not in {".mp3",".wav",".m4a",".aac",".ogg",".flac"}: raise HTTPException(400,"Unsupported narration format")
    for old in OUT.glob("*.mp4"):
        try: old.unlink()
        except OSError: pass
    work=Path(tempfile.mkdtemp(prefix="job-",dir=INBOX))
    v=work/("source"+vid_ext); a=work/("narration"+aud_ext)
    try:
        with v.open("wb") as f:
            while chunk:=await video.read(1024*1024): f.write(chunk)
        with a.open("wb") as f:
            while chunk:=await narration.read(1024*1024): f.write(chunk)
    except Exception:
        shutil.rmtree(work,ignore_errors=True); raise
    job_id=uuid.uuid4().hex
    with LOCK: JOBS[job_id]={"status":"queued","progress":5,"message":"ဖိုင်လက်ခံပြီးပါပြီ"}
    background_tasks.add_task(process_job,job_id,v,a,work,gemini_api_key.strip())
    return {"job_id":job_id,"status":"queued"}

@app.get("/status/{job_id}")
def status(job_id:str):
    with LOCK: item=JOBS.get(job_id)
    if not item: raise HTTPException(404,"Job not found")
    return {k:v for k,v in item.items() if not k.startswith("_")}

@app.post("/finish")
def finish(background_tasks:BackgroundTasks,job_id:str=Form(...),script:str=Form(...),voice:str=Form("my-MM-ThihaNeural"),gemini_api_key:str=Form(...)):
    with LOCK: item=JOBS.get(job_id)
    if not item or item.get("status")!="script_ready": raise HTTPException(409,"Script job is not ready")
    if voice not in {"my-MM-ThihaNeural","my-MM-NilarNeural"}: raise HTTPException(400,"Unsupported Burmese voice")
    if not script.strip(): raise HTTPException(400,"Narration script is empty")
    background_tasks.add_task(finish_job,job_id,script.strip(),voice,gemini_api_key.strip())
    return {"job_id":job_id,"status":"queued"}

@app.get("/download/{job_id}")
def download(job_id:str):
    with LOCK: item=JOBS.get(job_id)
    if not item or item.get("status")!="complete": raise HTTPException(409,"Output is not ready")
    path=OUT/f"{job_id}.mp4"
    if not path.exists(): raise HTTPException(404,"Output file expired")
    return FileResponse(path,media_type="video/mp4",filename="ZP-Recap-AI-Synced.mp4")


def assemblyai_transcribe(audio_path, api_key):
    headers={"authorization":api_key}
    with audio_path.open("rb") as stream:
        up=requests.post("https://api.assemblyai.com/v2/upload",headers=headers,data=stream,timeout=(30,900))
    if up.status_code not in (200,201): raise RuntimeError(f"AssemblyAI upload {up.status_code}: {up.text[:400]}")
    payload={"audio_url":up.json()["upload_url"],"language_code":"zh","speech_models":["universal-2"]}
    tr=requests.post("https://api.assemblyai.com/v2/transcript",headers={**headers,"content-type":"application/json"},json=payload,timeout=60)
    if tr.status_code not in (200,201): raise RuntimeError(f"AssemblyAI transcript {tr.status_code}: {tr.text[:400]}")
    tid=tr.json()["id"]; deadline=time.time()+max(900,duration(audio_path)*12)
    while time.time()<deadline:
        time.sleep(4)
        poll=requests.get(f"https://api.assemblyai.com/v2/transcript/{tid}",headers=headers,timeout=45)
        if poll.status_code!=200: raise RuntimeError(f"AssemblyAI status {poll.status_code}: {poll.text[:300]}")
        data=poll.json()
        if data.get("status")=="completed":
            value=(data.get("text") or "").strip()
            if not value: raise RuntimeError("တရုတ်အသံမှ စာသားမရရှိပါ")
            return value
        if data.get("status")=="error": raise RuntimeError("AssemblyAI: "+str(data.get("error") or "transcription failed"))
    raise RuntimeError("AssemblyAI transcription အချိန်ကျော်သွားပါသည်")

def _text_chunks(text, limit=5000):
    chunks=[]; current=""
    for sentence in re.split(r"(?<=[。！？!?；;])", text):
        if len(current)+len(sentence)>limit and current:
            chunks.append(current); current=sentence
        else: current+=sentence
    if current.strip(): chunks.append(current)
    return chunks or [text]

def rewrite_burmese_recap(chinese_text, api_key):
    endpoint=f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    chunks=_text_chunks(chinese_text)
    outputs=[]; context=""
    for idx, chunk in enumerate(chunks):
        prompt=f"""သင်သည် professional movie recap script writer ဖြစ်သည်။ တရုတ် transcript အပိုင်း {idx+1}/{len(chunks)} ကို မြန်မာစကားပြောသဘာဝကျသော တတိယပုဂ္ဂိုလ် ဇာတ်ကြောင်းပြောသံအဖြစ် ပြန်ရေးပါ။ ဇာတ်လမ်းဖြစ်စဉ်၊ အကြောင်းရင်း၊ ဇာတ်ကောင်ဆက်နွယ်မှုနှင့် အစဉ်လိုက်ကို မပြောင်းပါနှင့်။ မူရင်းတွင်မပါသော အဖြစ်အပျက် မတီထွင်ပါနှင့်၊ အရေးကြီးသည့်အချက် မချန်ပါနှင့်။ dialogue role-play မလုပ်ပါနှင့်။ စာအုပ်ဆန်သော မြန်မာစာမဟုတ်ဘဲ လူပြောသလို သဘာဝကျစွာရေးပါ။ ပထမအပိုင်းတွင်သာ hook စပါ။ အပိုင်းများကြား ဆက်စပ်မှုမပြတ်စေရန် ယခင်အပိုင်းအကျဉ်းကို အသုံးပြုပါ။ မရှင်းလင်းသည့်အချက်ကို ခန့်မှန်းမဖြည့်ပါနှင့်။ မြန်မာ narration သာပြန်ပါ။
ယခင်အပိုင်းအကျဉ်း (မရှိလျှင် ဗလာ): {context[-1200:]}
ယခုအပိုင်းတရုတ် transcript:
{chunk}"""
        payload={"contents":[{"role":"user","parts":[{"text":prompt}]}],"generationConfig":{"temperature":0.2,"maxOutputTokens":8192}}
        r=requests.post(endpoint,headers={"Content-Type":"application/json","x-goog-api-key":api_key},json=payload,timeout=300)
        if r.status_code!=200: raise RuntimeError(f"Gemini rewrite {r.status_code}: {r.text[:500]}")
        result="".join(p.get("text","") for p in r.json()["candidates"][0]["content"]["parts"]).strip()
        if not result: raise RuntimeError("Gemini မှ မြန်မာဇာတ်ကြောင်းစာသား မရပါ")
        outputs.append(result)
        context=(context+"\n"+result)[-1200:]
    return "\n\n".join(outputs)

def _split_burmese(text, limit=1800):
    chunks=[]; current=""
    for sentence in re.split(r"(?<=[။!?])", text):
        if len(current)+len(sentence)>limit and current:
            chunks.append(current); current=sentence
        else: current+=sentence
    if current.strip(): chunks.append(current)
    return chunks or [text]

def synthesize_edge_tts(text, voice, output_path):
    import asyncio, edge_tts
    async def make():
        pieces=[]
        for i, chunk in enumerate(_split_burmese(text)):
            part=output_path.parent/f"tts_{i:04d}.mp3"
            await edge_tts.Communicate(chunk, voice).save(str(part))
            if not part.exists() or part.stat().st_size<100: raise RuntimeError("TTS audio မရရှိပါ")
            pieces.append(part)
        listing=output_path.parent/"tts_concat.txt"
        listing.write_text("".join(f"file '{p.name}'\n" for p in pieces),encoding="utf-8")
        run(["ffmpeg","-y","-f","concat","-safe","0","-i",str(listing),"-c:a","libmp3lame","-q:a","3",str(output_path)],timeout=1800)
    asyncio.run(make())

def prepare_job(job_id, video_path, work, assembly_key, gemini_key):
    failed=False
    try:
        with LOCK: JOBS[job_id]={"status":"extracting","progress":10,"message":"ဗီဒီယိုမှ တရုတ်အသံကို ထုတ်ယူနေသည်"}
        audio=work/"source_audio.mp3"
        run(["ffmpeg","-y","-i",str(video_path),"-vn","-ac","1","-ar","16000","-b:a","64k",str(audio)],timeout=3600)
        with LOCK: JOBS[job_id]={"status":"transcribing","progress":25,"message":"AssemblyAI က တရုတ်အသံကို စာသားပြောင်းနေသည်"}
        transcript=assemblyai_transcribe(audio,assembly_key)
        with LOCK: JOBS[job_id]={"status":"rewriting","progress":65,"message":"Gemini က မြန်မာဇာတ်ကြောင်းရေးနေသည်"}
        script=rewrite_burmese_recap(transcript,gemini_key)
        (OUT/f"{job_id}.txt").write_text(script,encoding="utf-8")
        with LOCK:
            JOBS[job_id]={"status":"script_ready","progress":100,"message":"မြန်မာဇာတ်ကြောင်းစာသား ပြီးပါပြီ","script":script,"transcript":transcript,"_video_path":str(video_path),"_work_dir":str(work)}
    except Exception as e:
        failed=True
        with LOCK: JOBS[job_id]={"status":"failed","progress":0,"message":str(e)[-1000:]}
    finally:
        if failed: shutil.rmtree(work,ignore_errors=True)

def finish_job(job_id, script, voice, gemini_key):
    with LOCK: job=JOBS.get(job_id)
    if not job: return
    work=Path(job["_work_dir"]); video=Path(job["_video_path"]); audio=work/"burmese_narration.mp3"
    try:
        with LOCK: JOBS[job_id].update({"status":"voice","progress":5,"message":"မြန်မာအသံထုတ်လုပ်နေသည်"})
        synthesize_edge_tts(script,voice,audio)
        (OUT/f"{job_id}.txt").write_text(script,encoding="utf-8")
        process_job(job_id,video,audio,work,gemini_key)
    except Exception as e:
        with LOCK: JOBS[job_id]={"status":"failed","progress":0,"message":str(e)[-1200:]}
        shutil.rmtree(work,ignore_errors=True)

@app.post("/prepare")
async def prepare(background_tasks:BackgroundTasks,video:UploadFile=File(...),assemblyai_api_key:str=Form(...),gemini_api_key:str=Form(...)):
    if not assemblyai_api_key.strip(): raise HTTPException(400,"AssemblyAI API Key လိုအပ်ပါသည်")
    if not gemini_api_key.strip(): raise HTTPException(400,"Gemini API Key လိုအပ်ပါသည်")
    ext=Path(video.filename or "movie.mp4").suffix.lower()
    if ext not in {".mp4",".mov",".mkv",".webm",".m4v"}: raise HTTPException(400,"Unsupported video format")
    work=Path(tempfile.mkdtemp(prefix="prepare-",dir=INBOX)); v=work/("source"+ext)
    try:
        with v.open("wb") as f:
            while chunk:=await video.read(1024*1024): f.write(chunk)
    except Exception:
        shutil.rmtree(work,ignore_errors=True); raise
    for old in list(OUT.glob("*.mp4"))+list(OUT.glob("*.txt")):
        try: old.unlink()
        except OSError: pass
    with LOCK:
        for old_id, old_job in list(JOBS.items()):
            if old_job.get("status") in {"script_ready","complete","failed"}:
                old_work=old_job.get("_work_dir")
                if old_work: shutil.rmtree(old_work,ignore_errors=True)
                JOBS.pop(old_id,None)
    job_id=uuid.uuid4().hex
    with LOCK: JOBS[job_id]={"status":"queued","progress":2,"message":"ဗီဒီယို လက်ခံပြီးပါပြီ"}
    background_tasks.add_task(prepare_job,job_id,v,work,assemblyai_api_key.strip(),gemini_api_key.strip())
    return {"job_id":job_id,"status":"queued"}
