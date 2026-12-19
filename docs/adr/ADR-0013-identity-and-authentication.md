# ADR-0013: Identity and authentication

- **Status:** Accepted (Gate 4 proposal). Its MFA part is superseded by [ADR-0058](ADR-0058-sign-in-without-two-factor.md) (19 Dec 2026): sign-in is e-mail and password only.

## Context

The requirements are FR-IAM-01 to FR-IAM-06: MFA for privileged roles, password reset and invitations, multiple memberships per identity, client and contractor memberships, enterprise SSO in R3, and break-glass access. The legacy had no password change or reset and no MFA (TD-05).

## Decision

**Identity stays inside the product:** Django authentication plus **django-allauth**.

- **Credentials and MFA:** email and password with Argon2id hashing and a breached-password check; MFA with authenticator apps (TOTP) and WebAuthn/passkeys; recovery codes.
- **Account lifecycle:** invitations, email verification, password reset; login rate limits (ADR-0008).
- **Sessions:**
  - Server-side sessions in an HttpOnly, Secure, SameSite=Lax cookie, with CSRF protection.
  - Idle timeout and absolute timeout.
  - The user sees a session list and can revoke sessions; a role change revokes the user's sessions.
- **API tokens:** for the public API, hashed at rest, scoped to a tenant and permissions, with expiry (FR-INT-01).
- **Enterprise SSO (R3):** SAML or OIDC per tenant through allauth's providers, or **WorkOS** if enterprise demand needs SCIM and many identity providers quickly. A tenant can enforce SSO for staff memberships.

The **membership** model (identity × organization × type × role templates) belongs to our domain (DOMAIN_MODEL §3.2). The identity provider handles authentication only.

## Alternatives considered

| Option | Assessment |
| --- | --- |
| AWS Cognito | Cheap. Awkward customization, multi-tenant membership modelling and migration lock-in |
| Auth0 | Strong, but cost grows with users, and client-portal users would count |
| Keycloak | Capable, but a heavy component to operate |
| WorkOS | Excellent for enterprise SSO and SCIM. Kept as the R3 option |

## Consequences

We own the security of the authentication flows. That needs penetration testing (NFR-SEC-04) and following the allauth releases. Portal users add no per-user identity-provider cost.
