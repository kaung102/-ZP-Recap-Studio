import os, re, shutil, subprocess, tempfile, uuid
from pathlib import Path
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

app = FastAPI(title="ZP Recap Studio Engine", version="1.0.0")
ROOT = Path("/tmp/zp-recap")
INBOX = ROOT / "inbox"
OUT = ROOT / "out"
for p in (INBOX, OUT): p.mkdir(parents=True, exist_ok=True)

def run(cmd, timeout=3600):
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout)
    if p.returncode:
        raise RuntimeError((p.stderr or p.stdout)[-4000:])
    return p

def duration(path):
    p = run(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(path)])
    return float(p.stdout.strip())

def scene_cuts(path):
    p = subprocess.run(["ffmpeg","-hide_banner","-i",str(path),"-vf","select='gt(scene,0.32)',showinfo","-an","-f","null","-"],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=1800)
    vals = [0.0]
    vals += [float(x) for x in re.findall(r"pts_time:([0-9.]+)",p.stderr)]
    return sorted(set(round(x,3) for x in vals if x >= 0))

@app.get("/")
def root():
    return {"ok": True, "service": "ZP Recap Studio Engine", "features": ["scene detection","narration duration analysis","automatic atempo fit","mp4 export"]}

@app.get("/health")
def health(): return {"ok": True}

@app.post("/process")
async def process(video: UploadFile = File(...), narration: UploadFile = File(...)):
    vid_ext = Path(video.filename or "movie.mp4").suffix.lower()
    aud_ext = Path(narration.filename or "voice.mp3").suffix.lower()
    if vid_ext not in {".mp4",".mov",".mkv",".webm",".m4v"}: raise HTTPException(400,"Unsupported video format")
    if aud_ext not in {".mp3",".wav",".m4a",".aac",".ogg",".flac"}: raise HTTPException(400,"Unsupported narration format")
    # Retain the previous output until the next upload, then clear old generated files.
    for old in OUT.glob("*.mp4"):
        try: old.unlink()
        except OSError: pass
    work = Path(tempfile.mkdtemp(prefix="job-", dir=INBOX))
    v = work / ("source" + vid_ext); a = work / ("narration" + aud_ext)
    try:
        with v.open("wb") as f:
            while chunk := await video.read(1024*1024): f.write(chunk)
        with a.open("wb") as f:
            while chunk := await narration.read(1024*1024): f.write(chunk)
        vd, ad = duration(v), duration(a)
        if vd <= 0 or ad <= 0: raise HTTPException(400,"Could not read media duration")
        cuts = scene_cuts(v)
        # Fit the narration track to the full movie duration. atempo supports a
        # chained factor; the bounded rate protects speech from extreme distortion.
        target_rate = ad / vd
        rate = min(1.35, max(0.75, target_rate))
        filt = f"atempo={rate:.6f},apad,atrim=duration={vd:.3f},asetpts=N/SR/TB"
        out = OUT / (uuid.uuid4().hex + ".mp4")
        run(["ffmpeg","-y","-i",str(v),"-i",str(a),"-map","0:v:0","-map","1:a:0",
             "-vf","scale='min(1920,iw)':-2","-c:v","libx264","-preset","veryfast","-crf","23",
             "-af",filt,"-c:a","aac","-b:a","192k","-movflags","+faststart","-shortest",str(out)], timeout=7200)
        meta = {"scene_cuts":len(cuts),"scene_times":cuts[:300],"video_seconds":round(vd,2),
                "narration_seconds":round(ad,2),"atempo":round(rate,3),
                "note":"Cut detection is automatic. Audio is duration-fitted to the full video; semantic scene-to-sentence matching is not yet provided."}
        return FileResponse(out,media_type="video/mp4",filename="ZP-Recap-Synced.mp4",
                            headers={"X-ZP-Metadata":str(meta).replace(" ","")})
    except HTTPException: raise
    except Exception as e: raise HTTPException(500,f"Processing failed: {str(e)}")
    finally:
        shutil.rmtree(work,ignore_errors=True)
