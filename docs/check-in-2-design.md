# Liwa Legacy — first piece of work

**Technical design, decision logic and worked example | 10 December 2026**

## 1. Problem and scope

Liwa's heritage events introduce visitors to traditional craftsmanship. We are investigating whether artisans and productive families face a recurring difficulty converting interest into personalized post-visit commissions, because customization, available capacity, quotations and delivery commitments may require repeated manual communication. Existing marketplaces and support initiatives already serve local producers; the specific remaining gap has not yet been confirmed by a real maker or buyer.

Target user: a Liwa heritage artisan or productive-family craft maker and a relevant prospective visitor/customer. Initial scope: one artisan, one craft item, one request-to-quote-to-acceptance workflow, one follow-up request. No payment processing, delivery integration, general marketplace or multi-artisan allocation.

## 2. Proposed workflow and interface

```mermaid
flowchart TD
  A[Visitor opens artisan-approved link] --> B[Submit custom craft request]
  B --> C[Artisan reviews requirements and capacity]
  C --> D{Feasible?}
  D -->|No| E[Decline or request revision]
  D -->|Yes| F[Issue versioned quote with expiry]
  F --> G{Buyer accepts current quote?}
  G -->|Yes| H[Reserve capacity atomically]
  G -->|No| I[Reject or revise]
  H --> J[Record external fulfillment and outcome if evidenced]
  J --> K[Optional repeat request with fresh quotation]
```

| Screen | Inputs | Outputs |
|---|---|---|
| Craft page | Maker-approved craft description/options | Visitor origin and commission entry |
| Request | Quantity, design, options, due date | Valid request or error |
| Artisan review | Batch capacity, lead time, price | Quote version and expiry |
| Buyer review | Current quote | Accept/reject or request revision |
| Dashboard | Authorized records | Capacity, status, evidence and repeat request |

## 3. Data model and decision logic

Proposed stack: Flask, Python standard-library `sqlite3`, Jinja2, HTML/CSS/JavaScript and pytest. Use parameterized SQL, foreign keys, role/ownership checks, transactions, CSRF protection and secure sessions before collecting real records. Keep demo data separate.

Minimum entities: `users`, `artisans` (pseudonym, locality/eligibility privately verified), `products` (maker-approved options), `production_batches` (capacity, date, committed quantity), `commissions` (product, requirements, quantity, date, origin, parent, status), `quotation_versions` (immutable specification, price in integer fils, delivery date, expiry, version), `reservations`, `events`, `external_outcomes` and `consent_records`.

Require positive quantity, approved options and feasible dates. An artisan determines price and availability; the software must not silently accept infeasible requests. At acceptance, verify ownership, current quote version, expiry, state and capacity in a single transaction. Reserve capacity once; reject stale or duplicate acceptance. Cancellation releases eligible capacity transactionally. Repeat requests reference the previous commission but require new capacity, price and acceptance checks. Record inquiry, quote, acceptance, fulfillment and payment separately.

## 4. Worked synthetic example

Fictional artisan A offers a customizable woven pouch. Available batch capacity = 8 units; two have already been reserved, leaving 6. A fictional visitor requests 3 units with approved color options and a feasible date. The maker issues quote V1 for AED 150 per unit, total AED 450, with expiry and a confirmed completion date. On valid acceptance, remaining capacity decreases from 6 to 3. A repeated acceptance must not reserve another 3. If the buyer later requests 4 additional units, the request requires new availability and quotation; it must not be automatically accepted against the remaining capacity of 3.

| Stage | Recorded value | Interpretation |
|---|---:|---|
| Inquiry | 3 units | Potential demand only |
| Quote V1 | AED 450 | Proposed amount, not revenue |
| Acceptance (simulated) | AED 450 | Synthetic confirmed order value |
| Recorded payment | None | No verified revenue |
| Repeat request | 4 units | New inquiry, capacity check required |

All figures, profiles and actions are fictional. No artisan income, actual order, local economic benefit or repeat purchase has occurred in this example.

## 5. Acceptance criteria for the implementation

- A buyer can create a valid customized request and a maker can issue a versioned quote with price, capacity and date.
- A buyer can accept only the current valid quotation; the system prevents overbooking and repeated reservation. A repeat request is a fresh transaction.
- The maker can see the case history and an evidence report clearly separates requests, quotes, acceptance, payment and fulfillment.
- Two real people independently try the core; record use and written feedback with consent. Software test results do not replace this requirement.

## 6. Research context and limitations

The [official Liwa festival report](https://www.mediaoffice.abudhabi/en/arts-culture/liwa-international-festival-2026-liwa-2026-highlights-al-dhafra-region-as-leading-winter-tourism-destination-in-abu-dhabi/) establishes visitor activity, not missed artisan orders. Earlier Team Astra research identified Siaa, Al Ghadeer and other online sales/commission tools as incumbent alternatives. The proposed differentiation is a visitor-linked, capacity-aware commission workflow that complements existing sales channels. Whether those alternatives already satisfy the need must be tested with a real artisan. No exclusive novelty, confirmed demand or association with an existing platform is claimed.
