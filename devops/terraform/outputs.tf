output "ecr_repository_url" {
  description = "ECR repository URL for Multimodal RAG container images"
  value       = aws_ecr_repository.rag.repository_url
}

output "ecs_cluster_name" {
  description = "ECS Cluster name"
  value       = aws_ecs_cluster.rag.name
}

output "ecs_service_name" {
  description = "ECS Fargate Service name"
  value       = aws_ecs_service.rag.name
}

output "alb_dns_name" {
  description = "Public DNS name of the Application Load Balancer"
  value       = aws_lb.rag.dns_name
}
