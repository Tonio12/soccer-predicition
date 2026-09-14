# Extra markets and campaigns

Source of truth for Phase 7 UI, in addition to `SOCCER_DESIGN_SYSTEM.md`.

## Markets

Core market remains home / draw / away. Additional published markets:

- Total corners over/under (default line 9.5)
- Total shots over/under (default line 22.5)

Goal kicks are modelled only when both historical counts and liquid odds exist; otherwise they stay unpublished.

Copy form: “Over 9.5 corners · 54% model probability”. Never present as guaranteed. Outcome colors are not used for extra markets; use accent only for selection.

Show extra markets on match detail below the 1X2 block. If a market was boycotted, omit it. If the 1X2 pick was boycotted, keep match information and show: “This selection was withheld because market odds were unusually long versus the model.”

## Odds sanity

Do not publish a selection when:

- There is no liquid consensus odds snapshot
- Consensus decimal odds are more than 25% longer than model fair odds (`1 / p`)
- Sharp vs retail implied probabilities disagree by more than 12 percentage points

Log every boycott. Huge “value” is treated as missing information, not a gift.

## Campaigns

A campaign is a sequence of published selections, one per day, in an odds band around 2.00 (default 1.70–2.40 for a 7-day rollover). It is a prediction track, not a bet slip. Status: upcoming, live, won, lost, void. Removing or changing a settled leg is not allowed.

## Access

- Daily: pre-match 1X2 catalog
- Pro: extra markets and campaigns

Store IAP/Stripe can replace the Settings preview control later. Do not take stakes.
