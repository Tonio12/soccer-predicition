# Soccer Prediction App — Design System

Version: 2.0 · Status: implementation specification

## Selected implementation — September 2026

September 16 update: user selected Matchday Journal option 1 for the app-wide redesign. The source is `assets/concepts/matchday-journal.png`. Home now uses a sunset stadium with editable white heading, open selection rows, a compact campaign continuation and real upcoming fixtures. Keep the existing four destinations, source-backed probability/odds labels, and preview-plan honesty. Warm canvas #FAFBF9, forest-green accents, and Barlow Condensed on Home with Inter elsewhere. Tab/save motion is brief and respects reduced motion; sheets and native stack transitions also respect that preference.


The current visual source is `assets/concepts/matchday-journal.png`. This section supersedes older assumptions below where they conflict.

- Product: mobile subscription soccer analytics with daily multi-match combinations, individual picks, and rollover campaigns. Additional markets include corners, shots and goal kicks when supplied by the data source.
- Dark gradient theme is now active (October 2026, replacing the light editorial theme). Use `color` in `src/theme/tokens.ts`; it aliases `colorNight`. Page background is the `gradient.screen` deep-teal-to-near-black fade, cards are `glass` surfaces, the accent is mint (`#3FD3C0`) with dark ink on it, navigation is a floating pill bar where the active tab expands. Barlow Condensed for headings, Inter for body. The light palette is kept for reference.
- Navigation: Home, Picks, Campaigns, Account. Saved predictions remain accessible from Account. Existing match routes and API integrations remain in use.
- Home: compact brand and plan preview badge, heading/date, short stadium image, combination with paired team badges, individual market labels and decimal prices, analysis action, campaign summary.
- Multiply individual prices to obtain combined odds; never treat the target as the actual quoted price. Never silently omit an invalid leg. A combination requires distinct matches and compatible bookmaker prices. Display an unavailable state if the supplied combination is invalid or missing.
- Plans are still preview settings, not authenticated subscription entitlements. No payment integration was added. Demo prices, statistics, and campaign progress must remain labeled.
- Do not invent history or model reliability to fill the design. Demo samples live in `src/data/homeDemo.ts`; live Home content comes from the catalog API.
- Use responsive text wrapping, at least 44px interaction targets, safe-area-aware bottom navigation, and a centered reading column on wide screens.


## Instructions for Cursor

Read this file before creating or changing UI for the soccer prediction app. Treat it as the source of truth for visual tokens, component behavior, and screen composition. Explicit user instructions take precedence.

Use the project's existing framework, routing, and styling conventions. Define the tokens centrally and reuse semantic components. Do not scatter raw colors, spacing values, or duplicate match-card markup across screens. Do not introduce a new component library unless the existing project needs one.

This specification describes a new soccer product. The surrounding CiphraVaults project is unrelated; do not change its existing screens or branding without an explicit request. When implementing, establish the soccer app's location first.

Product assumptions: mobile-first, pre-match soccer predictions and transparent analysis. Working product label: “Soccer Predictions”; the final brand name is undecided. Subscriptions, multi-market selections and campaigns are part of the product direction. Current plan controls are a preview; payment processing and entitlement enforcement remain unimplemented.

## 1. Product character

Build a focused sports analytics experience: light surfaces, clear numbers, forest green accents, and generous separation between matches. A person should quickly find a match, understand the predicted outcome, inspect its reasoning, and save it.

- Prioritize match identity, kickoff or live status, and prediction in that order.
- Use an editorial sports aesthetic with compact information groups and readable labels.
- Keep decorative elements subordinate to match information.
- Use flat surfaces and subtle borders. Avoid glass effects, neon glows, gradient text, oversized hero banners, and ornamental charts.
- Never present a model prediction as a guaranteed result.

## 2. Color tokens

The night palette is active. Use semantic tokens from the selected implementation; the light palette remains a reference.

| Semantic token | Dark | Light | Purpose |
| --- | --- | --- | --- |
| `bg.canvas` | `#0B1014` | `#F4F7F8` | Page background |
| `bg.surface` | `#141C23` | `#FFFFFF` | Cards and navigation |
| `bg.elevated` | `#1C2832` | `#EAF0F3` | Menus, dialogs, selected neutral areas |
| `bg.hover` | `#24333F` | `#DCE6EB` | Hovered neutral controls |
| `border.subtle` | `#2A3945` | `#D3DEE4` | Decorative dividers |
| `border.control` | `#718493` | `#657984` | Input boundaries and actionable outlines |
| `text.primary` | `#F3F7FA` | `#14232D` | Headings and important values |
| `text.secondary` | `#B2C0CB` | `#425A68` | Supporting content |
| `text.muted` | `#8C9EAD` | `#526A78` | Metadata and placeholders |
| `accent.primary` | `#4ADE80` | `#146C39` | Primary action and active navigation |
| `accent.onPrimary` | `#082413` | `#FFFFFF` | Text on primary actions |
| `accent.subtle` | `#163B29` | `#DDF5E5` | Selected accent background |
| `status.info` | `#80BFFF` | `#175CA4` | Informational states |
| `status.warning` | `#F4C46A` | `#805500` | Cautions and stale data |
| `status.danger` | `#FF9292` | `#B42332` | Errors and destructive actions |

Charts: home `#80BFFF`, draw `#B6A5F5`, away `#F4C46A` on dark surfaces. For light surfaces use home `#175CA4`, draw `#6941A5`, away `#805500`. These colors encode outcomes, not quality. Label every segment; never rely on color alone. Reserve accent green for selection and primary actions rather than using it to imply certainty.

Validate contrast in rendered UI: at least 4.5:1 for normal text and 3:1 for large text and essential control boundaries. Decorative borders may be lower contrast. Do not use `border.subtle` as the sole identifier of an input.

## 3. Typography

Use Inter where available, falling back to the platform sans-serif stack. Use one font family, sentence case, and tabular numerals for scores, times, percentages, and statistics.

| Token | Size / line height | Weight | Use |
| --- | --- | --- | --- |
| `type.display` | 32 / 40 px | 700 | Occasional overview value |
| `type.h1` | 28 / 36 px | 700 | Page title |
| `type.h2` | 22 / 30 px | 650 | Section title |
| `type.h3` | 18 / 26 px | 600 | Card or panel title |
| `type.body` | 16 / 24 px | 400 | Explanations and input text |
| `type.bodySmall` | 14 / 20 px | 400 | Supporting text |
| `type.label` | 14 / 20 px | 600 | Buttons, tabs, field labels |
| `type.caption` | 12 / 16 px | 500 | Short metadata only |
| `type.score` | 32 / 40 px | 700 | Match score |

Use rem equivalents on web and respect system text scaling on native platforms. Do not place essential explanations in caption text. Avoid uppercase paragraphs. Allow team names to wrap to two lines before truncating, and expose full names accessibly.

## 4. Layout and geometry

- Spacing scale: `4, 8, 12, 16, 20, 24, 32, 40, 48, 64` px. Use 16 px inside mobile cards, 20–24 px inside desktop panels, and 24–32 px between sections.
- Radii: 8 px inputs and small controls, 12 px buttons and nested panels, 16 px cards and dialogs, full pill only for chips and status badges.
- Borders: 1 px by default. Selected controls use an accent border plus another cue such as a checkmark or weight change.
- Shadows: none on ordinary cards; overlays may use `0 16px 48px rgba(0,0,0,0.28)`.
- Icons: one consistent outlined set, 20 px in controls, 24 px in navigation, approximately 1.75–2 px stroke. Do not mix emoji and interface icons.
- Team crests: 32 px on match cards, 48–64 px in match headers. Use authorized assets when supplied; use a neutral initials shield when unavailable.
- Layer order: base 0, sticky headers 10, navigation 20, backdrop 40, dialog 50, toast 60.

| Viewport | Layout |
| --- | --- |
| Below 768 px | Single column, 16 px page gutters, bottom navigation |
| 768–1199 px | 24 px gutters, top navigation, up to two match-card columns |
| 1200 px and above | 240 px sidebar, 32 px content gutters, centered content up to 1200 px |

On wide match-detail screens, use a flexible main column and a 320 px supporting column. At smaller widths stack prediction, explanation, and supporting statistics in reading order. Never force horizontal page scrolling at 320 px. Horizontally scrollable date strips may scroll within their own region.

Bottom navigation must account for safe-area insets. Add matching content padding so it cannot cover the final item. Maintain the same destination labels across layouts.

## 5. Shared controls

### Buttons

- Primary: solid accent background with `accent.onPrimary` text. One dominant primary action per panel.
- Secondary: elevated surface, control border, primary text.
- Tertiary: transparent background with a clear text label.
- Destructive: danger-colored label and explicit action wording; only use for destructive operations.
- Default height 48 px, compact height 40 px with at least a 44 px touch target. Horizontal padding 16 px; icon-to-label gap 8 px.
- States: default, hover, pressed, focus-visible, disabled, loading. Loading retains width and an accessible action label. Disabled controls must not respond to activation.
- Focus ring: 2 px accent with 2 px offset; ensure it remains visible on accent-colored controls using a contrasting inner separation.

### Inputs and search

Use persistent labels, 48 px minimum height, 12–16 px horizontal padding, and visible control boundaries. Placeholder text is an example, not the label. Show errors below the field with an icon and specific correction. Search includes a clear action and an explicit no-results state.

### Filters and tabs

Use filter chips for league and match status. Use tabs only for mutually exclusive views of the same content. Selected filters show both changed styling and a check or clear selected state. Date filters include Today and calendar selection; accessible labels include the complete date.

### Dialogs and notifications

Use a bottom sheet on small screens and a centered dialog on larger screens for short filter or selection tasks. Trap focus, provide a close control, support Escape, and restore focus on dismissal. Toasts confirm short actions such as “Prediction saved”; persistent errors belong near the affected content. Announce feedback to assistive technology without moving focus unnecessarily.

## 6. Soccer components

### MatchCard

Order: league and match status → teams and kickoff/score → prediction summary → save action.

- Show both team names and crests, with an unambiguous home/away order.
- Scheduled: show localized kickoff time and date where needed.
- Live: show “Live”, current score, and match minute if provided. Do not animate continually.
- Finished: show “Full time” and final score. Postponed and cancelled must have explicit text labels.
- Prediction summary: “Home win · 52% model probability”, not “52% guaranteed”.
- Make the match-title region a link. Keep Save a separate sibling button; do not nest a button inside a card link.
- Save must have an accessible label such as “Save Arsenal vs Chelsea” and expose its toggled state.

### MatchHeader

Display competition, kickoff date/time, venue when available, both teams, and score or kickoff. Treat venue as optional metadata. Preserve full team names on detail screens.

### OutcomeProbability

Display a segmented bar plus three labeled values: Home win, Draw, Away win. Use a consistent outcome order throughout the app. Store numeric probabilities at full precision and round display values so the displayed total is 100%. Give tiny segments their labels outside the bar. Provide an accessible textual summary.

### PredictionSummary

Show predicted outcome, model probability, prediction generation time, and a route to the explanation. Outcome probability and model reliability are different concepts. Do not invent a “high confidence” badge by applying arbitrary thresholds to the predicted outcome probability. Show confidence or reliability only if the data source supplies a documented definition; expose that definition near the indicator.

### PredictionExplanation

Show 2–4 concise, data-backed factors when available: recent form, home/away performance, scoring patterns, or confirmed squad information. Clearly distinguish unavailable inputs and uncertainty. Never fabricate injuries, lineups, model rationale, or statistical evidence.

### TeamForm

Show the latest five completed matches as labeled W, D, or L chips. Default order: oldest to newest, with a visible “Latest →” label. Each item exposes opponent, date, and score when available. Color supplements the letter.

### StatComparison

Use a central statistic label and aligned home/away values. Include units and sample period. Avoid progress bars when values have no meaningful common scale. Use an em dash and “Unavailable” accessible text for missing values, not zero.

### PredictionResult

Separate the original prediction from the actual outcome. Use “Correct”, “Incorrect”, or “Not evaluated” with an icon and text. Preserve the original prediction timestamp and model version when supplied. Never overwrite a pre-match prediction with updated results.

## 7. Core screens

### Home

Page title and date → optional team/league preferences → today's match summary → upcoming predictions → saved-match shortcut. The first viewport should show a useful match card. Avoid invented performance totals or promotional claims.

### Matches

Search → date strip → league/status filters → grouped match list. Default to Today. Preserve filter state when returning from a match. Show active filters and a clear reset action when no results match.

### Match detail

Match header → three-way probability → prediction explanation → recent form → supporting statistics → prediction metadata. Show Save near the header. Make prediction availability independent of whether the match itself is available.

### Saved

Saved matches with the same MatchCard component. Default order is nearest upcoming kickoff, then completed matches in a separate section. Removing a saved match gives a brief undo action. Empty state: “No saved predictions yet” with “Explore matches”.

### Profile and preferences

Favorite teams/leagues, timezone/display preferences, notification preferences if supported, and account actions if authentication exists. Do not create nonfunctional settings or account flows.

Primary navigation labels: Home, Picks, Campaigns, Account. Saved is available from Account. Account currently contains preview plan settings, not authenticated billing.

## 8. Data integrity and UI states

- Loading: use static or gently animated skeletons matching the eventual layout; preserve page structure.
- Empty: explain what is missing and offer one relevant action.
- Error: keep usable cached content when possible; show an inline retry action.
- Offline: show a persistent connection indicator and last successful update time.
- Stale data: display the source timestamp and a stale indicator based on the provider's freshness policy; do not invent a universal timeout.
- Missing prediction: “Prediction not available for this match.” Continue showing match information.
- Demo mode: display “Demo data” visibly at screen level. Do not simulate a live feed without labeling it.
- Time: store timestamps in UTC, display in the user's timezone, and expose the timezone on match details. Group dates in that same timezone.
- Performance claims require a measured sample size, date range, metric definition, and source. Do not fabricate accuracy percentages.
- Markets include match outcomes, corners, team shots and goal kicks when supplied. Each selection must identify its team scope and threshold. Settlement rules remain provider-specific.

Suggested data contract:

```ts
type MatchStatus = 'scheduled' | 'live' | 'finished' | 'postponed' | 'cancelled';
type Outcome = 'home' | 'draw' | 'away';

interface Match {
  id: string;
  competition: { id: string; name: string };
  home: { id: string; name: string; crestUrl?: string };
  away: { id: string; name: string; crestUrl?: string };
  kickoffUtc: string;
  status: MatchStatus;
  score?: { home: number; away: number };
  minute?: number;
  updatedAt: string;
}

interface Prediction {
  matchId: string;
  probabilities: { home: number; draw: number; away: number };
  predictedOutcome: Outcome;
  generatedAt: string;
  modelVersion?: string;
  factors: Array<{ label: string; explanation: string; source?: string }>;
  isDemo: boolean;
}
```

Probabilities are finite values from 0 to 1 and must sum to 1 within numeric tolerance. Invalid values must produce an unavailable state, not a plausible fabricated prediction. The UI must tolerate missing optional fields.

## 9. Motion and accessibility

- Use 120 ms for hover/focus transitions, 180 ms for selection, and 240 ms for sheets/dialogs. Favor opacity and small translations.
- Respect reduced-motion preferences; remove nonessential movement and animated skeleton shimmer.
- All functions must work with keyboard navigation, visible focus, and meaningful accessible names.
- Use semantic headings, buttons, links, lists, and landmarks. Follow platform accessibility conventions for native UI.
- Touch targets are at least 44 × 44 px. Never use a tooltip as the only place essential information appears.
- Support 200% text zoom without hiding actions or information.
- Do not announce every live score refresh. Announce meaningful updates politely and allow users to read stable content.

## 10. Implementation and review checklist

1. Confirm the soccer app's directory and existing technology stack.
2. Create semantic theme, spacing, radius, typography, and motion tokens.
3. Implement shared controls and the soccer components above.
4. Create a component gallery showing default, loading, empty, error, selected, disabled, and missing-data examples where relevant.
5. Compose the core screens from those components. Wire visible actions to working behavior; mark demo data clearly.
6. Check layouts at 375 px, 768 px, and 1440 px, plus overflow at 320 px and 200% text zoom.
7. Verify contrast, keyboard operation, focus restoration, long team names, missing crests, postponed games, invalid probabilities, and localized dates.
8. Test probability formatting, timezone date grouping, save/unsave persistence, and navigation/filter restoration where implemented.

Completion means consistent tokens, functional visible controls, readable match information, transparent prediction labels, and all relevant states handled. Do not claim backend integrations or model quality based on a UI prototype.

## Copy-paste instruction for Cursor

> Read SOCCER_DESIGN_SYSTEM.md and use it as the design source of truth for the soccer prediction app. Confirm the app's location before editing the unrelated CiphraVaults product. Inspect the target project's stack, implement reusable semantic tokens and components, then compose the core screens. Use clearly labeled demo data until real match and prediction sources exist. Follow the accessibility, responsive layout, data-integrity, and review requirements in the document.
