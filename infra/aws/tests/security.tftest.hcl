variables {
  demo_stop_at_kst = null
}

mock_provider "aws" {
  mock_data "aws_partition" {
    defaults = { partition = "aws" }
  }

  mock_data "aws_availability_zones" {
    defaults = { names = ["ap-northeast-2a"] }
  }

  mock_data "aws_ssm_parameter" {
    defaults = { value = "ami-0123456789abcdef0" }
  }
}

run "demo_security" {
  command = plan

  variables {
    demo_domain = "demo.example.com"
  }

  assert {
    condition = (
      aws_vpc_security_group_ingress_rule.https.from_port == 443 &&
      aws_vpc_security_group_ingress_rule.https.to_port == 443 &&
      aws_vpc_security_group_egress_rule.https.from_port == 443 &&
      aws_vpc_security_group_egress_rule.https.to_port == 443
    )
    error_message = "The demo uses HTTPS for ingress and egress."
  }

  assert {
    condition = (
      aws_instance.demo.metadata_options[0].http_tokens == "required" &&
      aws_instance.demo.metadata_options[0].http_put_response_hop_limit == 1 &&
      aws_instance.demo.root_block_device[0].encrypted &&
      aws_ebs_volume.data.encrypted
    )
    error_message = "IMDSv2 and encryption for both volumes are required."
  }

  assert {
    condition = (
      aws_s3_bucket_public_access_block.releases.block_public_acls &&
      aws_s3_bucket_public_access_block.releases.block_public_policy &&
      aws_s3_bucket_public_access_block.releases.ignore_public_acls &&
      aws_s3_bucket_public_access_block.releases.restrict_public_buckets
    )
    error_message = "All S3 public access blocks must stay enabled."
  }

  assert {
    condition     = aws_instance.demo.instance_type == "t3.medium"
    error_message = "The default should be the demo-sized EC2 instance."
  }

  assert {
    condition     = length(aws_budgets_budget.monthly) == 0
    error_message = "The budget is skipped when no alert email is set."
  }
}

run "budget_alert" {
  command = plan

  variables {
    demo_domain        = "demo.example.com"
    budget_alert_email = "alerts@example.com"
  }

  assert {
    condition = (
      length(aws_budgets_budget.monthly) == 1 &&
      aws_budgets_budget.monthly[0].limit_amount == "20.00" &&
      aws_budgets_budget.monthly[0].limit_unit == "USD" &&
      aws_budgets_budget.monthly[0].time_unit == "MONTHLY"
    )
    error_message = "An alert email creates a monthly 20 USD cost budget."
  }
}

run "demo_without_domain" {
  command = apply

  override_resource {
    target = aws_eip.web
    values = { public_ip = "203.0.113.12" }
  }

  assert {
    condition     = output.demo_url == "https://203.0.113.12"
    error_message = "With no domain, the demo URL must use the allocated public IPv4 address."
  }
}

run "demo_scheduled_stop" {
  command = apply

  variables {
    demo_domain      = "demo.example.com"
    demo_stop_at_kst = "2026-12-07T00:00:00"
  }

  override_resource {
    target = aws_iam_role.demo_stop[0]
    values = { arn = "arn:aws:iam::123456789012:role/caife-demo-scheduler-stop" }
  }

  assert {
    condition = (
      aws_scheduler_schedule.demo_stop[0].schedule_expression == "at(2026-12-07T00:00:00)" &&
      aws_scheduler_schedule.demo_stop[0].schedule_expression_timezone == "Asia/Seoul" &&
      aws_scheduler_schedule.demo_stop[0].target[0].arn == "arn:aws:scheduler:::aws-sdk:ec2:stopInstances" &&
      jsondecode(aws_scheduler_schedule.demo_stop[0].target[0].input).InstanceIds[0] == aws_instance.demo.id &&
      jsondecode(aws_iam_role_policy.demo_stop[0].policy).Statement[0].Resource == aws_instance.demo.arn
    )
    error_message = "The one-time stop targets only the demo EC2 instance at the selected Seoul time."
  }
}
