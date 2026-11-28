output "image_repo" {
  value = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.gateway.repository_id}"
}

output "build_bucket" {
  value = google_storage_bucket.build.name
}

output "sql_connection_name" {
  value = google_sql_database_instance.gateway.connection_name
}

output "gateway_service_account" {
  value = google_service_account.gateway.email
}

output "deployer_service_account" {
  value = google_service_account.deployer.email
}

output "workload_identity_provider" {
  value = google_iam_workload_identity_pool_provider.github.name
}

output "builder_service_account" {
  value = google_service_account.builder.email
}
