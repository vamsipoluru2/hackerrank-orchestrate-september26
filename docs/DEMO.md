# Demo scenarios

Use a fresh synthetic account with the [local Compose demo](../README.md#run-the-website). The dates below are deliberately fixed for repeatability. The app assesses purchases using the saved balance observation date.

## Set up the ledger

1. Open **Balance & reserve**. Select INR, enter a balance of **50,000** and a protected reserve of **10,000**, and set **Last balance update** to **October 20, 2026**. Select **Settled cash before pending debits**, check the reviewed-balance box, and save.
2. Open **Financial records** and add these two records. For both, use INR, set the due and settlement dates to the same date, and select **Upcoming**, **Scheduled**, **Confirmed**, and **No** for inclusion in the observed balance. In **Advanced details**, protect the bill and leave both records inflexible.

   | Description | Type | Amount | Date | Income type |
   | --- | --- | ---: | --- | --- |
   | Rent | Bill | INR 20,000 | 2026-10-21 | — |
   | Monthly salary | Income | INR 20,000 | 2026-10-30 | Salary |

3. Return to the dashboard. Open **Expense coverage** and confirm expenses through **January 18, 2027**. Set the weekly allowance to **0** for this fully listed synthetic ledger and check the declaration. In other scenarios, enter a weekly amount for essentials you have left unlisted.

## Check four purchases

Open **Can I buy this?**, enter a synthetic item name, amount and deadline, and select **Buy as soon as I can afford it**. Keep the default same-day ordering. Click **Review purchase details**, then **Check affordability**.

| Scenario | Amount | Deadline | Expected result |
| --- | ---: | --- | --- |
| Affordable now | INR 15,000 | 2026-11-19 | Earliest feasible and recommended date are both 2026-10-20. |
| Wait for salary | INR 25,000 | 2026-11-19 | Safe-to-pay is INR 20,000 on the balance date. Earliest feasible and recommended date are both 2026-10-30. |
| Capacity after the deadline | INR 25,000 | 2026-10-25 | October 30 is informational. There is no eligible payment plan by the deadline. |
| Outside this planning period | INR 100,000 | 2026-11-19 | No feasible full-payment date appears within the forecast. |

For the INR 25,000 purchase with the November 19 deadline, change the preference to **Keep my money available until the deadline**. The offline policy selects November 19. With **Prefer to defer this purchase**, there is still capacity by the deadline and the selected recommendation has no payment date. [Run with live Qwen](DEVELOPMENT.md#optional-qwen-timing-in-docker)

## Verify coverage and history

Open **Forecast history**, select a saved assessment, and review its timestamp, recommendation, and original cash records. Edit the synthetic rent and return to the dashboard. The coverage status should show **Needs review**. A new assessment needs fresh coverage confirmation and the old assessment still displays its original inputs.

[Financial records screenshot](screenshots/financial-records.png) · [Automated Docker browser scenario](../product/frontend/tests/workspace.browser.mjs)
