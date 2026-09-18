# Soccer Predictions brand assets

Identity: ivory football-pitch mark with a central ball, on forest green. The app name remains Soccer Predictions. Built-in imagegen produced the master artwork and the Matchday Journal stadium photograph; platform exports are resized from the masters.

## Files

- `../images/brand-icon-master.png`: original generated full-bleed square master.
- `../images/brand-app-icon.png`: 1024 × 1024 opaque app icon; configured in app.json.
- `../images/brand-logo.png`: 512 × 512 reusable solid logo.
- `../images/brand-favicon.png`: 64 × 64 web favicon; configured in app.json.
- `../images/matchday-journal-stadium.png`: sunset stadium artwork used by Home.

Transparent/adaptive/splash exports are pending cleanup authorization; rejected noisy imagegen variants are not product assets.

## Generation prompts

Icon art direction: full-bleed forest-green square; centered ivory football pitch and ball symbol; no text, no rounded outer mask, no small lettering. Clear sports identity and readable silhouette.

Stadium art direction: landscape football stadium at sunset, crowd in the foreground, dark left area for editable white Home heading, forest-green turf and warm sky, no UI or added text.

## Implementation notes

The operating system supplies app-icon corner masks. Keep the iOS source square and opaque. Launcher icon and native splash changes require a new native build; Expo Go is not a native launch-branding verification environment. Existing assets remain in place for reference.
