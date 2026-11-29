# Backend build

The optional private Python engine client, configuration and synthetic smoke
commands are in [ENGINE_CLIENT.md](../docs/ENGINE_CLIENT.md). It is disabled by default
and does not change the existing purchase endpoint.

The authenticated fact-capture APIs, snapshot preview, migrations and isolated
PostgreSQL test command are in [FINANCIAL_FACTS.md](../docs/FINANCIAL_FACTS.md).

## Prerequisites

- JDK 21. Set `JAVA_HOME` to the JDK directory and make Java available on `PATH`.
- Internet access to Maven Central for the first build and any uncached dependencies.
- Windows PowerShell, or a POSIX shell with `curl` or `wget` and `unzip` on Unix.

Run commands from `product/backend`. A separate Maven installation is unnecessary.
The official Apache Maven Wrapper 3.3.4 uses the `only-script` distribution:
`mvnw`, `mvnw.cmd`, and `.mvn/wrapper/maven-wrapper.properties` are the complete
wrapper; no wrapper JAR is required. It pins Maven 3.9.11 to an HTTPS Maven
Central distribution URL and verifies downloaded archives with the pinned
SHA-256 checksum. That checksum was calculated after verifying the archive
against Apache's published `.sha512` file at the same URL.

## Build and test

Windows PowerShell:

```powershell
.\mvnw.cmd --version
.\mvnw.cmd --batch-mode verify
```

Linux/macOS:

```sh
chmod +x mvnw
./mvnw --version
./mvnw --batch-mode verify
```

`verify` compiles main and test sources, runs tests, and packages the executable
JAR as `target/buy-or-wait-api-1.0.0.jar`. Default tests cover affordability
arithmetic, auth/CSRF controller behavior, registration/login OTP lifecycle, and mail
composition with mocks. They do not send email or require PostgreSQL.
Set `RUN_POSTGRES_TESTS=true` when running `verify` to also exercise verification
persistence, OTP replay/attempt rejection, and mail-failure rollback against the
configured PostgreSQL. These integration tests apply migrations, mock delivery,
and remove only their own uniquely named synthetic accounts.

## Runtime

Running the application requires PostgreSQL. Configure
`SPRING_DATASOURCE_URL`, `SPRING_DATASOURCE_USERNAME`, and
`SPRING_DATASOURCE_PASSWORD` for your database. Flyway applies the application
migrations, Hibernate validates the schema, and Spring Session uses JDBC tables.
Once PostgreSQL is available, the packaged application can be started with
`java -jar target/buy-or-wait-api-1.0.0.jar`. Use `APP_COOKIE_SECURE=true` when
serving over HTTPS.

## Gmail verification email

### Local setup for both email and Google login

The code alone cannot activate either provider. Obtain these credentials first:

1. For the Gmail sender, enable 2-Step Verification and create an
   [app password](https://support.google.com/accounts/answer/185833).
2. In [Google Cloud Console](https://console.cloud.google.com/), configure the
   Google Auth Platform branding/audience and add your testing accounts while
   the app is in testing. Create an OAuth client of type **Web application**.
   Add the exact authorized redirect URI
   `http://127.0.0.1:5173/api/login/oauth2/code/google` and obtain its client ID
   and client secret. Follow Google's
   [web-server OAuth setup](https://developers.google.com/identity/protocols/oauth2/web-server).

Keep PostgreSQL and Vite running. Stop the current backend with **Ctrl+C** in its
terminal, then run from `product/backend`:

```powershell
.\start-local.ps1
```

This Windows helper reads the existing Compose database settings without printing
credentials, prompts for missing Gmail/Google values (secret inputs are hidden),
and runs the Maven Wrapper on port 8080. These are developer/provider credentials,
not values your website's users need to enter.

On first use it saves all four auth settings with Windows DPAPI encryption to
`.local/auth-settings.clixml`, which Git ignores. Later starts reuse that file
without prompting. The encrypted file is bound to your Windows user and machine;
do not copy it to another machine or commit it. The backend still reads credentials
only through its process environment. Existing environment values take precedence
over saved settings. Run `.\start-local.ps1 -Configure` to replace incorrect or
rotated credentials, or delete the local file to forget the saved values.
Use `.\start-local.ps1 -ConfigureMail` to replace only Gmail sender settings
while keeping the saved Google OAuth client ID and secret.
The helper starts no containers and restores the calling process's environment
when it exits.
The helper checks port 8080 before prompting; it never stops another process.
It sets both frontend and callback URLs to `127.0.0.1:5173` for this local session.

Refresh the frontend after restarting. `/api/auth/options` should report
`googleEnabled: true`; that confirms credentials are present, **not** that Google
accepted them. Test registration with an inbox you control, enter its account
verification OTP, then test password login and its separate emailed OTP. Use a
different Google email for the Google sign-in test if a password account already
exists: automatic account linking is intentionally unsupported. Only successful
delivery and a completed Google callback establish that the providers work.
Do not enable mail protocol debugging: it can expose sensitive mail contents.

Configure these environment variables in the backend process before starting:

| Variable | Value |
| --- | --- |
| `GMAIL_USERNAME` | Your full Gmail address; also used as the sender |
| `GMAIL_APP_PASSWORD` | A Google app password, never your normal Gmail password |
| `APP_FRONTEND_URL` | `http://127.0.0.1:5173` locally; your public HTTPS frontend URL when deployed |

Enable Google 2-Step Verification and create an app password at
https://myaccount.google.com/apppasswords (account policy may restrict availability).
Keep credentials in local environment variables; do not commit them or paste them
into chat. Gmail uses `smtp.gmail.com:465` with implicit TLS, certificate identity
verification, and SMTP authentication. PLAIN authentication is used only within
the verified TLS connection to reduce authentication round trips. If your network
requires port 587, set `GMAIL_SMTP_PORT=587` and `GMAIL_SMTP_SSL_ENABLE=false`;
STARTTLS remains mandatory and certificate identity verification stays enabled.
The app does not print verification links or email tokens.
Restart the backend after setting these variables. Until configured, registrations
return 503 without saving an account, and the Actuator mail health check reports
DOWN. A normal Gmail account password is not a substitute for an app password.

For example, in the PowerShell terminal used to launch the backend, read the
app password without displaying it or writing it into shell history:

```powershell
$env:GMAIL_USERNAME = Read-Host 'Gmail address'
$gmailSecret = Read-Host 'Gmail app password' -AsSecureString
$env:GMAIL_APP_PASSWORD = [Net.NetworkCredential]::new('', $gmailSecret).Password
$env:APP_FRONTEND_URL = 'http://127.0.0.1:5173'
# After stopping the existing backend and configuring the datasource:
.\mvnw.cmd spring-boot:run
```

Registration returns **202** and emails a six-digit account verification OTP.
Enter it in the **Verify your email** form. POST `/api/auth/verify-email/otp`
accepts `{ "email": "<account email>", "code": "<six digits>" }` with CSRF.
The code expires after five minutes and allows five attempts; only its BCrypt
hash is stored in PostgreSQL. Wrong attempts commit even when a request fails;
successful verification clears the hash and marks the email verified once.
Confirmation does not log the user in. Log in with the password afterwards to
receive a separate login OTP. Future logins never repeat account verification.

The resend button returns a generic message and has a one-minute per-account
cooldown; a new code replaces the previous code and resets its attempts.
Already-verified accounts receive no new registration verification code.
Mail failures return a safe 503 and roll back registration so retrying does not
leave an unusable new account. The browser remembers only the pending account
email in session storage across refreshes; it never stores the code there.
Existing verification links issued before this change remain accepted until
their original expiry; newly sent verification emails always use OTPs.

V2 also marks existing accounts unverified: they must use **Verify email / resend
code** and verify before their next login. Existing sessions are not forcibly
deleted. The original user serialization ID is retained for JDBC session compatibility.

The historical `scripts/verify_auth.py` predates mandatory email verification
and cannot automatically log in newly created accounts. Use the MVC and opt-in
PostgreSQL tests above for automated verification; test actual Gmail delivery
and the password-visibility checkbox manually in a browser.

## Login with password and email OTP

The UI flow is email/password -> **Log in** -> immediately show
**Please enter your 6-digit OTP** while checking credentials and sending mail ->
enable verification after email delivery succeeds -> authenticated dashboard.
The OTP input receives focus immediately; its submit button stays disabled while
the login request is pending, and submission is guarded against premature Enter
presses. If delivery or credential validation fails, the UI returns to the
credential form with an error and does not pretend a code was sent.
SMTP connection/TLS/authentication
can take several seconds. `mail.smtp.quitwait=false` avoids waiting for the final
QUIT reply after the server has accepted a message; TLS and message-acceptance
checks remain enabled. Inbox arrival time is still controlled by the provider.
Local development sets the SMTP greeting to `[127.0.0.1]` and supplies `mail.from`
from the configured Gmail sender. This avoids slow Windows canonical-hostname
lookups during greeting and Message-ID creation. The same Java mail stack accepted
Gmail authentication in a no-send diagnostic with this greeting. When deploying,
set `SMTP_HELO_HOSTNAME` to the sending machine's appropriate hostname/address.
This does not change the Gmail server, TLS certificate checks, or authentication.
An additional no-send Java comparison measured SMTP setup/authentication at about
3.6 seconds for port 587/default auth, 2.6 seconds for port 587/PLAIN, and 2.1
seconds for port 465/PLAIN. The default uses the fastest tested mode; these are
connection diagnostics, not guaranteed full request or inbox-delivery times.
Runtime INFO logs report separate password-check, OTP preparation/delivery, and
SMTP submission durations in milliseconds without account identifiers or codes.
For an existing unverified account, a correct password instead returns **202**
with `verificationRequired: true` and opens the account-verification OTP form.
It issues a registration code subject to the resend cooldown; it never creates
an authenticated session at this stage. After account verification, log in again
to receive the separate login OTP. Invalid passwords still return generic 401.

Password login now returns **202**, not an authenticated user. A six-digit code
is sent to the verified account email, and an opaque pending challenge is kept
in the JDBC-backed browser session. POST `/api/auth/login/otp` with `{ "code":
"<six digits>" }` and a fresh CSRF token to finish login. Only then is the
authenticated security context saved. Keep the same browser/cookie jar for both
steps. Codes expire in five minutes, work once, and permit five attempts; wrong
attempts are committed to PostgreSQL even when verification fails. Code hashes
use BCrypt. Issuing another code requires the password again and a one-minute
cooldown. Gmail environment settings above are required for this flow.

When SMTP delivery fails, the backend logs only a fixed diagnostic category:
`smtp_authentication_failed`, `smtp_tls_failed`, `smtp_connection_failed`, or
`smtp_delivery_failed`. Authentication failure means checking the sender's Gmail
app password (not the Google OAuth client secret or normal Gmail password).
The public API retains a generic 503 without exposing provider details.

## Continue with Google

Create a Google OAuth **Web application** client and configure the OAuth consent
screen (including test users while the project is in testing). Configure this
exact authorized redirect URI for local development:

`http://127.0.0.1:5173/api/login/oauth2/code/google`

Set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in the backend environment and
restart. They are separate from `GMAIL_USERNAME`/`GMAIL_APP_PASSWORD`; never put
the client secret in frontend code. `GOOGLE_REDIRECT_URI` can override the
callback for deployment; set it and `APP_FRONTEND_URL` to the public HTTPS site.
All login/callback routes live under `/api`, so the existing Vite and Nginx
proxies handle them. Use `127.0.0.1` consistently locally.

Without both credentials, Google sign-in is disabled and the UI explains that it
is unavailable. With credentials, `/api/oauth2/authorization/google` starts Spring
Security's OpenID Connect authorization-code flow with state/nonce validation.
Google authenticates the account; this path does not send a Gmail OTP. The
callback creates or finds an app account by Google's stable `sub`, requires a
verified Google email, and saves the app principal in the same server-managed
session used by other APIs. No access token is returned as the app's login credential.

Existing password accounts are **not automatically linked** by matching email.
Use password plus OTP for those accounts; explicit account linking is not
implemented. New Google accounts get an unknown random password hash and cannot
be accessed through a known local password. Returning Google identities keep
their original app account even if the email claim changes. Google callback
failures clear the session and redirect to a generic frontend error.

Automated tests cover OTP session gating, expiry, attempts, cooldown, replay,
Google identity resolution, authorization redirects, rejected unsolicited
callbacks, and app-principal session persistence. Actual Gmail delivery and the
Google consent/token exchange require configured credentials and browser testing.

## Local preview with password sign-in

Use this profile with synthetic data. It binds Spring Boot to loopback and keeps
email verification and login codes inactive. The ordinary profile uses the
existing email verification and OTP flow.

From the repository root, run the following in separate terminals. Start the
local PostgreSQL service first. The local Compose override publishes PostgreSQL
on loopback. If your database uses custom settings, set the
`SPRING_DATASOURCE_*` variables to match it before starting Spring Boot.

```powershell
docker compose -f product/compose.yaml -f product/compose.local.yaml up -d db
```

In the Python terminal, install `code/requirements-service.txt` in a virtual
environment if needed. Set `ENGINE_SERVICE_TOKEN` to the same random value
(at least 32 characters) in the Python and Java terminals.

```powershell
$env:PLANNER_MODE = 'offline'
python code/engine_service.py
```

```powershell
$env:SPRING_PROFILES_ACTIVE = 'local-preview'
$env:ENGINE_ENABLED = 'true'
$env:ENGINE_BASE_URL = 'http://127.0.0.1:8091'
Set-Location product/backend
.\mvnw.cmd spring-boot:run
```

```powershell
Set-Location product/frontend
npm run dev
```

Open the URL Vite prints. Set `PLANNER_MODE=live` and provide
`ANTHROPIC_API_KEY` to the Python process to use the LLM. Set
`ENGINE_RESPONSE_TIMEOUT=15s` for Spring Boot in live mode. The provider receives
the planning goal and verified date options. The offline mode uses a local
selection policy and is labelled as an offline preview.

Sessions use a 15-minute idle timeout, an eight-hour absolute limit, and a
three-session account cap. The app evicts the oldest admission on a fourth
login. Authentication request limits are per process and use the peer address.
Configure HTTPS, secure cookies, and a shared edge rate limit for any public
deployment.

Run `python code/evaluation/tools/synthetic_benchmark.py` from the repository root
to regenerate the independent simulator comparison and local message intent
training and holdout report.

## Java authentication and token renewal

The browser uses Spring Security for BCrypt password sign-in, verified email,
Google OpenID Connect when configured, and role checks. The local preview
continues to skip email delivery and uses an ephemeral JWT signing key. A
restart requires signing in again if the preview key changes.

In JWT mode a successful password or Google sign-in sets a five-minute access
JWT and a separate rotating refresh token in HttpOnly, SameSite cookies. The
frontend keeps the credentials in browser cookies and requests a new access
token through a CSRF-protected POST. The JWT is bound to the admitted session,
which preserves the 15-minute idle timeout, eight-hour maximum, three-session
cap, and server-side logout. PostgreSQL stores refresh token digests. Reuse of
a previously consumed token revokes that session.

New accounts receive `USER`. An operator assigns `ADMIN` through trusted
database administration. The admin role gates operational endpoints and API
documentation. Financial records remain scoped to the account making the
request. Changing a role takes effect on the next authenticated request.

For HTTPS deployment set `SPRING_PROFILES_ACTIVE=production`, configure
PostgreSQL and inject `AUTH_ACCESS_TOKEN_KEY` as standard base64 for at least
32 cryptographically random bytes. The production profile requires JWT and
sets secure cookies. Keep the signing key stable across replicas and out of
source control. Configure email delivery and Google credentials separately
using the earlier sections. Use a shared ingress rate limit in front of a
multi-instance deployment.

The isolated integration test `BrowserTokenPostgresTest` uses the same
disposable database variables as `verify-financial-facts.py` and is enabled
with `RUN_BROWSER_TOKEN_E2E=true`. It exercises sign-in, CSRF, refresh
rotation, token reuse, and live permission changes.

### Repeat the sign-in and landing-page checks

Run these commands in PowerShell from the repository root. The Java suite uses Java 21.
The browser test uses installed Edge on Windows and Chrome on other platforms.
Set `BROWSER_CHANNEL=chrome` to select installed Chrome on Windows.

```powershell
Push-Location product/backend
.\mvnw.cmd test
Pop-Location
npm --prefix product/frontend ci
npm --prefix product/frontend test
npm --prefix product/frontend run test:browser
```

The browser test builds the site and opens a temporary local preview. It checks
the Three.js chart, the fallback chart at phone width, both sliders, the reserve
message, and navigation to the password and registration forms. It supplies a
signed-out API response so the test can run without a database.

With Docker Desktop running, use the following command to exercise sign-in
against the Java server and a disposable PostgreSQL instance.

```powershell
python product/backend/scripts/verify-financial-facts.py --browser-auth
```

Expect two passing integration tests and zero skipped. They cover BCrypt
verification, HttpOnly token cookies, role enforcement, CSRF, refresh rotation,
session revocation on token reuse, fourth-login eviction, and logout. The
default Java suite checks OTP and Google identity handling with test doubles.
Live email delivery and the Google consent screen require configured providers.
