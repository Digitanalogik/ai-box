# ADR-0016 — For now, AI Box is for local use only

- **Date** 2026-12-28
- **Status** Decided by Tatu. Points marked † are Claude's additions.

## Why

Tatu asked what it would take to add cloud models and the vendors' own clients. The [study](../results/cloud-models-study-2026-12-28.md) shows that the box could stay closed. But every outside service brings keys that spend money, receipts, limits and terms, and it changes without notice. AI Box should stay simple, and its open questions can be answered with local models.

## Decision

1. **For now, AI Box is an isolation environment and a research platform for local use only.**
2. **It gets no cloud platform and no native client.** A native client is a vendor's product that runs outside the box, with its own login and its vendor's model†.
3. **The complexity of managing outside services stays out of it:** accounts, keys, prices, limits and receipts†.
4. **Both are assessed again if circumstances or goals change.** The likeliest option is then a benchmark of cloud infrastructure that is built in an entirely different way, or integration experiments.

## Consequences

- Vendors' clients stay benchmark subjects, as they are today: in the box, with a local model and a key for one run†.
- Results say how a client works with a local model. They do not say how it works with its vendor's own model†.
- The study and its scripts are kept as knowledge, and the roadmap reserves no row for cloud work†.
- I6 does not change: a local model that fails never leads to a cloud model†.
- The gateway's configuration and tests still name a cloud service. No run can use it, because the driver refuses its data class. M3.42 takes it out†.
- Work on cloud platforms or native clients starts with a new decision, not with code†.
