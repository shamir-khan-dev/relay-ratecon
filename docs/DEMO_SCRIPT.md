# Relay — 3-minute demo script

Open `http://127.0.0.1:3000/login` in a desktop browser. The preview runs at 1440×1000. Keep a second tab on `/evals` if you want to jump ahead.

## 0:00 — Open the desk

- Click **Enter demo workspace**. You are Dana Okafor, operations lead at Northline Freight.
- Point out the headline: **"4 loads need a human eye."** The desk shows what needs review, what is ready, what synced this week, and median touch time.
- One sentence: "Relay reads signed rate confirmations, checks the money and the load record with code, and puts one clear exception in front of a person."

## 0:20 — Open the exception

- Click **RC-1043**. The left panel is the original PDF page; the right panel shows the extracted fields with page quotes.
- Read the two blocking flags:
  - **Total does not add up** — linehaul $4,200 + fuel $650 + accessorials $150 = $5,000, but the document says $5,250.
  - **Rate differs from load record** — the TMS snapshot says $5,000; the document says $5,250.
- Point out the **Load record on file** box under the PDF. The reviewer sees both sides without switching tools.

## 0:45 — Fix, save, approve, sync

- Change **Total agreed** from `5250` to `5000`.
- Click **Save changes**. The counts update to **"All checks passed. 7 of 7 rules clear."** The field is marked **Edited by reviewer**.
- Click **Approve & sync**. Status becomes **Approved**, the page enters a read-only closed-loop state, and **TMS reference TMS-RC-1043** appears.
- Open **Run timeline** and point out: fields extracted with the routed model and latency, rules checked, human review, synced to fake TMS.
- One sentence: "The model reads. Code decides. A person approves. The export runs once."

## 1:15 — Upload a new document

- Go back to **Intake desk** and click **Add document**.
- Pick the **Clean rate confirmation** sample (RC-1047). Relay uploads it, polls while it processes, and opens the review page.
- Show **7 of 7 rules clear** and **Ready to approve**.
- Optional: click **Add document** again and pick **Total does not add up** (RC-1048) to show the exception path on a fresh upload.

## 1:40 — Show the safety net

- Go to **Intake desk**, open **RC-1046**: **Instruction-like text in document**. Explain that the note is treated as data and never followed.
- Open **RC-1044** for a pure rate mismatch, or **RC-1045** for a carrier mismatch. The flag copy names the expected value and the value on the document.

## 2:00 — Open the Eval lab

- Click **Eval lab**. Point out the latest run, the six headline metrics, the **Failure review** panel, and the **Slices** table (clean, total mismatch, load record, missing fields, untrusted, date order, duplicate).
- One sentence: "I track field accuracy, flag precision and recall, decision accuracy, clean pass rate, latency, and failures against a fixed 40-case synthetic set. The same runner produced the offline baseline and the free-pool run."
- Mention the honest limitation: the dataset is synthetic and built from the rule spec, so the next step is labeling real rate confirmations with an operations team.

## 2:30 — Open Operations

- Click **Operations**. Show **Straight-through rate**, **Median touch time**, **Approved total**, **Blocked flags now**, **Model usage**, **TMS adapter**, and **Latest activity**.
- One sentence: "This is the view an operations lead would watch after rollout: queue depth, edits per approval, model mix, and export history, all from the same event log."

## 2:50 — Close

- "I picked freight rate confirmations because it is a real workflow with messy documents, money math, a system of record, and a clear human approval gate. Relay shows how I scope an ambiguous deployment, split LLM extraction from deterministic checks, add evals, and leave an audit trail. Next I would validate with freight ops users, add OCR for scans, and replace the fake TMS adapter with one real integration."

## Fallback paths

- If the model pool is rate-limited during the demo, set `LLM_PROVIDER=heuristic` in `backend/.env` and restart the backend. Uploads become deterministic and fast; the UI still shows the same review flow.
- If the backend was re-seeded, use RC-1043 for the fix-and-approve story and upload RC-1048 for a fresh exception.
- If a live upload is slow, keep talking through the rule pack and the load record; the review page shows a processing state and polls until it finishes.
