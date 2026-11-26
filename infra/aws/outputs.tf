output "instance_id" {
  description = "EC2 target for Systems Manager Session Manager."
  value       = aws_instance.demo.id
}

output "public_ipv4" {
  description = "Create a DNS A record for demo_domain pointing to this address."
  value       = aws_eip.web.public_ip
}

output "demo_url" {
  description = "Kiosk URL after the DNS record and app deployment are ready."
  value       = "https://${var.demo_domain}"
}

output "release_bucket" {
  description = "Private S3 bucket for the trusted Git release and menu data."
  value       = aws_s3_bucket.releases.id
}
