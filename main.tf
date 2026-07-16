# Terraform configuration for FDE Project Evaluator Assessment
# Configures the target cloud infrastructure (GCP) and secure secret management.

terraform {
  required_version = ">= 1.0.0"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 5.0"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

variable "project_id" {
  type        = string
  description = "The GCP Project ID where resources will be deployed."
}

variable "region" {
  type        = string
  default     = "us-central1"
  description = "The target region for GCP resources."
}

# ---------------------------------------------------------------------------
# 1. Secure Secret Management (Secret Manager)
# ---------------------------------------------------------------------------
# Define secret for Google API Key
resource "google_secret_manager_secret" "google_api_key" {
  secret_id = "GOOGLE_API_KEY"

  replication {
    auto {}
  }
}

# ---------------------------------------------------------------------------
# 2. Compute Infrastructure (Cloud Run Service)
# ---------------------------------------------------------------------------
# Service Account for the Agent App
resource "google_service_account" "agent_runner_sa" {
  account_id   = "agent-runner-sa"
  display_name = "Service Account for ADK Agent Runner"
}

# Grant the Service Account access to the API key secret
resource "google_secret_manager_secret_iam_member" "api_key_accessor" {
  secret_id = google_secret_manager_secret.google_api_key.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.agent_runner_sa.email}"
}

# Deploy Agent as a Cloud Run Service (Standard Deployment)
resource "google_cloud_run_v2_service" "agent_service" {
  name     = "weather-agent-service"
  location = var.region
  ingress  = "INGRESS_TRAFFIC_ALL"

  template {
    service_account = google_service_account.agent_runner_sa.email

    containers {
      image = "${var.region}-docker.pkg.dev/${var.project_id}/agent-repo/weather-agent:latest"

      env {
        name  = "GOOGLE_CLOUD_PROJECT"
        value = var.project_id
      }
      env {
        name  = "GOOGLE_CLOUD_LOCATION"
        value = var.region
      }
      env {
        name  = "GOOGLE_GENAI_USE_ENTERPRISE"
        value = "TRUE"
      }
      
      # Inject secret as env var or volume.
      # Here we reference the secret in Secret Manager.
      env {
        name = "GOOGLE_API_KEY"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.google_api_key.secret_id
            version = "latest"
          }
        }
      }

      resources {
        limits = {
          cpu    = "1.0"
          memory = "512Mi"
        }
      }
    }
  }

  depends_on = [
    google_secret_manager_secret_iam_member.api_key_accessor
  ]
}

# Allow public access if needed (for assessment portal access)
resource "google_cloud_run_v2_service_iam_member" "public_access" {
  name   = google_cloud_run_v2_service.agent_service.name
  location = google_cloud_run_v2_service.agent_service.location
  role   = "roles/run.invoker"
  member = "allUsers"
}

# ---------------------------------------------------------------------------
# 3. Persistent Database (Cloud SQL for PostgreSQL / SQLite if local)
# ---------------------------------------------------------------------------
# For production, we would use Cloud SQL, but for this assessment,
# SQLite in /tmp or a Cloud Storage bucket might be used.
# Here we show the Cloud SQL setup structure if needed:
# resource "google_sql_database_instance" "master" { ... }
