# Matchday Journal visual QA

final result: blocked

Selected source: assets/concepts/matchday-journal.png (853 × 1844 raster, conceptual 390 × 844 viewport).
Native implementation: .local/journal-qa/home.png (iPhone 16 Pro screenshot 1206 × 2622; view_image may display resized).
Comparison: .local/journal-qa/comparison.png. Source and implementation placed in one input; native system chrome cropped approximately. This is a composition comparison, not a pixel-exact viewport comparison.

Confirmed: condensed brand/header typography, forest-green actions, warm canvas, sunset stadium asset and editable heading/date, thinner bottom navigation. Bookmark shortcut replaces the mock's unsupported notification bell. Real current data is required for combination rows and campaign progress.

P1 blocker: simulator catalog requests settle into failure, so the populated Home state cannot be compared to the selected reference. Do not substitute invented selections to pass visual QA. A direct API request previously returned 259 bundles after 20 seconds, but that did not establish native connectivity.
P2 fixed in code after first capture: shorten the oversized failure copy; remove fixed button height and single-line labels so large text can wrap. Recapture still required.
P2 verification outstanding: settled Picks, Campaigns, Account, saved and match detail routes, small viewport, large text, native gestures and reduced motion. Navigation/animations are implemented but not interaction-verified.

Code checks: TypeScript passed, 10 existing frontend tests passed, Expo web export passed before the last small accessibility edits. Final checks recorded in .local/journal-qa.

No full visual QA pass is claimed. Native launch branding requires a rebuilt application; Expo Go does not provide a representative app launch/icon test.
