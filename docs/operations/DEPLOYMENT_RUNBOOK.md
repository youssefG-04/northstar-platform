# Deployment runbook

How a cell environment is created, deployed, rolled back and restored, and how its secrets are rotated. The design is in ADR-0042. The code is in `infra/` and `.github/workflows/deploy.yml`.

Commands run from the repository root. They use OpenTofu 1.13 (`tofu`), the AWS CLI v2 and `jq`, with an administrator's credentials for the account in question. `<env>` is `staging` or `production`; resource names start with `ns-<env>`.

> **Status (8 Dec 2026):** none of this has been run. It waits for the AWS accounts and the domains (X4), and the production region waits for the legal opinion (X1). The first run of each section should be done with this page open, and the page fixed where reality differs.

## 1. Once per AWS account: bootstrap

One account for staging, one for production.

1. Copy `infra/tofu/bootstrap/terraform.tfvars.example` to `terraform.tfvars` (it is ignored by git) and fill it in. For production, add `pull_from_repositories` with the staging repository's ARN; it is known after the staging apply (step 3.2).
2. Apply it with local state:

   ```sh
   cd infra/tofu/bootstrap
   tofu init && tofu apply
   ```

3. Keep the local `terraform.tfstate` somewhere safe, outside the repository (the password manager's file store). It holds no secrets, but it is the only record of the bootstrap.
4. Note the outputs `state_bucket`, `state_key_arn` and `deploy_role_arn`.

If the account already has a GitHub OIDC provider, import it before applying:

```sh
tofu import aws_iam_openid_connect_provider.github arn:aws:iam::<account>:oidc-provider/token.actions.githubusercontent.com
```

## 2. Once per repository: GitHub settings

1. **Environments:**

   | Environment | Settings |
   | --- | --- |
   | `staging` | Deployment branches: `main` only. Variables: `AWS_REGION`, `AWS_DEPLOY_ROLE_ARN` (the staging bootstrap output) |
   | `production` | Deployment branches: `main` only. **Required reviewers:** at least two people; "prevent self-review" on. Variables: `AWS_REGION`, `AWS_DEPLOY_ROLE_ARN` (the production bootstrap output), `SOURCE_IMAGE_REPOSITORY` (the staging `ecr_repository_url` output) |

2. Leave the repository variable `DEPLOY_ENABLED` unset until the first deploy (section 5).
3. GitHub secrets are not needed, and none should be added: the jobs get short-lived AWS credentials over OIDC.

## 3. First apply of an environment

### 3.1 Configure

```sh
cd infra/tofu/envs/<env>
cp backend.hcl.example backend.hcl                  # bucket and key ARN from the bootstrap outputs
cp terraform.tfvars.example terraform.tfvars        # account, region, domains, e-mail; both files are ignored by git
tofu init -backend-config=backend.hcl
```

### 3.2 Apply without the edge

With `certificates_ready = false` (the default), apply once:

```sh
tofu apply
```

This creates the network, the database, the cache, the queues, the buckets, the registry, the cluster and services, and the two certificates (pending validation). The services start with the image tag `bootstrap`, which does not exist yet. They stay at zero healthy tasks until the first deploy, and that is expected.

### 3.3 Validate the certificates and the sender

1. Add every record from `tofu output certificate_validation_records` at the DNS provider. Wait until both certificates show `ISSUED`:

   ```sh
   aws acm list-certificates --region <region>
   aws acm list-certificates --region us-east-1
   ```

2. In SES:
   - verify the sending domain (DKIM records), and set up SPF and DMARC;
   - ask AWS to move the account out of the SES sandbox.
3. Create the SMTP credentials (section 4).

### 3.4 Apply with the edge

Set `certificates_ready = true` in `terraform.tfvars` and apply again. This creates the HTTPS listener, the WAF, the two CloudFront distributions and the bucket policies that let CloudFront read the apps. The API service is replaced once, to attach it to the load balancer.

Point each app domain at its distribution (`tofu output dns_targets`): a CNAME, or an alias record if the DNS is in Route 53.

### 3.5 Create the database roles

Run once, after the first apply. It is safe to run again.

```sh
p="$(aws ssm get-parameter --name /ns-<env>/deploy --query Parameter.Value --output text)"
aws ecs run-task --cluster ns-<env> --launch-type FARGATE \
  --task-definition "$(tofu output -raw db_bootstrap_task)" \
  --network-configuration "awsvpcConfiguration={subnets=[$(jq -r '.subnets|join(",")' <<<"$p")],securityGroups=[$(jq -r .security_group <<<"$p")],assignPublicIp=DISABLED}"
```

Check that it exited with 0 (log group `/ns-<env>/db-bootstrap`).

## 4. Secrets set by hand

`tofu output secrets_to_set_by_hand` lists the secrets created empty. Set each one **from an operator's terminal**, never through GitHub or a chat:

```sh
aws secretsmanager put-secret-value --secret-id ns-<env>/<name> --secret-string file://value.txt && shred -u value.txt
```

| Secret | Value |
| --- | --- |
| `field_keys` | Field-level encryption (ADR-0031): `key-id:base64-key`, comma-separated, **first key encrypts**, all decrypt. Generate a key with `python3 -c "import os,base64;print(base64.b64encode(os.urandom(32)).decode())"` and use a dated id such as `k2027a` |
| `field_index_key` | The blind-index key: base64 of 32 random bytes, generated the same way. **Never changes** except with a re-index (ADR-0031) |
| `smtp_user`, `smtp_password` | SES SMTP credentials for the cell's region (SES console → SMTP settings → create credentials). They belong to an IAM user that may only send e-mail |
| `sentry_dsn` | The project's DSN from Sentry. It may stay empty: error reporting is then off |

**Keep a copy of `field_keys` and `field_index_key` outside AWS** (in two separate password-manager vaults held by two people). Losing them loses every encrypted identity number, and backups do not help.

The services read secrets when a task starts. After setting or changing one, start new tasks: run a deploy, or for one service:

```sh
aws ecs update-service --cluster ns-<env> --service <service> --force-new-deployment
```

## 5. First deploy

1. Set the repository variable `DEPLOY_ENABLED` to `true`.
2. Actions → deploy → Run workflow on `main`, with no inputs. This builds the current commit and deploys it to staging. Production then waits for approval.
3. Check staging:
   - `https://<staff-domain>/api/v1/health` answers 200;
   - the staff app and the portal load;
   - the alarms are in `OK`, apart from `INSUFFICIENT_DATA` on new metrics;
   - in ECS, every service has its desired number of running tasks.
4. Every later merge to main that passes CI deploys to staging by itself.

The first organization and its administrator have no sign-up flow yet; they are created from a one-off task once that command exists (it is not part of S0.2).

## 6. Deploying to production

A run that has deployed to staging waits at **deploy production**. A reviewer other than the author of the change:

1. checks staging (the health route, and the screens the change touched);
2. approves the run in GitHub.

The job copies the same image digest into the production registry, migrates, rolls the services and publishes the apps. Production deploys run one at a time. If several runs are waiting, approve the newest and reject the older ones; each deploy carries everything before it.

## 7. Rolling back

A deploy that fails stops by itself:
- If the migrations fail, the services keep running the previous build.
- If new tasks never become healthy, the ECS circuit breaker returns the service to its previous revision.
- In both cases the apps are not switched.

To go back to an earlier build on purpose:

1. Find the commit SHA of the build to return to: an earlier successful run of the deploy workflow.
2. Actions → deploy → Run workflow on `main`:
   - **staging:** `image_tag` = that SHA;
   - **production only:** `image_tag` = that SHA and `production_only` ticked. It still waits for approval.
3. The run does not build or migrate backwards. The migration task runs with the old image, finds nothing to apply, and exits 0. The services and the apps go back to that build.

Without GitHub, an operator with the deploy role can run `infra/scripts/deploy.sh <env> <sha>`.

**Schema:** migrations are expand-then-contract (ADR-0011), so the previous build works on the current schema. A migration is never reversed in production. A bad one is fixed by a new forward migration.

The window for rollback is 100 images (ECR keeps the last 100) and 90 days of app builds. Older builds are rebuilt from their commit.

## 8. Restoring the database

The targets are RPO ≤ 15 minutes and RTO ≤ 4 hours (RELIABILITY_AND_DR_PLAN). Automated backups allow point-in-time restore for 35 days in production, 7 in staging. A restore always goes to a **new instance**, and the current one is kept until the restore is confirmed.

1. **Decide the point in time:** just before the damage. Note it in UTC.
2. **Stop writes.** Note each service's running count (`aws ecs describe-services`), then scale the API, workers, beat and relay to 0:

   ```sh
   aws ecs update-service --cluster ns-<env> --service <service> --desired-count 0
   ```

   Run it for each service. The apps show the API as unavailable.
3. **Restore:**

   ```sh
   aws rds restore-db-instance-to-point-in-time \
     --source-db-instance-identifier ns-<env> \
     --target-db-instance-identifier ns-<env>-restore-<yyyymmddhhmm> \
     --restore-time <yyyy-mm-ddThh:mm:ssZ> \
     --db-subnet-group-name ns-<env> --vpc-security-group-ids <db security group> \
     --db-parameter-group-name ns-<env>-pg17 --no-publicly-accessible --multi-az
   aws rds wait db-instance-available --db-instance-identifier ns-<env>-restore-<yyyymmddhhmm>
   ```

   Copy the subnet group, the security group and the parameter group from `aws rds describe-db-instances --db-instance-identifier ns-<env>`. The restored instance keeps the KMS key, and the roles and passwords as they were at that time.
4. **Check the copy** from a one-off task on the restored host: the latest rows look right, and `manage.py showmigrations` matches the code.
5. **Switch.** Rename the old instance to `ns-<env>-old-<date>` and the restored one to `ns-<env>` with `aws rds modify-db-instance --new-db-instance-identifier ... --apply-immediately`, in that order. The address the services use then points to the restored instance.

   OpenTofu still tracks the old instance (by its resource ID, which a rename keeps), so point the state at the new one:

   ```sh
   tofu state rm module.cell.aws_db_instance.this
   tofu import module.cell.aws_db_instance.this ns-<env>
   tofu plan
   ```

   The plan must not replace the database. Fix the remaining drift with `tofu apply`, for example the backup window or the RDS-managed master password, which a restore may not carry over.
6. **Start again.** Restart PgBouncer (`--force-new-deployment`), scale the services back to the counts noted in step 2 (OpenTofu ignores desired counts once a service exists), then check the health route.
7. **Afterwards:**
   - keep the old instance stopped for 7 days, then delete it (with a final snapshot);
   - record the times reached against RPO and RTO in the incident.

Tenant exports in the `backups` bucket are under Object Lock for 28 days. Deleting them early needs governance-bypass rights, which nobody holds day to day, and two people (RELIABILITY_AND_DR_PLAN).

**Restore drill:** run steps 3 and 4 on staging every quarter, without the switch, and delete the copy afterwards. The local drill's checks (`devtools/drill.py`: rows, schema, row-level security, grants, isolation as the app role) compare any two databases and can be pointed at the original and the restored instance. The roadmap's exit criterion for S0.2 is a first drill that meets RPO and RTO.

## 9. Rotating secrets

| Secret | How |
| --- | --- |
| Django secret key | `tofu apply -replace=module.cell.random_password.generated[\"django_secret_key\"]`, then deploy. Everyone is signed out |
| Database passwords (`ns_app`, `ns_owner`) | `tofu apply -replace=module.cell.random_password.generated[\"db_app_password\"]` (or `db_owner_password`), run the db-bootstrap task again (section 3.5; it sets the passwords), then deploy and restart PgBouncer. There is a short window of failed connections. Do it in a quiet hour |
| RDS master password | Managed by RDS: `aws rds modify-db-instance --db-instance-identifier ns-<env> --rotate-master-user-password --apply-immediately`. Nothing else changes |
| Cache token | `-replace=...["cache_token"]`. ElastiCache changes its token in place; then deploy. Sessions and the cache start empty |
| Origin header | `-replace=...["origin_header"]`. The load balancer and CloudFront change in the same apply; a few requests may get 403 for a minute |
| Field keys | Add a new key **first** in `field_keys` and keep the old ones (section 4), then deploy. Existing values decrypt with the old key until the re-encryption command (ADR-0031; to be written with the first rotation) has run. Remove the old key only after that |
| Field index key | Only together with a re-index (ADR-0031) |
| SMTP credentials | Create new SES SMTP credentials, put them (section 4), deploy, then delete the old IAM access key |
| Sentry DSN | Put the new DSN, then deploy |
| Deploy role | Nothing to rotate: GitHub gets one-hour credentials per job |

After a rotation, check the health route and the alarms.

## 10. Changing infrastructure

Infrastructure changes go through review like code. Then an operator runs `tofu plan` and `tofu apply` in `infra/tofu/envs/<env>`: staging first, production after the same change has been on staging. The deploy pipeline cannot change infrastructure. The image and task revisions it sets are ignored by OpenTofu (`ignore_changes`), so an apply does not roll a service back to an older image.
