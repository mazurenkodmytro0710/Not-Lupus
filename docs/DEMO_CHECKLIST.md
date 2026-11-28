# Demo checklist — Not Lupus

The demo runs in **Simple view** (default). Switch to **Expert** (top-right toggle) only to answer a
question. Script and numbers: docs/PITCH.md.

## Before going on stage (10 min)
- [ ] `python tasks.py demo` → open http://127.0.0.1:8000 (works without the dataset: prepared incidents).
- [ ] Top-right toggle shows **Simple** highlighted. (If not, click it — the choice is remembered.)
- [ ] Browser full screen (F11), zoom 100 %. Projector 1920×1080 or laptop 1366×768 both fit.
- [ ] Open **Overview** once and each prepared incident once (warms everything up).
- [ ] Close other apps (this laptop has little RAM).
- [ ] Backup screenshots ready: `docs/img/simple-overview.jpeg`, `simple-investigation.jpeg`,
      `simple-compare.jpeg` (+ Expert: `dashboard.jpeg`, `investigation.jpeg`, `herring.jpeg`, `compare.jpeg`).

## On stage (≈ 3 minutes of demo)
1. **Overview** — read the headline: "Finds the real cause in 9 of 10 incidents. The obvious approach: 5 of 10."
   Point at the three cards: rejected the obvious suspect · not fooled by fake clues · works on unseen data.
2. Click **"Boutique checkout is slow — CPU points at currency"**, then **▶ Replay the investigation**.
   Let the steps appear (≈ 6 s), narrate:
   - Step 1 *What happened*: "3 of 12 services went wrong; red = the cause, yellow = affected."
     Chart: "the red line is the email sender — hundreds of times its normal level, right at the incident start."
   - Step 2 *The obvious suspect*: "Everyone would blame the currency converter — it is the busiest.
     But it was already this busy before. Busy is not broken."
   - Step 3 *The real cause*: read two clues and the chain "… + … → Root cause: email sender".
   - Verdict card: "Confidence high — computed by a formula, not guessed."
3. Tab **Obvious answer vs Not Lupus** → **Show the real answer**: ✗ obvious, ✓ Not Lupus.
4. (If time) **"Train Ticket: when the obvious suspect IS guilty"** → Step 2 shows "✓ Root cause":
   "It is not contrarian — when the busiest service is guilty, it says so."

## Only on questions → switch to Expert
| Question | Where in Expert |
|---|---|
| "Show me the raw evidence" | Investigation workspace → Evidence panel (every observation with its id) |
| "How do you know who called whom?" | Dependency graph (from traces) |
| "What about fake clues?" | Red Herring mode (plant a decoy, diagnosis unchanged) |
| "Full accuracy tables / baselines / RE3 / robustness" | Dashboard |
| "Why that confidence?" | Final diagnosis → formula |

Switch back to **Simple** afterwards.

## If something breaks
- API not responding → the UI uses the saved results automatically (a small "saved results" tag appears).
- UI does not open → present the screenshots in the order above.
- Wrong incident open → use the incident menu next to the Simple/Expert toggle (★ = prepared).
