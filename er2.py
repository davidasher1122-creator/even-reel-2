#!/usr/bin/env python3
"""Even Reel 2 - renders a cadence-fixed copy of AI video clips.

Uses the Even Reel analyzer to work out where every output frame should sit
in time, keeps original frames wherever a frame lands on one, and builds the
in-between frames with RIFE (neural frame interpolation, on the GPU).
Output: <clip>_ER2.mov (ProRes 422 HQ) in an "Even Reel 2" folder next to the
clip (or --out). With --resolve-bin, each finished file is imported into that
bin of the running Resolve project.

  er2.py CLIP [CLIP ...] [--out DIR] [--strength 100] [--model rife-v4.6]
"""
import argparse
import concurrent.futures as cf
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import analyze as A  # noqa: E402

RIFE_DIR = os.path.join(HERE, "rife")


def ffmpeg_exe():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def rife_exe():
    for root, _, files in os.walk(RIFE_DIR):
        if "rife-ncnn-vulkan" in files:
            return os.path.join(root, "rife-ncnn-vulkan")
    sys.exit("RIFE is not installed. Run install.sh first.")


def model_dir(name):
    exe = rife_exe()
    d = os.path.join(os.path.dirname(exe), name)
    if not os.path.isdir(d):
        sys.exit(f"RIFE model '{name}' not found next to {exe}")
    return d


RESOLVE_API = "/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting"
RESOLVE_LIB = "/Applications/DaVinci Resolve/DaVinci Resolve.app/Contents/Libraries/Fusion/fusionscript.so"


def resolve_import(path, bin_name, project_name, logf=None):
    """Import a finished render into a bin of the open Resolve project."""
    try:
        os.environ.setdefault("RESOLVE_SCRIPT_API", RESOLVE_API)
        os.environ.setdefault("RESOLVE_SCRIPT_LIB", RESOLVE_LIB)
        sys.path.append(os.path.join(RESOLVE_API, "Modules"))
        import DaVinciResolveScript as dvr
        res = dvr.scriptapp("Resolve")
        proj = res.GetProjectManager().GetCurrentProject() if res else None
        if not proj:
            raise RuntimeError("Resolve is not open")
        if project_name and proj.GetName() != project_name:
            raise RuntimeError("project changed to '%s'" % proj.GetName())
        mp = proj.GetMediaPool()
        root = mp.GetRootFolder()
        target = next((f for f in root.GetSubFolderList() if f.GetName() == bin_name), None)
        if target is None:
            target = mp.AddSubFolder(root, bin_name)
        cur = mp.GetCurrentFolder()
        mp.SetCurrentFolder(target)
        items = mp.ImportMedia([path])
        if cur:
            mp.SetCurrentFolder(cur)
        if not items:
            raise RuntimeError("import returned nothing")
        log("imported into bin '%s'" % bin_name, logf)
        return True
    except Exception as e:
        log("could not import into Resolve (%s); the file is on disk" % e, logf)
        return False


def log(msg, logf=None):
    line = time.strftime("%H:%M:%S ") + msg
    print(line, flush=True)
    if logf:
        with open(logf, "a") as f:
            f.write(line + "\n")


def probe(path):
    """fps, frame count, size and whether there is audio, via ffmpeg's banner."""
    import cv2
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS)
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    w, h = int(cap.get(3)), int(cap.get(4))
    cap.release()
    r = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", path], capture_output=True, text=True)
    has_audio = "Audio:" in r.stderr
    deep = any(k in r.stderr for k in ("p10", "p12", "p16", "rgb48", "422p10", "444p10"))
    rate = None
    for tok in r.stderr.split(","):
        tok = tok.strip()
        if tok.endswith(" fps"):
            rate = tok[:-4].strip()
            break
    return {"fps": fps, "rate": rate or str(fps), "frames": n, "w": w, "h": h, "audio": has_audio, "deep": deep}


def plan(path, strength):
    d, cs, n, fps, bl = A.read_motion(path)
    info = A.detect(d, bl)
    keep, fix, base, cuts = A.build(d, cs, n, info, "auto", 0)
    p = np.asarray(base) + (np.asarray(fix) - np.asarray(base)) * (strength / 100.0)
    return {"summary": A.describe(info), "issue": A.issue_code(info), "keep": keep,
            "packed": p.tolist(), "frames": n, "replaced": n - len(keep), "cuts": cuts,
            "jitter_before": A.jitter(d)}


def render_clip(path, out_dir, strength, model, workers, logf, resolve_bin=None, project=None):
    t0 = time.time()
    name = os.path.splitext(os.path.basename(path))[0]
    out_dir = out_dir or os.path.join(os.path.dirname(os.path.abspath(path)), "Even Reel 2")
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, name + "_ER2.mov")
    meta = probe(path)
    log(f"{name}: {meta['w']}x{meta['h']} {meta['rate']} fps, {meta['frames']} frames", logf)

    pl = plan(path, strength)
    log(f"{name}: detected {pl['summary']}", logf)
    if pl["issue"] == "clean" and pl["replaced"] == 0:
        log(f"{name}: nothing to fix, no file written", logf)
        return {"clip": path, "result": "clean", "summary": pl["summary"]}

    tmp = tempfile.mkdtemp(prefix="er2_" + name[:20] + "_")
    src_dir, out_frames = os.path.join(tmp, "src"), os.path.join(tmp, "out")
    os.makedirs(src_dir)
    os.makedirs(out_frames)
    ff = ffmpeg_exe()
    pix = "rgb48be" if meta["deep"] else "rgb24"
    subprocess.run([ff, "-v", "error", "-i", path, "-vsync", "0", "-pix_fmt", pix,
                    os.path.join(src_dir, "%06d.png")], check=True)
    srcs = sorted(os.listdir(src_dir))
    keep = pl["keep"]

    jobs, copies = [], 0
    for f, p in enumerate(pl["packed"]):
        a = int(np.floor(p))
        a = min(max(a, 0), len(keep) - 1)
        b = min(a + 1, len(keep) - 1)
        t = float(p - a)
        dst = os.path.join(out_frames, "%06d.png" % (f + 1))
        fa = os.path.join(src_dir, srcs[min(keep[a], len(srcs) - 1)])
        fb = os.path.join(src_dir, srcs[min(keep[b], len(srcs) - 1)])
        if t < 0.02 or a == b:
            shutil.copyfile(fa, dst); copies += 1
        elif t > 0.98:
            shutil.copyfile(fb, dst); copies += 1
        else:
            jobs.append((fa, fb, t, dst))
    log(f"{name}: {copies} original frames kept, {len(jobs)} frames to build with RIFE", logf)

    exe, mdir = rife_exe(), model_dir(model)
    import cv2

    # RIFE v4.6 does not move linearly with its time step (asked for 0.25 it lands
    # near 0.15), so every built frame is measured and, if needed, rebuilt once at
    # a corrected time step so it sits where the analyzer wants it.
    GEN_T = [0.0, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0]       # requested
    GEN_X = [0.0, 0.055, 0.15, 0.44, 0.75, 0.90, 1.0]   # typical actual position

    def small(path):
        im = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
        h, w = im.shape
        return cv2.resize(im, (480, int(round(h * 480 / w))), interpolation=cv2.INTER_AREA)

    def motion(a, b):
        f = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM).calc(a, b, None)
        return float(np.sqrt(f[..., 0] ** 2 + f[..., 1] ** 2).mean())

    def run_rife(fa, fb, t, dst):
        r = subprocess.run([exe, "-0", fa, "-1", fb, "-o", dst, "-s", "%.4f" % t, "-m", mdir],
                           capture_output=True, text=True)
        if r.returncode != 0 or not os.path.exists(dst):
            raise RuntimeError(r.stderr[-400:])

    def interp(job):
        fa, fb, t, dst = job
        ts = float(np.interp(t, GEN_X, GEN_T))
        run_rife(fa, fb, ts, dst)
        A_, B_ = small(fa), small(fb)
        full = motion(A_, B_)
        if full < 0.3:          # nearly static: timing can't be measured, keep it
            return
        got = motion(A_, small(dst)) / full
        if abs(got - t) <= 0.03:
            return
        # one correction step using the local slope of the typical curve
        slope = np.interp(ts + 0.01, GEN_T, GEN_X) - np.interp(ts - 0.01, GEN_T, GEN_X)
        slope = max(slope / 0.02, 0.3)
        ts2 = float(np.clip(ts + (t - got) / slope, 0.01, 0.99))
        tmp = dst + ".2.png"
        run_rife(fa, fb, ts2, tmp)
        got2 = motion(A_, small(tmp)) / full
        if abs(got2 - t) < abs(got - t):
            os.replace(tmp, dst)
        else:
            os.remove(tmp)

    done = 0
    with cf.ThreadPoolExecutor(max_workers=workers) as ex:
        for _ in ex.map(interp, jobs):
            done += 1
            if done % 25 == 0 or done == len(jobs):
                log(f"{name}: built {done}/{len(jobs)}", logf)

    cmd = [ff, "-v", "error", "-y", "-framerate", meta["rate"], "-i", os.path.join(out_frames, "%06d.png")]
    if meta["audio"]:
        cmd += ["-i", path, "-map", "0:v", "-map", "1:a", "-c:a", "copy"]
    cmd += ["-c:v", "prores_ks", "-profile:v", "3", "-vendor", "apl0", "-pix_fmt", "yuv422p10le",
            "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", out_path]
    subprocess.run(cmd, check=True)
    shutil.rmtree(tmp, ignore_errors=True)
    secs = round(time.time() - t0)
    log(f"{name}: wrote {out_path} in {secs}s", logf)
    if resolve_bin:
        resolve_import(out_path, resolve_bin, project, logf)
    return {"clip": path, "result": "fixed", "output": out_path, "summary": pl["summary"],
            "kept_frames": copies, "rife_frames": len(jobs), "seconds": secs}


def main():
    ap = argparse.ArgumentParser(description="Even Reel 2: render cadence-fixed copies of clips")
    ap.add_argument("clips", nargs="+")
    ap.add_argument("--out", help="output folder (default: next to each clip)")
    ap.add_argument("--strength", type=float, default=100)
    ap.add_argument("--model", default="rife-v4.6")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--log", default=os.path.join(HERE, "last_run.txt"))
    ap.add_argument("--json", help="write a JSON summary here")
    ap.add_argument("--resolve-bin", help="import finished files into this bin of the open Resolve project")
    ap.add_argument("--project", help="only import while this Resolve project is open")
    a = ap.parse_args()
    if a.out:
        os.makedirs(a.out, exist_ok=True)
    results = []
    for c in a.clips:
        try:
            results.append(render_clip(c, a.out, a.strength, a.model, a.workers, a.log, a.resolve_bin, a.project))
        except Exception as e:  # keep going with the other clips
            log(f"{os.path.basename(c)}: FAILED {e}", a.log)
            results.append({"clip": c, "result": "failed", "error": str(e)})
    if a.json:
        json.dump(results, open(a.json, "w"), indent=1)
    fixed = sum(r.get("result") == "fixed" for r in results)
    clean = sum(r.get("result") == "clean" for r in results)
    failed = sum(r.get("result") == "failed" for r in results)
    log(f"all done: {fixed} fixed, {clean} already clean, {failed} failed", a.log)


if __name__ == "__main__":
    main()
