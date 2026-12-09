# Even Reel 2

Even Reel 2 renders fixed copies of AI video clips with uneven frame timing. It uses the same analysis as [Even Reel](https://github.com/davidasher1122-creator/even-reel), but builds the in-between frames with **RIFE**, a neural frame interpolator running on the Mac's GPU, instead of Fusion's optical flow. The result is a new ProRes file per clip, dropped straight into an "Even Reel 2" bin in Resolve.

Use Even Reel 2 when you want the best quality and a finished file. Use Even Reel (v1) when you want a quick, adjustable fix that lives on the clip in your timeline.

## The problem it solves

AI video often has uneven frame cadence: the gaps in time between frames aren't equal. Some frames arrive early, some repeat, and some are blends of two moments, so motion that should be smooth judders. Even Reel 2 measures where each frame really sits in time, keeps every original frame that already lands in the right place, and builds the rest with RIFE.

## v1 vs v2

| | Even Reel (v1) | Even Reel 2 |
| --- | --- | --- |
| In-between frames | Fusion optical flow | RIFE neural interpolation (GPU) |
| Output | Live Fusion comp on the clip | New ProRes 422 HQ file, imported into a bin |
| Adjust after applying | Strength and motion blur sliders | Re-render |
| Fine detail and frame edges | Can smear or warp | Much sharper |
| Install size | About 200 MB | About 700 MB |

Test results on the Happy Wan clip: jitter 39.9% → 5.6% with v1 and 3.8% with v2; when rebuilding a real frame from its neighbours, bottom-edge error was 3.21 with v1's best setting and 1.89 with v2. On the MiniMax clip, jitter 18.7% → 14.7% (v1) and 12.2% (v2).

## What it detects and fixes

| Problem | What you see | Seen in (Dec 2026 tests) |
| --- | --- | --- |
| Repeating stutter cycle | Motion lurches every Nth frame | Happy Wan (4-frame cycle) |
| Duplicate frames | A frame repeats and the moment is lost | MAGI-2 (every 25 frames at 25 fps) |
| Stuck frame | A frame repeats, then the next one jumps ahead | Seedance 2.5 |
| Blended frames | Double-exposure frames from a frame-rate conversion | Wan 2.6 (30 fps) |
| Periodic jumps | A small jump at a fixed interval | MiniMax H3 (every 24 frames) |
| None | Smooth motion | Kling 4.0, Grok, Omni Flash 1.2 (left alone, no file written) |

## Requirements

| Item | Detail |
| --- | --- |
| Computer | Apple Silicon Mac (tested on M5 Max). Windows is not supported yet |
| Editor | DaVinci Resolve Studio (tested on 21.2), with external scripting allowed (the default) |
| Python | Python 3 built into macOS (`/usr/bin/python3`) |
| Disk space | About 700 MB, plus room for the ProRes renders |
| Internet | Once, during installation (Python packages and the RIFE download) |

## Installation

1. Download this repository (**Code → Download ZIP**, or `git clone`).
2. In Terminal, from the repository folder, run:

   ```
   bash install.sh
   ```

   It creates `~/EvenReel2` with its own Python environment, downloads [rife-ncnn-vulkan](https://github.com/nihui/rife-ncnn-vulkan) (about 440 MB), and adds **Even Reel 2** to Resolve's Scripts menu.
3. Restart Resolve.

Even Reel 2 installs alongside Even Reel (v1); they don't share files.

## Using it

1. Select one or more clips in the **Media Pool**. With nothing selected, it uses the clip under the playhead.
2. Choose **Workspace → Scripts → Even Reel 2**.
3. Keep working. Each clip renders in the background at full speed and appears in the **Even Reel 2** bin when it's done. Files are saved in an `Even Reel 2` folder next to each original, named `<clip>_ER2.mov`.

Once started, a render runs to the end, even if you close Resolve. If Resolve is closed or you switch projects before a clip finishes, the file is still written; import it from the `Even Reel 2` folder. Clips with no timing problem are skipped, and no file is written.

Progress and results are logged in `~/EvenReel2/last_run.txt`. A 15-second 720p clip takes about 30–90 seconds on an M5 Max.

### Command line

```
~/EvenReel2/venv/bin/python ~/EvenReel2/er2.py CLIP.mp4 [CLIP2.mp4 ...] [--out FOLDER] [--strength 100]
```

`--strength` (0–100) blends between replacing only the bad frames (0) and full timing smoothing (100).

## How it works

1. **Analyze.** `analyze.py` measures motion between frames with optical flow, labels every frame (clean, duplicate, stuck, blended, jump), tests for a repeating stutter cycle, and computes where each output frame should sit in time, using only clean frames as sources.
2. **Keep or build.** Where an output frame lands on an original frame, the original is copied untouched. Otherwise RIFE builds it from the two clean frames on either side.
3. **Timing correction.** RIFE doesn't move linearly with its time step (asked for 25% of the way between frames, it lands near 15%). Every built frame is measured and, if it's off by more than 3%, rebuilt once at a corrected time step.
4. **Write.** Frames are encoded to ProRes 422 HQ (10-bit) at the source frame rate and length, with any audio copied over, then imported into Resolve.

## Tips and limits

- **Use raw generator output.** Upscaling or re-encoding first can hide or add patterns.
- **Very fine, backlit detail** (thin stray hair against a bright background) is hard for any interpolator. v2 is better than v1 here but not perfect.
- **Small corrections only.** Frames move by about one frame at most; it can't repair large skipped chunks.
- **Not for deliberate choppiness** such as stop-motion looks.

## Troubleshooting

| Problem | Fix |
| --- | --- |
| Not in the Scripts menu | Restart Resolve; check `Even Reel 2.py` is in `Fusion/Scripts/Utility` |
| Nothing happens | Check `~/EvenReel2/last_run.txt` and `~/EvenReel2/last_error.txt` |
| File written but not in the bin | Resolve was closed or the project changed; import it from the `Even Reel 2` folder. If it keeps happening, set Preferences → System → General → External scripting using: Local |
| "RIFE is not installed" | Run `bash install.sh` again |

## Credits

Frame interpolation by [RIFE](https://github.com/hzwer/Practical-RIFE) (Huang et al.), via [rife-ncnn-vulkan](https://github.com/nihui/rife-ncnn-vulkan) by nihui, downloaded at install time and subject to its own license. Video encoding by FFmpeg via [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg).

## License

MIT for the Even Reel 2 code. See [LICENSE](LICENSE).
