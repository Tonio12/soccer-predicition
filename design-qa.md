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

## Update after builder feedback (partial)
- Cause of "I only see matches": the builder sat inside a bottom-aligned sheet with no scroll area, so a tall form was clipped from the top and only the lower part (match pins, preview, Start) was visible. Fixed: the sheet now scrolls, with Start pinned under it. Markets and leagues render at once from static lists.
- Plain wording replaces "validated/unvalidated" in the builder, picks, match detail and campaign legs ("Tested on past results" / "Early estimate: not enough past results to trust yet"). API field names are unchanged.
- Start now says why it is off; the preview shows loading, failed (with retry) and "can't reach target" states. Stale prices are named as the reason when that is the cause.
- Checks after these changes: typecheck clean, `npm test` 23 passed, pytest 220 passed. The web export and a rebuilt API container were run, and the preview endpoint answered against the real database.
- NOT verified: the full browser walk-through (create a campaign, day board, open a leg, replay) after the fix. The last screenshot only showed the Campaigns screen still loading, because `/v1/matches` takes about 25 seconds. The sheet fix itself was not re-screenshotted.
