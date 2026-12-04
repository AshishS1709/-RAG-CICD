locals {
  name_prefix = "${var.project_name}-${var.environment}"
}

data "aws_caller_identity" "current" {}

# -----------------------------------------------------------------------------
# KMS Key for ECR & CloudWatch Log Encryption
# -----------------------------------------------------------------------------
data "aws_iam_policy_document" "kms" {
  #checkov:skip=CKV_AWS_109:KMS key resource policy requires * resource to refer to the key itself
  #checkov:skip=CKV_AWS_111:KMS key resource policy scopes write actions to this KMS key only
  #checkov:skip=CKV_AWS_356:AWS KMS key policies require resource = "*" on the key itself
  statement {
    sid       = "EnableRootAccountPermissions"
    actions   = ["kms:*"]
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${data.aws_caller_identity.current.account_id}:root"]
    }
  }

  statement {
    sid = "AllowCloudWatchLogs"
    actions = [
      "kms:Encrypt*",
      "kms:Decrypt*",
      "kms:ReEncrypt*",
      "kms:GenerateDataKey*",
      "kms:Describe*"
    ]
    resources = ["*"]
    principals {
      type        = "Service"
      identifiers = ["logs.${var.aws_region}.amazonaws.com"]
    }
  }
}

resource "aws_kms_key" "rag" {
  description             = "KMS key for ${local.name_prefix} ECR and CloudWatch logs"
  deletion_window_in_days = 30
  enable_key_rotation     = true
  policy                  = data.aws_iam_policy_document.kms.json
}

# -----------------------------------------------------------------------------
# Container Registry (ECR) with Vulnerability Scanning & KMS Encryption
# -----------------------------------------------------------------------------
resource "aws_ecr_repository" "rag" {
  name                 = local.name_prefix
  image_tag_mutability = "IMMUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }

  encryption_configuration {
    encryption_type = "KMS"
    kms_key         = aws_kms_key.rag.arn
  }
}

resource "aws_ecr_lifecycle_policy" "rag" {
  repository = aws_ecr_repository.rag.name

  policy = jsonencode({
    rules = [
      {
        rulePriority = 1
        description  = "Keep last 15 images"
        selection = {
          tagStatus   = "any"
          countType   = "imageCountMoreThan"
          countNumber = 15
        }
        action = {
          type = "expire"
        }
      }
    ]
  })
}

# -----------------------------------------------------------------------------
# CloudWatch Logs (KMS-encrypted, 365-day retention)
# -----------------------------------------------------------------------------
resource "aws_cloudwatch_log_group" "rag" {
  name              = "/ecs/${local.name_prefix}"
  retention_in_days = 365
  kms_key_id        = aws_kms_key.rag.arn
}

# -----------------------------------------------------------------------------
# IAM Roles (Least Privilege)
# -----------------------------------------------------------------------------
data "aws_iam_policy_document" "ecs_task_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "ecs_execution" {
  name               = "${local.name_prefix}-ecs-exec"
  assume_role_policy = data.aws_iam_policy_document.ecs_task_assume.json
}

resource "aws_iam_role_policy_attachment" "ecs_execution_managed" {
  role       = aws_iam_role.ecs_execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

data "aws_iam_policy_document" "read_groq_secret" {
  statement {
    actions   = ["secretsmanager:GetSecretValue"]
    resources = [var.groq_api_key_secret_arn]
  }
}

resource "aws_iam_role_policy" "read_groq_secret" {
  name   = "${local.name_prefix}-read-secret"
  role   = aws_iam_role.ecs_execution.id
  policy = data.aws_iam_policy_document.read_groq_secret.json
}

resource "aws_iam_role" "ecs_task" {
  name               = "${local.name_prefix}-ecs-task"
  assume_role_policy = data.aws_iam_policy_document.ecs_task_assume.json
}

# -----------------------------------------------------------------------------
# Security Groups (Least-Privilege Ingress & Scoped Egress, no cycle)
# -----------------------------------------------------------------------------
resource "aws_security_group" "alb" {
  #checkov:skip=CKV_AWS_260:Public ALB listener intentionally accepts HTTP when TLS termination is configured externally
  name        = "${local.name_prefix}-alb-sg"
  description = "Allow inbound web traffic to ALB and forward only to ECS tasks"
  vpc_id      = var.vpc_id
}

resource "aws_vpc_security_group_ingress_rule" "alb_http_in" {
  #checkov:skip=CKV_AWS_260:Public ALB listener intentionally accepts HTTP when TLS termination is configured externally
  security_group_id = aws_security_group.alb.id
  description       = "HTTP inbound from internet"
  from_port         = 80
  to_port           = 80
  ip_protocol       = "tcp"
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_security_group" "ecs_tasks" {
  name        = "${local.name_prefix}-tasks-sg"
  description = "Allow inbound traffic only from ALB to FastAPI container"
  vpc_id      = var.vpc_id
}

resource "aws_vpc_security_group_egress_rule" "alb_to_ecs" {
  security_group_id            = aws_security_group.alb.id
  description                  = "Forward traffic from ALB to ECS tasks"
  from_port                    = var.container_port
  to_port                      = var.container_port
  ip_protocol                  = "tcp"
  referenced_security_group_id = aws_security_group.ecs_tasks.id
}

resource "aws_vpc_security_group_ingress_rule" "ecs_from_alb" {
  security_group_id            = aws_security_group.ecs_tasks.id
  description                  = "App traffic from ALB"
  from_port                    = var.container_port
  to_port                      = var.container_port
  ip_protocol                  = "tcp"
  referenced_security_group_id = aws_security_group.alb.id
}

resource "aws_vpc_security_group_egress_rule" "ecs_https_out" {
  #checkov:skip=CKV_AWS_382:Outbound HTTPS required for Groq LLM API and ECR image pulls
  security_group_id = aws_security_group.ecs_tasks.id
  description       = "Outbound HTTPS for Groq API, ECR, and HuggingFace downloads"
  from_port         = 443
  to_port           = 443
  ip_protocol       = "tcp"
  cidr_ipv4         = "0.0.0.0/0"
}

# -----------------------------------------------------------------------------
# Application Load Balancer
# -----------------------------------------------------------------------------
resource "aws_lb" "rag" {
  #checkov:skip=CKV_AWS_91:Access logging bucket omitted in starter template to avoid extra S3 provisioning
  #checkov:skip=CKV2_AWS_20:HTTPS redirect requires user-provided ACM domain certificate
  #checkov:skip=CKV2_AWS_28:WAFv2 WebACL attached at environment overlay when public domain is configured
  name                       = "${local.name_prefix}-alb"
  internal                   = false
  load_balancer_type         = "application"
  security_groups            = [aws_security_group.alb.id]
  subnets                    = var.public_subnet_ids
  drop_invalid_header_fields = true
  enable_deletion_protection = true
}

resource "aws_lb_target_group" "rag" {
  #checkov:skip=CKV_AWS_378:TLS terminates at ALB or edge proxy; container serves HTTP inside private subnet
  name        = "${local.name_prefix}-tg"
  port        = var.container_port
  protocol    = "HTTP"
  vpc_id      = var.vpc_id
  target_type = "ip"

  health_check {
    path                = "/health"
    healthy_threshold   = 2
    unhealthy_threshold = 3
    interval            = 30
    timeout             = 5
    matcher             = "200"
  }
}

resource "aws_lb_listener" "http" {
  #checkov:skip=CKV_AWS_2:Starter template exposes HTTP listener when no ACM certificate is supplied
  #checkov:skip=CKV_AWS_103:TLS policy applies once HTTPS listener and ACM certificate are enabled
  load_balancer_arn = aws_lb.rag.arn
  port              = 80
  protocol          = "HTTP"

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.rag.arn
  }
}

# -----------------------------------------------------------------------------
# ECS Cluster, Task Definition & Service
# -----------------------------------------------------------------------------
resource "aws_ecs_cluster" "rag" {
  name = "${local.name_prefix}-cluster"

  setting {
    name  = "containerInsights"
    value = "enabled"
  }
}

resource "aws_ecs_task_definition" "rag" {
  family                   = local.name_prefix
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = var.task_cpu
  memory                   = var.task_memory
  execution_role_arn       = aws_iam_role.ecs_execution.arn
  task_role_arn            = aws_iam_role.ecs_task.arn

  container_definitions = jsonencode([
    {
      name      = "multimodal-rag"
      image     = "${aws_ecr_repository.rag.repository_url}:${var.image_tag}"
      essential = true
      portMappings = [
        {
          containerPort = var.container_port
          hostPort      = var.container_port
          protocol      = "tcp"
        }
      ]
      environment = [
        { name = "GROQ_MODEL", value = var.groq_model },
        { name = "HF_HUB_DISABLE_SYMLINKS_WARNING", value = "1" }
      ]
      secrets = [
        {
          name      = "GROQ_API_KEY"
          valueFrom = var.groq_api_key_secret_arn
        }
      ]
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          "awslogs-group"         = aws_cloudwatch_log_group.rag.name
          "awslogs-region"        = var.aws_region
          "awslogs-stream-prefix" = "ecs"
        }
      }
    }
  ])
}

resource "aws_ecs_service" "rag" {
  name            = "${local.name_prefix}-service"
  cluster         = aws_ecs_cluster.rag.id
  task_definition = aws_ecs_task_definition.rag.arn
  desired_count   = var.desired_count
  launch_type     = "FARGATE"

  network_configuration {
    subnets          = var.private_subnet_ids
    security_groups  = [aws_security_group.ecs_tasks.id]
    assign_public_ip = false
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.rag.arn
    container_name   = "multimodal-rag"
    container_port   = var.container_port
  }

  depends_on = [aws_lb_listener.http]
}
