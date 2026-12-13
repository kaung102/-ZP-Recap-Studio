import os, re, shutil, subprocess, tempfile, uuid
from pathlib import Path
from threading import Lock
from fastapi import FastAPI, UploadFile, File, HTTPException, BackgroundTasks
from fastapi.responses import FileResponse

app = FastAPI(title="ZP Recap Studio Engine", version="1.1.0")
ROOT = Path("/tmp/zp-recap")
INBOX, OUT = ROOT / "inbox", ROOT / "out"
for p in (INBOX, OUT): p.mkdir(parents=True, exist_ok=True)
JOBS = {}
LOCK = Lock()

def run(cmd, timeout=7200):
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout)
    if p.returncode:
        raise RuntimeError((p.stderr or p.stdout)[-4000:])
    return p

def duration(path):
    p = run(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(path)])
    return float(p.stdout.strip())

def scene_cuts(path):
    p = subprocess.run(["ffmpeg","-hide_banner","-i",str(path),"-vf","select='gt(scene,0.32)',showinfo","-an","-f","null","-"],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=1800)
    vals = [0.0] + [float(x) for x in re.findall(r"pts_time:([0-9.]+)",p.stderr)]
    return sorted(set(round(x,3) for x in vals if x >= 0))

def speech_boundaries(path, total):
    p = subprocess.run(["ffmpeg","-hide_banner","-i",str(path),"-af","silencedetect=noise=-32dB:d=0.45","-f","null","-"],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=1800)
    starts = [float(x) for x in re.findall(r"silence_start: ([0-9.]+)",p.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end: ([0-9.]+)",p.stderr)]
    pauses = []
    for s,e in zip(starts,ends):
        if e-s >= 0.45:
            pauses.append((s+e)/2)
    points = [0.0] + [x for x in pauses if 0.25 < x < total-0.25] + [total]
    points = sorted(set(round(x,3) for x in points))
    # Avoid an excessive number of tiny chunks.
    if len(points) > 31:
        stride = (len(points)-1)/30
        points = [points[round(i*stride)] for i in range(31)]
    return points

def fit_to_scenes(audio, video, out, vd, ad):
    cuts = scene_cuts(video)
    bounds = speech_boundaries(audio, ad)
    n = len(bounds)-1
    mapped = [0.0]
    for i in range(1,n):
        ideal = vd * (bounds[i]/ad)
        candidates = [c for c in cuts if c > mapped[-1]+0.35 and c < vd-0.35]
        snap = min(candidates,key=lambda c:abs(c-ideal)) if candidates else ideal
        if abs(snap-ideal) > 2.5: snap = ideal
        snap = max(mapped[-1]+0.25,min(vd-0.25,snap))
        mapped.append(snap)
    mapped.append(vd)
    graph=[]
    labels=[]
    for i in range(n):
        src_d = bounds[i+1]-bounds[i]
        dst_d = mapped[i+1]-mapped[i]
        rate = max(0.75,min(1.35,src_d/max(dst_d,0.1)))
        label=f"a{i}"
        graph.append(f"[1:a]atrim=start={bounds[i]:.3f}:end={bounds[i+1]:.3f},asetpts=PTS-STARTPTS,atempo={rate:.5f},apad,atrim=duration={dst_d:.3f},adelay={int(mapped[i]*1000)}|{int(mapped[i]*1000)}[{label}]")
        labels.append(f"[{label}]")
    graph.append("".join(labels)+f"amix=inputs={n}:duration=longest:dropout_transition=0,atrim=duration={vd:.3f}[aout]")
    run(["ffmpeg","-y","-i",str(video),"-i",str(audio),"-filter_complex",";".join(graph),
         "-map","0:v:0","-map","[aout]","-vf","scale='min(1920,iw)':-2",
         "-c:v","libx264","-preset","veryfast","-crf","24","-c:a","aac","-b:a","160k",
         "-movflags","+faststart","-t",f"{vd:.3f}",str(out)],timeout=7200)
    return {"scene_cuts":len(cuts),"speech_segments":n,"scene_times":cuts[:300],
            "video_seconds":round(vd,2),"narration_seconds":round(ad,2),
            "note":"Speech pauses are aligned to nearby scene cuts in sequence. This is timing-based matching, not AI understanding of each sentence's visual meaning."}

def process_job(job_id, v, a, work):
    try:
        with LOCK: JOBS[job_id] = {"status":"analyzing","progress":15,"message":"ရုပ်ကွက်ဖြတ်တောက်မှုနှင့် အသံနားချိန်များကို စစ်ဆေးနေသည်"}
        vd, ad = duration(v), duration(a)
        if vd <= 0 or ad <= 0: raise RuntimeError("Media duration is invalid")
        with LOCK: JOBS[job_id] = {"status":"rendering","progress":45,"message":"Scene timing နှင့် narration အသံကို ချိန်ညှိနေသည်"}
        out = OUT / f"{job_id}.mp4"
        meta = fit_to_scenes(a,v,out,vd,ad)
        with LOCK: JOBS[job_id] = {"status":"complete","progress":100,"message":"MP4 ပြီးပါပြီ","metadata":meta}
    except Exception as e:
        with LOCK: JOBS[job_id] = {"status":"failed","progress":0,"message":str(e)[-1200:]}
    finally:
        shutil.rmtree(work,ignore_errors=True)

@app.get("/")
def root():
    return {"ok":True,"service":"ZP Recap Studio Engine","features":["scene cut detection","speech pause segmentation","pause-to-cut alignment","automatic speech speed fit","mp4 export"]}

@app.get("/health")
def health(): return {"ok":True}

@app.post("/process")
async def process(background_tasks: BackgroundTasks, video: UploadFile=File(...), narration: UploadFile=File(...)):
    vid_ext=Path(video.filename or "movie.mp4").suffix.lower()
    aud_ext=Path(narration.filename or "voice.mp3").suffix.lower()
    if vid_ext not in {".mp4",".mov",".mkv",".webm",".m4v"}: raise HTTPException(400,"Unsupported video format")
    if aud_ext not in {".mp3",".wav",".m4a",".aac",".ogg",".flac"}: raise HTTPException(400,"Unsupported narration format")
    # Clear previous generated MP4s only when a new upload starts.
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
    background_tasks.add_task(process_job,job_id,v,a,work)
    return {"job_id":job_id,"status":"queued"}

@app.get("/status/{job_id}")
def status(job_id:str):
    with LOCK: item=JOBS.get(job_id)
    if not item: raise HTTPException(404,"Job not found")
    return item

@app.get("/download/{job_id}")
def download(job_id:str):
    with LOCK: item=JOBS.get(job_id)
    if not item or item.get("status")!="complete": raise HTTPException(409,"Output is not ready")
    path=OUT/f"{job_id}.mp4"
    if not path.exists(): raise HTTPException(404,"Output file expired")
    return FileResponse(path,media_type="video/mp4",filename="ZP-Recap-Synced.mp4")
