# Soccer Predictions

Read `SOCCER_DESIGN_SYSTEM.md`, including its selected implementation section.

- Work in this project, not CiphraVaults.
- Selected source: `assets/concepts/saas-home/05-home-team-badges.png`.
- Tokens live in `src/theme/tokens.ts`. Import semantic tokens; do not scatter colors and typography.
- The user selected the light editorial theme. Home heading uses Barlow Condensed; body uses Inter.
- Primary navigation: Home, Picks, Campaigns, Account. Saved remains under Account.
- Reuse existing Expo Router, API, catalog, saving and settings infrastructure.
- Preserve demo labeling. Never claim that preview plans are paid entitlements or that fictional figures are real model results.
- Combined decimal odds are the product of valid legs from distinct matches. Do not silently drop a leg or invent a daily combination.
- Run `npm run typecheck`, `npm test`, and an Expo web export for changes to the shared UI.
