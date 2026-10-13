# Soccer Predictions

Read `SOCCER_DESIGN_SYSTEM.md`, including its selected implementation section.

- Work in this project, not CiphraVaults.
- Selected direction (October 2026, replaces the light editorial theme): dark deep-teal gradient with glass cards, mint accent and a floating pill tab bar. `assets/concepts/matchday-journal.png` is the superseded light concept.
- Tokens live in `src/theme/tokens.ts`. Import semantic tokens; do not scatter colors and typography.
- Dark gradient theme is active (`colorNight`, `gradient`, `glass` in `src/theme/tokens.ts`). Headings use Barlow Condensed; body uses Inter. The light palette stays in tokens for reference only.
- Primary navigation: Home, Picks, Campaigns, Account. Saved remains under Account.
- Reuse existing Expo Router, API, catalog, saving and settings infrastructure.
- Preserve demo labeling. Never claim that preview plans are paid entitlements or that fictional figures are real model results.
- Combined decimal odds are the product of valid legs from distinct matches. Do not silently drop a leg or invent a daily combination.
- Run `npm run typecheck`, `npm test`, and an Expo web export for changes to the shared UI.
