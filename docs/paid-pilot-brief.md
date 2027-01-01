# Institutional workflow pilot brief — quote template

**Status: internal draft. This is not a live offer, price list, or promise that a hosted service is available.** HSA has no production-approved Hebrew/Aramaic analyzer, no real published audit, and no hosted institutional workspace. Do not accept customer data or payment under this draft.

## Purpose

Explore whether a bounded workflow helps one institution organize review work, prepare replayable packages, and train staff on the current evidence process. Any pilot is for workflow evaluation. It is not a halakhic opinion, practical *psak*, independent public review, or validation that an automated reading is correct.

## Proposed scope to quote

Complete these fields with the institution before making an offer:

| Item | Agreed scope |
| --- | --- |
| Institution and sponsor | [name; disclose conflicts or funding] |
| Pilot dates | [start date] to [end date] |
| Delivery mode | [assisted self-hosting / hosted only after hosting and security approval] |
| Participants | [number of seats and permitted roles] |
| Included work | [workflow setup, onboarding, support hours, and export/replay exercises] |
| Materials | [synthetic fixtures or specifically identified, rights-cleared customer materials] |
| Usage limits | [runs, storage, compute, and any other limits] |
| Price and payment schedule | [owner decision required; leave blank until approved] |

The initial pilot should use synthetic fixtures or customer materials whose use, processing, and retention have been cleared in writing. Do not include publisher text, translations, or source feeds whose exact rights do not permit the proposed use. Public access to a text does not grant commercial reuse rights.

## Candidate deliverables

Include only items that exist and have passed the required readiness review when the quote is approved:

1. A short workflow scope and setup record, including the selected delivery mode and pinned tool versions.
2. A bounded onboarding session and the agreed number of support hours.
3. A replay exercise against an approved synthetic fixture or rights-cleared input, with the input identity, tool versions, result, and known limits recorded.
4. A closeout note listing workflow issues, unresolved requirements, and any proposed next step.

These deliverables do not establish semantic accuracy, completeness of a work's claim inventory, correct attribution, or a correct halakhic conclusion. Do not represent a replay report as a source-reading certificate or ruling.

## Exclusions and independence

- No paid finding, favorable result, reviewer selection, queue priority, editorial veto, or guaranteed publication.
- No practical *psak*, legal advice, production analyzer approval, or independent public audit unless a separate, approved process and all existing publication gates are satisfied.
- Public methodology, published evidence, replayable results, citations, and corrections remain available without payment and are released under the same gates for funded and unfunded work.
- Label private institution drafts as customer work and keep them separate from HSA's public audit record. A customer may submit evidence or a response but cannot choose, suppress, or rewrite an HSA finding.
- Do not place customer text or confidential materials in a public repository, report, training set, or hosted system without explicit rights and handling approval.

## Owner decisions required before any sale

1. **Offer and price:** choose the customer profile, pilot duration, fixed price or quote method, payment schedule, included seats and usage, and what happens when limits are reached.
2. **Support:** define hours, response target, escalation path, and the support that is not included.
3. **Delivery and security:** decide whether a self-hosted assisted pilot is feasible. A hosted option requires a reviewed security design, access controls, backup and incident responsibilities, and an operational owner; this brief does not claim those controls exist.
4. **Data handling:** specify what may be submitted, where it is stored, who can access it, retention and deletion dates, backup deletion, export format, and behavior at pilot end. Do not accept confidential material before these rules are approved.
5. **Materials and rights:** assign ownership and permitted use for customer submissions and derived metadata; identify the exact source works, editions, languages, and licenses; obtain written permission where required. Do not treat HSA's code license as a license for third-party texts.
6. **Cancellation and refunds:** set cancellation windows, refund conditions, and treatment of unused usage or prepaid support.
7. **Contact and contracting:** provide an approved private inquiry route and identify who can approve and sign the agreement. No contact route or contract is established by this template.
8. **Editorial controls:** confirm sponsor/conflict disclosures, reviewer independence, public release criteria, and the correction/appeal path before any funded work could affect public HSA output.

Do not send this as a quote until the blank commercial, data, security, rights, and contact decisions are resolved and the proposed deliverables are verified as available. Any paid service must fund workflow capacity only; payment cannot alter evidence standards, findings, reviewer assignment, or publication decisions.

## Synthetic compute rehearsal — not a quote

One repeat run of the current synthetic Rattle pipeline on local x86-64 Debian completed all five stages against the 42-root manifest and printed `RATTLE_RESULT=PASS`. It used the synthetic library-gap fixture, the final compiler SHA-256 `1bb0df99196b8097108c8aef5fb6a3d83ae45270cb336a9be9ff5105d8d2e1f7`, and manifest SHA-256 `c233688dd1e65066cdc422a5fcb061338556c07df7b0d6111654b7adceb89e01`.

| Measurement | Observed value |
| --- | ---: |
| Wall time | 73.768 s |
| Child CPU time | 73.120 s (69.990 s user, 3.130 s system) |
| Peak child RSS | 625,896 KiB |
| Temporary run output | 175,889,388 bytes across 4,935 files |

This was one repeat run after an earlier successful run on the same host. It is not a cold-start benchmark, hosted-service measurement, SLA, customer-data rehearsal, or cloud bill. Temporary proof output is not a retention requirement. Do not use these figures to set a customer price by themselves.

For internal quote modeling, fill in actual rates and work estimates only after the delivery design is approved:

```text
direct pilot cost = (setup hours + onboarding hours + support hours) × loaded labor rate
                  + seats × pilot months × seat/hosting rate
                  + runs × measured CPU seconds per run × provider compute rate
                  + retained GB-months × provider storage rate
                  + network/export, security, backup, and payment-processing costs
```

Still to measure before a quote: setup and onboarding hours, support hours per institution, cold and warm runs across representative synthetic fixtures, retained package/export size, hosting and backup design, seat administration, and incident responsibilities. Keep price and scope blank until the owner approves those decisions.
