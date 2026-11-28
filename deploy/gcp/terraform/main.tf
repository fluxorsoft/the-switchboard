# Chapter 26: what Fernhollow's gateway needs on Google Cloud, before the first deploy.
#
#   Artifact Registry   the gateway images (pinned LiteLLM + Fernhollow's config), one tag per Git commit
#   Cloud SQL           PostgreSQL 16 for LiteLLM's keys, teams, budgets and spend logs (smallest tier)
#   Secret Manager      the master key, the salt key, the UI password, the database URL, the CI smoke-test key
#   Service accounts    switchboard-gateway: the identity Cloud Run runs LiteLLM as (no key file anywhere)
#                       switchboard-deployer: what GitHub Actions becomes through Workload Identity Federation
#   Workload Identity   a pool and a GitHub provider that trusts one workflow file in one repository (Chapter 28)
#
# The Cloud Run service itself is not here: deploy/gcp/deploy.sh makes each revision, so a config change is a
# new revision you can roll back (Chapter 29). Terraform owns the things that change rarely; the deploy owns the
# thing that changes often.

data "google_project" "this" {}

locals {
  services = ["run.googleapis.com", "sqladmin.googleapis.com", "secretmanager.googleapis.com",
    "artifactregistry.googleapis.com", "cloudbuild.googleapis.com", "iamcredentials.googleapis.com",
  "sts.googleapis.com", "aiplatform.googleapis.com", "modelarmor.googleapis.com"]
  labels = { app = "the-switchboard", team = "platform" }
}

resource "google_project_service" "apis" {
  for_each           = toset(local.services)
  service            = each.value
  disable_on_destroy = false
}

# ---- Images -----------------------------------------------------------------------------------------------------
resource "google_artifact_registry_repository" "gateway" {
  location      = var.region
  repository_id = "switchboard"
  format        = "DOCKER"
  description   = "Fernhollow's gateway images: pinned LiteLLM plus the config in Git"
  labels        = local.labels
  depends_on    = [google_project_service.apis]
}

# Cloud Build's source uploads (deploy.sh from a laptop). Emptied after a day; deleted with everything else.
resource "google_storage_bucket" "build" {
  name                        = "${var.project_id}-switchboard-build"
  location                    = var.region
  force_destroy               = true
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  labels                      = local.labels
  lifecycle_rule {
    condition { age = 1 }
    action { type = "Delete" }
  }
}

# ---- The database -----------------------------------------------------------------------------------------------
resource "google_sql_database_instance" "gateway" {
  name                = "switchboard-db"
  database_version    = "POSTGRES_16"
  region              = var.region
  deletion_protection = false # a lab: terraform destroy must be able to remove it
  settings {
    edition           = "ENTERPRISE" # db-f1-micro exists only in the Enterprise edition
    tier              = var.db_tier
    availability_type = "ZONAL"
    disk_type         = "PD_HDD"
    disk_size         = 10
    disk_autoresize   = false
    user_labels       = local.labels
    backup_configuration {
      enabled = false # a bank turns this on (and point-in-time recovery); the lab saves the cost
    }
    ip_configuration {
      ipv4_enabled = true # reached only through the Cloud SQL connector: no authorised networks at all
      ssl_mode     = "ENCRYPTED_ONLY"
    }
  }
  depends_on = [google_project_service.apis]
}

resource "google_sql_database" "litellm" {
  name     = "litellm"
  instance = google_sql_database_instance.gateway.name
}

resource "random_password" "db" {
  length  = 32
  special = false # it goes into a URL
}

resource "google_sql_user" "litellm" {
  name     = "litellm"
  instance = google_sql_database_instance.gateway.name
  password = random_password.db.result
}

# ---- Secrets ----------------------------------------------------------------------------------------------------
resource "random_password" "master_key" {
  length  = 40
  special = false
}

resource "random_password" "salt_key" {
  length  = 40
  special = false
}

resource "random_password" "ui" {
  length  = 24
  special = false
}

locals {
  connection_name = google_sql_database_instance.gateway.connection_name
  secrets = {
    "switchboard-master-key" = "sk-${random_password.master_key.result}"
    "switchboard-salt-key"   = "sk-${random_password.salt_key.result}"
    "switchboard-ui-password" = random_password.ui.result
    # LiteLLM reaches the database through the Cloud SQL connector's Unix socket, /cloudsql/<connection name>.
    # The socket is named twice: as ?host= for Prisma, and percent-encoded as the host for libpq, because
    # LiteLLM v1.111.0's migration lock drops ?host= before it connects (found in the lab; README, Part 7).
    "switchboard-database-url" = "postgresql://litellm:${random_password.db.result}@${urlencode("/cloudsql/${local.connection_name}")}/litellm?host=/cloudsql/${local.connection_name}"
  }
}

resource "google_secret_manager_secret" "gateway" {
  for_each  = local.secrets
  secret_id = each.key
  labels    = local.labels
  replication {
    user_managed {
      replicas { location = var.region } # the secrets stay in London
    }
  }
  depends_on = [google_project_service.apis]
}

resource "google_secret_manager_secret_version" "gateway" {
  for_each    = local.secrets
  secret      = google_secret_manager_secret.gateway[each.key].id
  secret_data = each.value
}

# The CI smoke-test key: a LiteLLM virtual key with a tiny budget. labs/ch26 creates it and adds the version.
resource "google_secret_manager_secret" "ci_key" {
  secret_id = "switchboard-ci-key"
  labels    = local.labels
  replication {
    user_managed {
      replicas { location = var.region }
    }
  }
  depends_on = [google_project_service.apis]
}

# ---- The gateway's own identity ------------------------------------------------------------------------------------
resource "google_service_account" "gateway" {
  account_id   = "switchboard-gateway"
  display_name = "Fernhollow AI gateway (LiteLLM on Cloud Run)"
}

resource "google_project_iam_member" "gateway" {
  for_each = toset(["roles/aiplatform.user", "roles/modelarmor.user", "roles/cloudsql.client"])
  project  = var.project_id
  role     = each.value
  member   = google_service_account.gateway.member
}

resource "google_secret_manager_secret_iam_member" "gateway" {
  for_each  = local.secrets
  secret_id = google_secret_manager_secret.gateway[each.key].id
  role      = "roles/secretmanager.secretAccessor"
  member    = google_service_account.gateway.member
}

# ---- The deployer (GitHub Actions, keyless) -------------------------------------------------------------------------
resource "google_service_account" "deployer" {
  account_id   = "switchboard-deployer"
  display_name = "Deploys the gateway from GitHub Actions (Workload Identity Federation)"
}

resource "google_project_iam_member" "deployer_run" {
  project = var.project_id
  role    = "roles/run.developer"
  member  = google_service_account.deployer.member
}

resource "google_service_account_iam_member" "deployer_acts_as_gateway" {
  service_account_id = google_service_account.gateway.name
  role               = "roles/iam.serviceAccountUser"
  member             = google_service_account.deployer.member
}

resource "google_artifact_registry_repository_iam_member" "deployer_push" {
  location   = google_artifact_registry_repository.gateway.location
  repository = google_artifact_registry_repository.gateway.name
  role       = "roles/artifactregistry.writer"
  member     = google_service_account.deployer.member
}

resource "google_secret_manager_secret_iam_member" "deployer_ci_key" {
  secret_id = google_secret_manager_secret.ci_key.id
  role      = "roles/secretmanager.secretAccessor"
  member    = google_service_account.deployer.member
}

resource "google_iam_workload_identity_pool" "github" {
  workload_identity_pool_id = "switchboard-github"
  display_name              = "GitHub: the-switchboard"
  depends_on                = [google_project_service.apis]
}

resource "google_iam_workload_identity_pool_provider" "github" {
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "github"
  display_name                       = "GitHub Actions OIDC"
  attribute_mapping = {
    "google.subject"       = "assertion.sub"
    "attribute.repository" = "assertion.repository"
    "attribute.ref"        = "assertion.ref"
    "attribute.workflow"   = "assertion.workflow_ref"
  }
  # Only the deploy workflow, from main, in this one repository, may sign in. A pull request's workflow cannot.
  attribute_condition = "assertion.repository == '${var.github_repository}' && assertion.ref == 'refs/heads/main' && assertion.workflow_ref.startsWith('${var.github_repository}/.github/workflows/gateway-deploy.yml@')"
  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}

resource "google_service_account_iam_member" "github_is_deployer" {
  service_account_id = google_service_account.deployer.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/attribute.repository/${var.github_repository}"
}

# ---- Cloud Build's identity for laptop builds (deploy/gcp/gw.sh build) --------------------------------------------
# Its own account with three narrow roles, rather than the Compute Engine default account.
resource "google_service_account" "builder" {
  account_id   = "switchboard-builder"
  display_name = "Builds the gateway image in Cloud Build"
}

resource "google_storage_bucket_iam_member" "builder_source" {
  bucket = google_storage_bucket.build.name
  role   = "roles/storage.objectViewer"
  member = google_service_account.builder.member
}

resource "google_artifact_registry_repository_iam_member" "builder_push" {
  location   = google_artifact_registry_repository.gateway.location
  repository = google_artifact_registry_repository.gateway.name
  role       = "roles/artifactregistry.writer"
  member     = google_service_account.builder.member
}

resource "google_project_iam_member" "builder_logs" {
  project = var.project_id
  role    = "roles/logging.logWriter"
  member  = google_service_account.builder.member
}
