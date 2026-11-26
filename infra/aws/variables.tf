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
  description = "Public DNS hostname for HTTPS, without a scheme, port or path."
  type        = string

  validation {
    condition = (
      length(var.demo_domain) <= 253 &&
      can(regex("^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\\.)+[a-z]([a-z0-9-]{0,61}[a-z0-9])?$", var.demo_domain))
    )
    error_message = "Enter a lowercase public hostname such as demo.example.com."
  }
}

variable "instance_type" {
  description = "Single x86 EC2 instance for the demo. T3 uses standard CPU credits."
  type        = string
  default     = "t3.small"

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
