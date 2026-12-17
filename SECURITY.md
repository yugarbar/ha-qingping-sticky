# Security policy

## Supported version

- Qingping Sticky 1.0.0 (Home Assistant Core baseline 2026.12.2, `qingping-ble==1.3.0`).

## Reporting a vulnerability

Report security problems privately through GitHub security advisories: [report a security advisory](https://github.com/yugarbar/ha-qingping-sticky/security/advisories/new).

Do not open a public issue for security problems, and do not post exploit details publicly before a fix is available.

**Never publish the following**, in public issues or anywhere else:

- Home Assistant access tokens or long-lived tokens,
- contents of `.env` files or any other credentials,
- private or LAN IP addresses and hostnames,
- personal file paths,
- unredacted logs or diagnostics.

Include sanitized information only: Home Assistant version, integration version (`1.0.0`), the Qingping device model, and log excerpts with tokens, addresses, and identifiers redacted.

You will receive a response as soon as practical, and a fix or mitigation will be coordinated with you before any public disclosure.
