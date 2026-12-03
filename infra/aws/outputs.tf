output "instance_id" {
  description = "EC2 target for Systems Manager Session Manager."
  value       = aws_instance.demo.id
}

output "public_ipv4" {
  description = "Public IPv4 used directly or as the target of the optional DNS A record."
  value       = aws_eip.web.public_ip
}

output "demo_url" {
  description = "Kiosk URL after app deployment and TLS issuance."
  value       = "https://${local.demo_host}"
}

output "release_bucket" {
  description = "Private S3 bucket for the trusted Git release and menu data."
  value       = aws_s3_bucket.releases.id
}
