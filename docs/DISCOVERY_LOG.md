# Discovery log

Date: 2026-12-17
Owner: Shamir Khan
Goal: find 15-minute conversations with people who touch freight rate confirmations (freight ops, brokerage, carrier billing, dispatch) to validate the workflow before adding features.

## Channel 1 — LinkedIn

- Profile used: Shamir Khan (`https://www.linkedin.com/in/shamirkhann`).
- Action: published a public post from the authenticated profile.
- Post URN: `urn:li:share:7539227046246334464`.
- Post URL: `https://www.linkedin.com/feed/update/urn:li:share:7539227046246334464/`.
- Post text:

> I'm building Relay, a portfolio project for freight rate-confirmation intake.
>
> It reads a signed rate con, checks 7 deterministic rules against the load record (linehaul + fuel + accessorials = total, carrier, MC, equipment, dates), and holds blocking exceptions for human review. A person fixes the field, approves, and one idempotent export goes to the TMS adapter. It runs on a free local model pool with an offline parser fallback.
>
> I'm looking for 15-minute conversations with people in freight ops, brokerage, carrier billing, or dispatch. I want to hear what actually goes wrong with rate confirmations and what a review queue must show so it's trustworthy.
>
> Not selling anything. Comment or DM if you're open to a short call, and I'll send a 3-minute demo.
>
> #freight #logistics #freightbrokerage

- Responses at time of writing: none yet. Follow up on comments and DMs; do not repeat the post.

## Channel 2 — Gmail

- Connected account: `shamirk2121@gmail.com`.
- Tried Gmail contact search (`GMAIL_SEARCH_PEOPLE`) and `GMAIL_GET_CONTACTS` for freight, logistics, trucking, dispatch, and supply chain. Both returned `403 Request had insufficient authentication scopes` (People API scope not granted).
- Searched the mailbox for `freight OR logistics OR trucking OR dispatch OR "rate confirmation"` and `"rate confirmation" OR "freight broker" OR "carrier packet" OR trucking`. Results were recruiting threads (Waabi, Arlo, StackAdapt, CodePath), newsletters, and no freight operations contacts.
- Decision: no cold emails sent. Sending to guessed or unrelated addresses would be spam and would produce weak discovery data.

## Next steps

1. Monitor the LinkedIn post for comments and DMs; reply within 24 hours.
2. Ask for referrals to dispatchers, carrier billing staff, or brokerage ops leads.
3. Run 5 interviews with the same three prompts:
   - Where do rate confirmations slow down today?
   - What must a review screen show for you to trust an AI-extracted total?
   - What happens after approval, and what breaks in the TMS handoff?
4. Record findings here and change the rule pack or review UI only where the interviews point.
