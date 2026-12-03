variable "demo_stop_at_kst" {
  description = "Optional one-time stop time in Asia/Seoul (YYYY-MM-DDTHH:MM:SS)."
  type        = string
  default     = null
}

resource "aws_scheduler_schedule_group" "demo_stop" {
  count = var.demo_stop_at_kst == null ? 0 : 1
  name  = "caife-demo-stop"
}

resource "aws_iam_role" "demo_stop" {
  count = var.demo_stop_at_kst == null ? 0 : 1
  name  = "caife-demo-scheduler-stop"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "scheduler.amazonaws.com" }
      Condition = {
        ArnEquals = { "aws:SourceArn" = aws_scheduler_schedule_group.demo_stop[0].arn }
      }
    }]
  })
}

resource "aws_iam_role_policy" "demo_stop" {
  count = var.demo_stop_at_kst == null ? 0 : 1
  name  = "stop-caife-demo-instance"
  role  = aws_iam_role.demo_stop[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "ec2:StopInstances"
      Resource = aws_instance.demo.arn
    }]
  })
}

resource "aws_scheduler_schedule" "demo_stop" {
  count                        = var.demo_stop_at_kst == null ? 0 : 1
  name                         = "stop-caife-demo"
  group_name                   = aws_scheduler_schedule_group.demo_stop[0].name
  schedule_expression          = "at(${var.demo_stop_at_kst})"
  schedule_expression_timezone = "Asia/Seoul"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = "arn:aws:scheduler:::aws-sdk:ec2:stopInstances"
    role_arn = aws_iam_role.demo_stop[0].arn
    input    = jsonencode({ InstanceIds = [aws_instance.demo.id] })

    retry_policy {
      maximum_event_age_in_seconds = 3600
      maximum_retry_attempts       = 3
    }
  }

  depends_on = [aws_iam_role_policy.demo_stop]
}
