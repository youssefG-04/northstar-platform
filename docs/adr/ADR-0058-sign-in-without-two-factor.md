# ADR-0058: Sign-in with e-mail and password only

- **Status:** Accepted (19 Dec 2026, with slice S1.14). The product owner's decision, taken after being told the risk: "remove Two-factor code from all project, just mail and password to sign in", with the choice "remove it from the product" over turning it off locally or making it optional per agency.
- **Supersedes:** the MFA part of ADR-0013 (authenticator apps, passkeys and recovery codes) and FR-IAM-01's "MFA (TOTP) required for privileged roles".
- **Rules:** FR-IAM-01, NFR-SEC-02; SECURITY_ARCHITECTURE §4; SECURITY_TEST_PLAN ST-AUTHN-02 and ST-AUTHN-05; THREAT_MODEL TM-09; ACCEPTANCE_CRITERIA §2 Tenancy and IAM 2.

## Context

Until S1.14, everyone with a privileged role (Owner, Agency Admin, Sales Director, Finance Manager, HR Manager), everyone holding the pay (`COMP`) or health (`HLTH`) data classes, and Northstar support operators had to set up a code from an authenticator app before using the product. Clients and other staff could set one up by choice. The product owner decided that signing in takes only an e-mail address and a password, for everyone.

## Decision

1. **No second factor anywhere.** The staff app and the client portal sign in with e-mail and password. There is no code page, no set-up page ("Sign-in and security" is gone from the account menu), no recovery codes and no passkeys. allauth's `mfa` app is no longer installed, so its endpoints answer 404. `/me` no longer has `mfa_required` or `identity.mfa_enabled`, and the problem `auth.mfa_required` is gone.
2. **Every other sign-in control stays:**
   - Argon2id hashing and the breached-password check;
   - failed sign-ins limited per address and per account (ST-AUTHN-01);
   - reset and invitations that never reveal whether an account exists (ST-AUTHN-03);
   - e-mail confirmed before the first sign-in;
   - step-up, a password re-entered within 5 minutes, for privileged actions (N-23);
   - the shorter idle session, 30 minutes, for privileged roles, the `COMP` and `HLTH` classes and support (now `Actor.privileged`);
   - SOD-7's support access: approved by an Owner, time-boxed, read-only and audited.
3. **Existing data.** No migration drops allauth's `mfa_authenticator` table. Databases created before S1.14 keep the table and its rows, which nothing reads any more. New databases do not have it. Deleting it in an existing database is an operator's choice, not part of a release.
4. **Development tools follow:** the seed, the load-test dataset, the pilot rehearsal and the browser tests sign in with e-mail and password, and `make demo-code` is gone.

## Consequences

- **Higher account-takeover risk.** A leaked, guessed or phished password now opens the account, including pay, personal, health and finance data and the Owner's controls. TM-09 (credential stuffing or phishing of privileged users) moves from mitigated by MFA to mitigated by the controls in 2 only. The residual risk is the product owner's, accepted with this decision.
- ACCEPTANCE_CRITERIA §2 Tenancy and IAM 2 now asks for "sign-in with e-mail and password; reset and invitations without user enumeration". ST-AUTHN-02 now tests that e-mail and password alone sign in every role and that the second-factor endpoints are gone. ST-AUTHN-05 (passkeys) is withdrawn.
- Bringing a second factor back later is a new decision: allauth's `mfa` app can be installed again, and the S1.13 code is in the history (commit `a4aa03a` and before).
