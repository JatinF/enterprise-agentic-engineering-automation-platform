# SiliconForge AI — Reference Kubernetes Infrastructure Module (Validated IaC Template)
# Note: Provisioning against live cloud accounts requires cloud credentials and `terraform apply`.

terraform {
  required_version = ">= 1.6.0"
}

variable "cluster_name" {
  type        = string
  default     = "siliconforge-prod"
  description = "Target Kubernetes cluster identifier (EKS / AKS / GKE)."
}

variable "cloud_provider" {
  type        = string
  default     = "aws"
  description = "Cloud target profile: aws, azure, or gcp."
  validation {
    condition     = contains(["aws", "azure", "gcp"], var.cloud_provider)
    error_message = "cloud_provider must be one of aws, azure, or gcp."
  }
}

variable "region" {
  type        = string
  default     = "us-west-2"
  description = "Deployment region."
}

variable "environment" {
  type        = string
  default     = "staging"
  description = "Environment tier (development, staging, production)."
}

variable "namespace" {
  type        = string
  default     = "siliconforge"
  description = "Kubernetes namespace for SiliconForge AI workloads."
}

locals {
  common_tags = {
    project     = "siliconforge-ai"
    environment = var.environment
    managed_by  = "terraform"
  }
}

output "deployment_profile" {
  description = "Resolved multi-cloud deployment profile metadata."
  value = {
    cluster_name   = var.cluster_name
    cloud_provider = var.cloud_provider
    region         = var.region
    namespace      = var.namespace
    tags           = local.common_tags
  }
}
