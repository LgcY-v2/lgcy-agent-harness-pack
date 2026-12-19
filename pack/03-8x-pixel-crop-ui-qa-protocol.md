# Protocol: 8x Hard-Pixel Crop QA & Blind Keep Tests

In controlled testing on 1-pixel UI shifts:
- Full-window 1x stills: frontier models caught **1 of 36** shifts (35 missed).
- 8x nearest-neighbor hard-pixel crops: Opus caught **11 of 12** with **0 false alarms**.

## Rules to Enforce Before Shipping Any UI
1. **Capture at 100% AND 125% display scaling** in both Day and Night modes.
2. **Use 4 CSS px multiples** for small sizes and gaps so edges land on whole device pixels (4, 5, 6, 8) across 100%, 125%, 150%, and 200% DPI. Never mix CSS `border`, `box-shadow`, and SVG stroke hairlines side by side.
3. **Measure ink-to-edge gaps directly**; CSS bounding boxes hide optical typography and stroke shifts.
4. **Rest + 300ms animation check:** Capture the last moving frame and diff it against the resting frame 300ms later to catch text snapping sharp when Chromium drops `will-change: transform` or resets a layer.
5. **Blind Keep Test:** Strip labels from Before and After at identical crop and scale, hand both to a fresh model that did not write the code. If it cannot pick the winner in 3 seconds, revert.

## Runnable Companion (`03-8x-pixel-crop-ui-qa.py`)
Zero-dependency stdlib PNG support (uses Pillow automatically when installed):

```powershell
# 8x nearest-neighbor crop of a suspicious region (X,Y,W,H)
python pack/03-8x-pixel-crop-ui-qa.py crop shot.png --box 120,40,64,32 --scale 8 -o crop8x.png

# Rest vs +300ms settle diff (JSON pixel delta + side-by-side 8x diff PNG)
python pack/03-8x-pixel-crop-ui-qa.py diff rest.png settle300ms.png --box 120,40,64,32 -o settle_diff.png

# Unlabeled randomized A/B pair for blind fresh-eyes review
python pack/03-8x-pixel-crop-ui-qa.py blind before.png after.png --box 120,40,64,32 -o blind_ab.png --key-out blind_key.json
```
