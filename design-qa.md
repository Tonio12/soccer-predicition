# Visual QA: dark gradient direction

final result: partial, not a full visual QA pass

Direction: dark deep-teal gradient, glass cards, mint accent, floating pill tab bar (October 2026).
Reference was a screenshot of a sports-scores app used as direction only; no names or assets copied.

## Verified (web export, 390 x 844 viewport, built-in browser)
- Home: gradient background, header, league badge row, hero banner, floating pill bar with the active tab expanded. League row filtered after data loaded.
- Campaigns list and the new-campaign builder sheet: free target input, quick picks, days stepper, market chips, league chips, pin list, preview panel, start button. After the first look I fixed pinned-match rows that clipped long names and de-duplicated fixtures the catalog lists twice.
- Win celebration (gallery route): trophy or check springs in, confetti bursts, odds count up, crests appear, scrim readable after raising its opacity.
- Code: `npm run typecheck`, `npm test` and `npx expo export --platform web` pass.

## Not verified
- Preview panel with real slips: the running API container is the old build and has no `/v1/campaigns/preview`, so only the "preview unavailable" fallback was seen. Backend preview behaviour is covered by pytest.
- Picks, match detail and Account screens were not screenshotted after the retheme; they inherit tokens and the new MatchCard.
- Campaign detail, day board, hero and track were not individually restyled or screenshotted.
- Native iOS/Android rendering, large text, small viewport, reduced motion and the leg-won tick burst on a real won leg.
- `/v1/matches` took about 25 seconds on the old container, so loading skeletons show for a long time; this is a backend performance issue, not changed here.
- Screenshots were viewed in the pane but not saved to `.local/ui-qa`.
