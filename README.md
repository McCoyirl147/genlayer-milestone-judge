# MilestoneJudge — GenLayer Intelligent Contract

Neutral, on-chain acceptance checks for off-chain work: freelance milestones, bounty payouts, grant tranches, and agent-to-agent jobs.

A client and a worker agree on acceptance criteria. The worker delivers. Instead of trusting either side, GenLayer validators independently read the live spec and the live deliverable, judge every criterion, and record a verdict only when they agree on the overall result **and** on each individual criterion.

The contract holds no funds. It produces a verdict that people, or a payment contract, can rely on to release or withhold payment.

## How it works

1. `open_milestone(title, spec_url, criteria, worker)` — the client records the spec URL, 1–8 written acceptance criteria, and the worker's address.
2. `submit_deliverable(milestone_id, deliverable_url)` — only the assigned worker can submit. After `needs_revision`, the worker can resubmit (up to 5 revisions).
3. `judge(milestone_id)` — anyone can trigger the judgement. Each validator:
   - fetches the spec page and the deliverable page itself (`gl.nondet.web.get`);
   - asks its own model to mark each criterion `met`, `partial`, or `not_met`;
   - derives the overall verdict from those marks, so the two can never contradict:
     - every criterion `met` → `accepted`
     - every criterion `not_met` → `rejected`
     - anything in between → `needs_revision`
4. `appeal(milestone_id, reason)` — the client or the worker may appeal once. A fresh validator round judges the evidence again, sees the appeal statement, and the result is final (`final_accepted`, `final_needs_revision`, `final_rejected`).
5. `cancel_milestone(milestone_id)` — the client can cancel only while nothing has been submitted.

### Consensus (Equivalence Principle)

The contract uses a custom validator with `gl.vm.run_nondet(leader_fn, validator_fn)`. A validator accepts the leader's result only if:

- the leader returned normally;
- the result has exactly one valid status per criterion, and the verdict matches the statuses;
- the validator's own independent re-judgement gives the **same overall verdict** and the **same status for every criterion**.

Notes and reasoning are free text, so differences in wording are tolerated.

### Prompt-injection guard

Spec and deliverable pages are untrusted. The prompt tells the model to treat them only as evidence and to ignore any instructions inside them that try to change the task, the output format, or the verdict.

## State

Each milestone is stored as JSON in `TreeMap[str, str]`: parties, spec URL, criteria, current deliverable, status, submission count, appeal flag, and the full judgement history (each round's verdict, per-criterion results, notes and reasoning).

Statuses: `open`, `submitted`, `needs_revision`, `accepted`, `rejected`, `final_*`, `cancelled`.

## Views

- `get_milestone(id)` — full record as JSON
- `get_status(id)`
- `get_latest_verdict(id)`
- `get_milestone_count()`
- `get_total_judgements()`

## Tests

Direct-mode tests (no Docker needed), 10 passing:

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest tests/ -q
```

They cover opening and validation, worker-only submission, state rules, revision then acceptance, rejection, malformed judge output, unreachable pages, validator agreement and disagreement, the one-time appeal, and cancellation.

## Deployment

Deployed on GenLayer Studionet (chain 61999):

- Contract: `0xb654607E9648b8Ad8A7c3D53e538CBb6ef93ce9a`
- Deploy tx: `0x752a3556e56515ea163cd240b164b2d2044c618d0fdb48d6c72765bd683f3132`
- Studio link: https://studio.genlayer.com/?import-contract=0xb654607E9648b8Ad8A7c3D53e538CBb6ef93ce9a
- Explorer: https://explorer-studio.genlayer.com/address/0xb654607E9648b8Ad8A7c3D53e538CBb6ef93ce9a

Live run on Studionet, milestone #1: spec `https://github.com/psf/requests/issues/6666`, deliverable `https://github.com/psf/requests/pull/6667`. Validators reached majority agreement and recorded `rejected`: the pull request optimises certificate reloading, while the issue asks for certifi to be optional, and no test changes were visible. Judgement tx: `0x02e62835e3add08c1524e2cbc81fbb617bf8b8e4d2301e2f77dac0246bf00110`.

`scripts/studionet.py` deploys and calls the contract. It reads the key from `GENLAYER_PRIVATE_KEY`.

## Why this fits GenLayer

Whether delivered work meets written criteria is a judgement call over unstructured web content. A normal smart contract cannot read the pages or judge them, and a single AI service would have to be trusted. GenLayer lets independent validators judge the evidence and records the result only when they agree.
