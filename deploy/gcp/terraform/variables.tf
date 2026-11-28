variable "project_id" {
  description = "Your Google Cloud project id (deploy/gcp/run.sh passes GOOGLE_CLOUD_PROJECT from .env)."
  type        = string
}

variable "region" {
  description = "Where the gateway, its database, its secrets and its images live. Vertex AI is called on global."
  type        = string
  default     = "europe-west2"
}

variable "github_repository" {
  description = "owner/name of the repository whose deploy workflow may sign in (Chapter 28)."
  type        = string
  default     = "fluxorsoft/the-switchboard"
}

variable "db_tier" {
  description = "Cloud SQL machine type. db-f1-micro is the smallest (shared core, 0.6 GB): fine for a lab, not for a bank."
  type        = string
  default     = "db-f1-micro"
}
