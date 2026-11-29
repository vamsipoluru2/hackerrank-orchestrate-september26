# Local OTP mail diagnosis (Task 17)

Status: **credential refresh and one real website OTP are awaiting the user**.
Delivery is not yet restored or verified. No rejected credential was retried by
this task; overall-health requests are deferred until settings are corrected,
because that endpoint itself authenticates to SMTP.

## Inspected configuration and loading evidence

- Source: `src/main/resources/application.yml`; the built `target/classes`
  copy matches it. Host `smtp.gmail.com`, default port 465, implicit SSL enabled,
  SMTP authentication enabled, PLAIN inside verified TLS. STARTTLS enable/required
  flags are also true in the existing configuration; hostname verification is
  enabled. No TLS/hostname exception was recorded. Authentication reached Gmail
  and failed with **535 / 5.7.8**, so there is no evidence that changing TLS mode
  would fix this incident. Transport settings were preserved.
- `spring.mail.username` and `app.verification.from` use `GMAIL_USERNAME`.
  `spring.mail.password` uses `GMAIL_APP_PASSWORD`. Both settings are **present**
  in the existing Windows DPAPI-encrypted `.local/auth-settings.clixml`.
- `start-engine-local.ps1` launches the private engine then calls `start-local.ps1`.
  The latter reads/decrypts local settings into child-process environment,
  preserves explicit inherited environment overrides, strips app-password
  whitespace, checks its required format and launches Maven/Spring Boot.
  No secret is passed on the command line. `LocalAuthSettings.ps1` saves all
  values encrypted for the current Windows user/machine, in an ignored file.
- The current helper saved settings immediately before the inspected backend
  started: local file timestamp 2026-10-20 14:53:25 +05:30, Java start
  14:53:33 +05:30. No later settings-file change was observed. No mail/config
  command-line overrides, persistent user/machine mail overrides, or current
  tool-process overrides were found. This evidence supports the current saved
  settings having been loaded; no live-process memory/secret dump was used.
- The existing recorded health exception is
  `jakarta.mail.AuthenticationFailedException`. The credential pair was supplied
  and rejected by Gmail. Whether the password is wrong/revoked, belongs to a
  different sender, or is blocked by an account requirement needs a local Google
  account check. Secret presence alone cannot establish validity.

No username, password, OTP, token, credential fingerprint, full environment,
configuration dump, raw SMTP response or recipient was printed.

## Minimal changes

- `start-engine-local.ps1` now accepts `-ConfigureMail` and forwards it to the
  existing local startup helper. This allows mail-only reconfiguration while
  retaining the engine and existing Google login settings.
- `start-local.ps1` logs Gmail setting **presence and source only**: encrypted
  local file, inherited process environment, or local interactive prompt. This
  makes the next startup traceable without exposing addresses or credentials.
- Authentication/OTP behavior, SMTP health checks, finance and Python were not
  changed. PowerShell parse checks, synthetic in-memory source tracking, the
  occupied-port guard and `git diff --check` passed. These checks made no SMTP
  connection and did not overwrite the real encrypted credentials.

## Required local action

1. Sign into the Google account used as the configured sender. Enable 2-Step
   Verification and create a fresh app password labelled for Buy or Wait local:
   <https://myaccount.google.com/apppasswords>. Use that account's full sender
   address and the generated app password in the local prompts only.
2. Google revokes app passwords after account-password changes. If the option is
   unavailable, Google's help lists security-key-only verification, managed
   organization accounts and Advanced Protection as possible restrictions.
   Follow the account's supported policy; do not weaken security to bypass it.
   Official help: <https://support.google.com/accounts/answer/185833?hl=en>.
3. Stop the verified project backend (PID was 33468 at diagnosis; recheck if it
   has since restarted). Its helper cleans up its own private engine tree.
   From repository root in PowerShell:

   ```powershell
   Stop-Process -Id 33468
   Set-Location product/backend
   .\start-engine-local.ps1 -ConfigureMail
   ```

   If a port is briefly occupied while the old helper exits, wait for cleanup
   and retry startup; do not terminate unrelated processes. The new helper
   prompts locally for the Gmail sender and app password. It reuses the existing
   Google OAuth settings and saves the replacement settings encrypted. A normal
   website/Gmail password or Google OAuth secret is not the SMTP app password.
4. Report only whether startup succeeded. Do not send credentials into chat.
   After the corrected configuration is loaded, trigger **one** OTP from
   `http://127.0.0.1:5173` with your own account. Do not repeatedly click resend.
   The agent will ask for that one attempt after the configuration update.
5. Check only sanitized mailer lines: `Email accepted by SMTP in ... ms` proves
   SMTP accepted the message; `smtp_authentication_failed` means stop and revisit
   the sender account/settings. Neither line contains the recipient or OTP.
   Inbox delivery is verified only when you confirm receiving the email. Never
   share the OTP itself; check Spam/Junk if necessary.
6. Afterward recheck `/actuator/health/readiness` and `/actuator/health` once.
   Health checks do not send an OTP or prove inbox receipt. Mail health remains
   enabled. Database/app readiness can be UP while mail makes overall health
   DOWN; already authenticated financial features may still be served.

## Current verification boundary

Readiness was freshly checked: **HTTP 200**. The most recent overall-health
observation is **HTTP 503 / DOWN**, with the recorded Gmail rejection above.
Overall health was deliberately not retried with the rejected credentials.
SMTP acceptance of a new OTP, inbox receipt, browser login completion and health
after replacement credentials remain unverified. Existing backend, engine,
frontend and PostgreSQL were left running pending the local credential update.
