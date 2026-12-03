variable "aws_region" {
  description = "AWS region for the demo resources."
  type        = string
  default     = "ap-northeast-2"

  validation {
    condition     = can(regex("^[a-z]{2}(-[a-z]+)+-[0-9]+$", var.aws_region))
    error_message = "Set a valid AWS region name, for example ap-northeast-2."
  }
}

variable "demo_domain" {
  description = "Optional public DNS hostname. Leave empty to use the instance Elastic IP over HTTPS."
  type        = string
  default     = ""

  validation {
    condition = var.demo_domain == "" || (
      length(var.demo_domain) <= 253 &&
      can(regex("^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\\.)+[a-z]([a-z0-9-]{0,61}[a-z0-9])?$", var.demo_domain))
    )
    error_message = "Enter a lowercase public hostname such as demo.example.com."
  }
}

variable "instance_type" {
  description = "Single x86 EC2 instance for the demo. T3 uses standard CPU credits. t3.medium (4 GiB) fits PostgreSQL, Qdrant, embeddings and on-instance image builds."
  type        = string
  default     = "t3.medium"

  validation {
    condition     = contains(["t3.small", "t3.medium"], var.instance_type)
    error_message = "Use t3.small, or t3.medium for a demo with more memory."
  }
}

variable "data_volume_gib" {
  description = "Size of the separate encrypted volume for menu data, SQLite and certificates."
  type        = number
  default     = 12

  validation {
    condition     = var.data_volume_gib >= 8 && var.data_volume_gib <= 32 && floor(var.data_volume_gib) == var.data_volume_gib
    error_message = "Choose a whole number between 8 and 32 GiB."
  }
}

variable "budget_alert_email" {
  description = "Email for AWS Budgets cost alerts. Leave empty to skip creating the budget."
  type        = string
  default     = ""

  validation {
    condition     = var.budget_alert_email == "" || can(regex("^[^@[:space:]]+@[^@[:space:]]+\\.[^@[:space:]]+$", var.budget_alert_email))
    error_message = "Enter a valid email address, or leave it empty to skip the budget."
  }
}

variable "monthly_budget_usd" {
  description = "Monthly account cost limit in USD for the budget alert. 20 USD is about 30,000 KRW."
  type        = number
  default     = 20

  validation {
    condition     = var.monthly_budget_usd > 0
    error_message = "The budget must be greater than zero."
  }
}
