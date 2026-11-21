Read by: stage 2 (collect), stage 5 (plan)

# Issue tracker: GitHub issues

Tickets are issues on the `origin` GitHub repo. Chosen at `stack-setup`.

## Rules

- Write the ticket as a local file first, then file it. Filing, editing, labelling or commenting is a remote write: it needs the owner's yes every time.
- Reading is free: `gh issue list`, `gh issue view <n>`.
- Ticket format: title, `Blocked by: #n, #n` line near the top, body with the spec link, acceptance checks and the state label (see `triage-labels.md`).
- New flow tickets: `docs/work/<task>/tickets/NN-slug.md` until filed.

## Existing local tickets (before the switch)

The 13 tickets of the MVP spec stay as local files and are not on GitHub yet. Moving them is a remote write and waits for the owner's yes.

- Spec: `.scratch/shopperbuddy-mvp/spec.md`
- Tickets: `.scratch/shopperbuddy-mvp/issues/<NN>-<slug>.md`, numbered from `01`
- State: a `Status:` line near the top, using the role strings of `triage-labels.md`
- Blocking: a `Blocked by: NN, NN` line; a ticket is unblocked when every file it lists is done
- Comments append at the bottom under `## Comments`

For wayfinding (`/wayfinder`) work, the local layout still applies: map at `.scratch/<effort>/map.md`, children at `.scratch/<effort>/issues/NN-<slug>.md` with `Type:` and `Status: claimed|resolved`, answer under `## Answer`.
