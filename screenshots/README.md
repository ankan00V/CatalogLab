# Screenshots

This folder holds the visual assets referenced by the main `README.md`.

The following files are expected here:

| File | What it is | How to capture |
|---|---|---|
| `landing-page.png` | Static screenshot of the animated intro page (page 1 of the report), captured after the animation has finished playing | Open the .pbix in Power BI Desktop, navigate to page 1, wait ~5s for the animation to settle, press F11 for focus mode, then `Win + Shift + S` to crop just the canvas |
| `dashboard.png` | Static screenshot of the analytical dashboard (page 2) | Same flow, on page 2 |
| `animation.gif` | A short loop (5–10 s) showing the landing-page animation playing in real time, ideally followed by the page transition to the dashboard | Use [ScreenToGif](https://www.screentogif.com/) on Windows, frame the canvas tightly, capture at 20–30 fps, export with adequate compression |

## Image guidelines

- **Crop tightly to the canvas** — no Power BI chrome (ribbon, panels, tabs)
- Recommended resolution: at least **1920×1080** for PNGs
- Keep the GIF under **5 MB** so GitHub renders it inline; if it gets larger, consider trimming the loop or reducing fps
