variable "aws_region" {
  description = "AWS region for deploying the Multimodal RAG service"
  type        = string
  default     = "us-east-1"
}

variable "project_name" {
  description = "Project identifier used for naming resources"
  type        = string
  default     = "multimodal-rag"
}

variable "environment" {
  description = "Deployment environment (dev, staging, prod)"
  type        = string
  default     = "prod"
}

variable "container_port" {
  description = "FastAPI application port"
  type        = number
  default     = 8000
}

variable "image_tag" {
  description = "Container image tag pushed to ECR"
  type        = string
  default     = "latest"
}

variable "desired_count" {
  description = "Number of ECS Fargate tasks"
  type        = number
  default     = 2
}

variable "task_cpu" {
  description = "Fargate task CPU units (1024 = 1 vCPU)"
  type        = number
  default     = 2048
}

variable "task_memory" {
  description = "Fargate task memory in MiB"
  type        = number
  default     = 4096
}

variable "groq_model" {
  description = "Default Groq LLM model identifier"
  type        = string
  default     = "qwen/qwen3.8-27b"
}

variable "groq_api_key_secret_arn" {
  description = "ARN of the AWS Secrets Manager secret storing GROQ_API_KEY"
  type        = string
}

variable "vpc_id" {
  description = "Target VPC ID"
  type        = string
}

variable "public_subnet_ids" {
  description = "Public subnet IDs for the Application Load Balancer"
  type        = list(string)
}

variable "private_subnet_ids" {
  description = "Private subnet IDs for ECS Fargate tasks"
  type        = list(string)
}
