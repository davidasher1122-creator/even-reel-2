# Even Reel 2 - render cadence-fixed copies of clips with RIFE, in the background.
# Workspace > Scripts > Even Reel 2
#
# Select clips in the Media Pool (or park the playhead over a clip) and run it.
# Each clip is rendered to an "Even Reel 2" folder next to the original and
# imported into the "Even Reel 2" bin as soon as it is done. Resolve stays
# usable while it renders; the render keeps going until it finishes.
import os
import subprocess
import time

HOME = os.path.expanduser("~/EvenReel2")
PY = os.path.join(HOME, "venv", "bin", "python")
ENGINE = os.path.join(HOME, "er2.py")
LOG = os.path.join(HOME, "last_run.txt")
BIN = "Even Reel 2"


def get_resolve():
    g = globals()
    if g.get("resolve"):
        return g["resolve"]
    try:
        return app.GetResolve()  # noqa: F821 (provided when run from the Scripts menu)
    except Exception:
        pass
    import DaVinciResolveScript as dvr
    return dvr.scriptapp("Resolve")


def note(msg):
    print("[Even Reel 2] " + msg)
    with open(LOG, "a") as f:
        f.write(time.strftime("%H:%M:%S ") + msg + "\n")


def chosen_clips(proj):
    paths = []
    mp = proj.GetMediaPool()
    try:
        sel = mp.GetSelectedClips() or []
    except Exception:
        sel = []
    sel = sel.values() if isinstance(sel, dict) else sel
    for c in sel:
        p = c.GetClipProperty("File Path")
        if p and os.path.isfile(p):
            paths.append(p)
    if not paths:
        tl = proj.GetCurrentTimeline()
        it = tl.GetCurrentVideoItem() if tl else None
        if it and it.GetMediaPoolItem():
            p = it.GetMediaPoolItem().GetClipProperty("File Path")
            if p and os.path.isfile(p):
                paths.append(p)
    seen, out = set(), []
    for p in paths:  # no duplicates, and never re-fix our own output
        if p not in seen and not p.endswith("_ER2.mov"):
            seen.add(p)
            out.append(p)
    return out


def main():
    res = get_resolve()
    proj = res.GetProjectManager().GetCurrentProject()
    clips = chosen_clips(proj)
    if not clips:
        note("Select clips in the Media Pool, or park the playhead over a clip, then run Even Reel 2.")
        return None
    note("rendering %d clip(s) in the background: %s" % (len(clips), ", ".join(os.path.basename(c) for c in clips)))
    cmd = [PY, ENGINE] + clips + ["--resolve-bin", BIN, "--project", proj.GetName(), "--log", LOG]
    # detached: keeps running even if this script ends or Resolve is closed
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=open(os.path.join(HOME, "last_error.txt"), "w"),
                     start_new_session=True, cwd=HOME)
    note("started; finished clips will appear in the '%s' bin. Progress: %s" % (BIN, LOG))
    return {"clips": clips}


summary = main()
