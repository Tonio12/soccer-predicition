# Design QA — implementation awaiting browser verification

Source visual truth: `assets/concepts/saas-home/05-home-team-badges.png`.
Implementation: Expo app at `http://localhost:8082`, Home route.
Intended viewport: 390 × 844, plus 320px and desktop checks.
State: labeled demo fallback and live catalog when supplied.

## Evidence

- TypeScript check passed.
- Ten combination tests passed, including distinct fixtures, multiplied prices, withheld/missing fixtures, invalid odds and mixed providers.
- Expo production web export succeeded with all routes, fonts and the generated stadium image bundled.
- Implementation screenshot: not yet captured. The in-app browser control tool is unavailable; permission to use Playwright fallback has been requested.
- Full-view and focused comparisons: pending. No density normalization or measured fidelity claims are made.

## Required visual checks

- Typography: verify Inter body/market text and Barlow Condensed heading, wrapping and tabular odds.
- Layout: compare badge placement, card grouping, responsive wrapping, photo crop and bottom safe area.
- Colors: verify the new light semantic palette and interaction contrast.
- Assets: inspect generated stadium image in its slot and paired team badges.
- Content: verify catalog/combination states, visible demo labels and campaign labeling.
- Interactions: Home → combination → match; save → Account → Saved; Campaigns tab; plan and timezone persistence; keyboard focus.

## Known limitations

Plan controls remain a local preview; no subscription billing or entitlement enforcement was added. Home uses the existing API combination and an explicitly fictional offline combination. No live campaign progress is fabricated; day-three progress is labeled demo.

final result: blocked
