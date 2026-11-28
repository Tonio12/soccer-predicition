# Soccer Predictions brand assets

Identity: the blue rounded-diamond mark with a headset and amber signal waves, on white.
`logo-source.png` is the single master; every other icon is exported from it by
`build_logo_assets.py` (`python3 assets/brand/build_logo_assets.py`, needs Pillow and numpy).
The script removes the white background by unmixing against the logo's three flat colours, so
the transparent mark has clean edges on any surface.

## Exports

In `../images/`:
- `brand-app-icon.png`, `icon.png`: 1024 × 1024 opaque; `brand-app-icon.png` is the one app.json uses.
- `brand-logo.png`: 512 × 512 on white. `brand-mark.png`: transparent mark.
- `android-icon-foreground.png` (inside the 66% safe zone), `-background.png` (flat white),
  `-monochrome.png` (white silhouette).
- `splash-icon.png`: transparent mark; the splash colour is set in app.json.
- `brand-favicon.png` (64), `favicon.png` (48): white rounded tile so the dark-blue mark reads on dark tabs.

In `../../public/` (served at the site root by the static web export, linked from `app/+html.tsx`):
- `favicon.ico` (16/32/48), `favicon-16x16.png`, `favicon-32x32.png`, `apple-touch-icon.png` (180).
- `icon-192.png`, `icon-512.png`, `icon-maskable-512.png`, `manifest.webmanifest`.

## Notes

The operating system supplies app-icon corner masks, so native icons stay square and opaque.
Launcher icon and native splash changes need a new native build; Expo Go does not show them.
