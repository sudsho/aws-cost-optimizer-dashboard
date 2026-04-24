terraform {
  required_version = ">= 1.6"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.40"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.4"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }

  # Uncomment to use a remote backend
  # backend "s3" {
  #   bucket = "your-tf-state-bucket"
  #   key    = "aws-cost-optimizer/terraform.tfstate"
  #   region = "us-east-1"
  # }
}

provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project     = "aws-cost-optimizer-dashboard"
      ManagedBy   = "terraform"
      Environment = var.environment
    }
  }
}

# CloudFront requires us-east-1 for ACM certs (when custom domain is used)
provider "aws" {
  alias  = "us_east_1"
  region = "us-east-1"

  default_tags {
    tags = {
      Project     = "aws-cost-optimizer-dashboard"
      ManagedBy   = "terraform"
      Environment = var.environment
    }
  }
}

# Random suffix to keep S3 bucket names globally unique
resource "random_id" "suffix" {
  byte_length = 4
}

locals {
  name_prefix = "${var.project_name}-${var.environment}"
  suffix      = random_id.suffix.hex

  common_tags = {
    Project     = var.project_name
    Environment = var.environment
    Owner       = var.owner
  }
}

data "aws_caller_identity" "current" {}
data "aws_region" "current" {}
