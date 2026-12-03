# ADR-0031: Field-level encryption of identity numbers

- **Status:** Accepted (3 Dec 2026). The user chose to store national ID and passport numbers, encrypted *(user decision)*.
- **Context documents:** USER_ROLES §3 (`PERS`), THREAT_MODEL TM-07, Egypt's Personal Data Protection Law (No. 151 of 2020).

## Context

Employee profiles hold personal data (class `PERS`): date of birth, personal contacts, address, emergency contact. HR also needs national ID and passport numbers. These are the most damaging to leak: they enable identity fraud and cannot be changed.

Masking (`visible_fields`) already keeps personal data out of every response for readers without `PERS`. Masking does not protect against:
- a database dump or backup leaving the system;
- an SQL injection that bypasses the serializers;
- an operator reading tables.

## Decision

1. **Encrypt identity numbers in the application.** National ID and passport numbers are encrypted with **AES-256-GCM** (`cryptography`, Apache-2.0/BSD) before they reach the database (`kernel/fieldcrypt.py`). Other `PERS` fields are masked but not encrypted: they are less damaging and need sorting or display.
2. **Keys live outside the database.** `NS_FIELD_KEYS` is a key ring (`key-id:base64-key,...`) from the secrets manager:
   - the first key encrypts and all keys decrypt, so a key is rotated by putting a new one first;
   - stored values name their key (`v1.<key id>.<data>`), so old rows keep working until they are rewritten.

   Development and test settings use fixed keys that spell "dev-only…"/"test-only…".
3. **Ciphertexts are bound to their place.** The organization, resource, row and field are the GCM associated data. A value copied to another row, field or tenant fails to decrypt, so tampering is detected and rows cannot be swapped.
4. **Duplicates are found without decrypting.** A keyed HMAC-SHA256 (`NS_FIELD_INDEX_KEY`, a separate key) of the normalized national ID backs a unique constraint per organization. Normalization removes spaces and dashes, upper-cases, and maps Arabic-Indic digits to ASCII. A duplicate is reported as "duplicate" without naming the holder. Passports are not indexed: no matching need.
5. **Decryption only for `PERS` readers, and every such read is audited** (`people.profile.identity_viewed`). Audit records of changes name the fields, never the values. Pay amounts are kept out of the audit log the same way.
6. **Writing a `PERS` field needs the class**, like reading it.

## Consequences

- A stolen database or backup does not reveal identity numbers without the keys, which are stored apart.
- Identity numbers cannot be searched or sorted in SQL. Lookups go through the blind index (exact match only), which is enough for duplicate checks and imports.
- **Losing the keys loses the identity numbers.** The keys must be in the secrets manager with its own backup. The runbook adds the key-rotation procedure:
  1. add the new key first;
  2. run the re-encryption command (to be written with the first rotation);
  3. remove the old key.
- If the index key changes, the blind index must be rebuilt (decrypt, then re-index). The index key is rotated only with that job.
- Other `PERS` fields rely on masking, database encryption at rest (RDS) and access control. If a field needs the same protection later, it reuses `kernel.fieldcrypt`.
