# Security

[← Project README](../README.md) · [How it works](how-it-works.md) · [Security](security.md) · [Telugu language model](telugu-model.md) · [Concepts](concepts.md)

<img src="../images/assistant-sign-in.png" width="300" alt="Sign-in screen of the live Yodha assistant: the title Welcome to Yodha, empty email and password fields, and a Sign In button">

*The live assistant's sign-in screen: accounts are invite-only, so there is no sign-up form.*

| Control | Implementation |
|---|---|
| **Sign-in** | Invite-only accounts. Passwords are stored as PBKDF2-SHA256 hashes (600,000 iterations); sessions use HMAC-SHA256-signed tokens that expire after 12 hours by default |
| **Fail closed** | If the account list or the token-signing secret is missing, every login is refused |
| **Rate limiting** | In-memory sliding-window limiter on the API |
| **HTTP headers** | Content-Security-Policy (inline script and style are allowed, see the limitations), HSTS (one year), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`; the microphone is allowed for the page itself only |
| **Secrets** | Stored as GitHub Actions secrets and passed to Azure Container Apps as secret references, never as plain environment variables |
| **Debug endpoint** | Off unless explicitly enabled, and sign-in required even then |

Known gaps (the container runs as root; the Content-Security-Policy allows inline scripts and styles) are explained under [Limitations and roadmap](how-it-works.md#limitations-and-roadmap).
