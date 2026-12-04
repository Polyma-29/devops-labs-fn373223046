# Cloud and IaC (Lab 9) / Облак и IaC (Упражнение 9)

AWS services (S3, SQS, DynamoDB, Lambda) run on our machine with the **Floci** emulator, with no AWS account and no cost.
The same infrastructure is then described as code with **Terraform**.

| Folder | What is inside |
|---|---|
| `cloud/` | `compose.yaml` (Floci on port 4566), `lambda/handler.py` (the `hello` function) |
| `terraform/` | `main.tf` (S3 bucket, SQS queue, DynamoDB table), `.terraform.lock.hcl` (provider version, committed) |

`.terraform/` and `*.tfstate*` are in `.gitignore`: the state can contain secrets.

## Run it / Стартиране

In a Codespace of this repository:

```bash
# once: AWS CLI v2 and Terraform
curl -sLo /tmp/awscliv2.zip https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip
unzip -oq /tmp/awscliv2.zip -d /tmp && sudo /tmp/aws/install
TFV=1.17.3
curl -sLo /tmp/tf.zip https://releases.hashicorp.com/terraform/${TFV}/terraform_${TFV}_linux_amd64.zip
sudo unzip -oq /tmp/tf.zip -d /usr/local/bin
aws --version && terraform version

# the emulator
docker compose -f cloud/compose.yaml up -d
export AWS_ACCESS_KEY_ID=test AWS_SECRET_ACCESS_KEY=test AWS_DEFAULT_REGION=eu-central-1
export AWS_ENDPOINT_URL=http://localhost:4566

# the infrastructure as code
cd terraform
terraform init
terraform plan -var team=alpha
terraform apply -var team=alpha
terraform destroy -var team=alpha
```

Every new terminal needs the two `export` lines again. After class: `docker compose -f cloud/compose.yaml down`, and stop the Codespace.

## What we did and saw / Какво направихме

The output below is from a real run on 04.12.2026: Floci 2.6.0, AWS CLI 2.43.2, Terraform 1.17.3, provider `hashicorp/aws` 6.75.0. Long output is shortened.

### A. What the cloud and IaC are

The cloud gives ready-made services through an API: files (S3), queues (SQS), databases (DynamoDB), functions (Lambda), instead of servers we maintain ourselves.
Floci answers like AWS, with the same commands, but on `http://localhost:4566`.
Infrastructure as Code means the infrastructure is described in files in Git and created from them, not by clicking.

### B. Cloud services with the AWS CLI

```text
$ aws s3 mb s3://demo-bucket
make_bucket: demo-bucket
$ echo "hello" > hi.txt && aws s3 cp hi.txt s3://demo-bucket/
upload: ./hi.txt to s3://demo-bucket/hi.txt
$ aws s3 ls s3://demo-bucket/
2026-12-04 17:47:11          6 hi.txt

$ Q=$(aws sqs create-queue --queue-name demo-queue --query QueueUrl --output text)
$ echo $Q
http://localhost:4566/000000000000/demo-queue
$ aws sqs send-message --queue-url $Q --message-body "hello from the CLI"
$ aws sqs receive-message --queue-url $Q
            "Body": "hello from the CLI"

$ aws dynamodb create-table --table-name demo-table \
    --attribute-definitions AttributeName=id,AttributeType=S \
    --key-schema AttributeName=id,KeyType=HASH --billing-mode PAY_PER_REQUEST
        "TableStatus": "ACTIVE",
$ aws dynamodb put-item --table-name demo-table --item '{"id": {"S": "1"}, "text": {"S": "first note"}}'
$ aws dynamodb scan --table-name demo-table
    "Count": 1,
```

Lambda: Floci runs the function in a real Docker container (`public.ecr.aws/lambda/python:3.12`), which is why `compose.yaml` mounts the Docker socket. The first call took about 11 s because the runtime image was pulled.

```text
$ cd cloud/lambda && zip fn.zip handler.py
$ aws lambda create-function --function-name hello --runtime python3.12 \
    --handler handler.handler --zip-file fileb://fn.zip \
    --role arn:aws:iam::000000000000:role/lambda-role
    "State": "Active",
$ aws lambda invoke --function-name hello --payload '{"name": "Mohamed"}' out.json \
    --cli-binary-format raw-in-base64-out
{
    "StatusCode": 200,
    "ExecutedVersion": "$LATEST"
}
$ cat out.json
{"statusCode": 200, "body": "{\"message\": \"Hello, Mohamed!\"}"}
```

Without `AWS_ENDPOINT_URL` the same command goes to the real AWS (`https://lambda.eu-central-1.amazonaws.com`), which does not know the key `test`:

```text
aws: [ERROR]: An error occurred (UnrecognizedClientException) when calling the Invoke operation: The security token included in the request is invalid.
```

**What would we use each service for in the notes app?**

- **S3**: files that belong to notes (attachments, images) and the daily backups of the database.
- **SQS**: a queue of background jobs (for example "send an e-mail about this note"), so the API answers at once and a worker does the slow part later.
- **DynamoDB**: the notes themselves, in a table with the key `id`, with no database server to run or update.
- **Lambda**: small functions that run on an event, for example when a message arrives in the queue or a file lands in S3; we pay only while they run.

### C. The same infrastructure with Terraform

The first plan creates all three resources:

```text
$ terraform plan -var team=alpha
  # aws_dynamodb_table.notes will be created
  # aws_s3_bucket.backups will be created
  # aws_sqs_queue.jobs will be created
Plan: 3 to add, 0 to change, 0 to destroy.

$ terraform apply -var team=alpha
Apply complete! Resources: 3 added, 0 changed, 0 destroyed.
bucket = "alpha-backups"
queue_url = "http://localhost:4566/000000000000/alpha-jobs"

$ terraform state list
aws_dynamodb_table.notes
aws_s3_bucket.backups
aws_sqs_queue.jobs

$ terraform plan -var team=alpha
No changes. Your infrastructure matches the configuration.
```

**1. `visibility_timeout_seconds = 60` on the queue: create, or change in place?**
Change in place. The visibility timeout is a setting of the existing queue, and AWS can change it without making a new queue (`SetQueueAttributes`). A change of the queue `name` would instead replace the queue.

```text
  ~ update in-place
  # aws_sqs_queue.jobs will be updated in-place
      ~ visibility_timeout_seconds        = 30 -> 60
Plan: 0 to add, 1 to change, 0 to destroy.
```

**2. Drift: the queue deleted by hand.** `terraform plan` first reports the change made outside Terraform, then proposes to create the queue again:

```text
$ aws sqs delete-queue --queue-url http://localhost:4566/000000000000/alpha-jobs
$ terraform plan -var team=alpha
Note: Objects have changed outside of Terraform
  # aws_sqs_queue.jobs has been deleted
  # aws_sqs_queue.jobs will be created
      + visibility_timeout_seconds        = 60
Plan: 1 to add, 0 to change, 0 to destroy.
```

**3. Restore and destroy.** `terraform apply` made the queue again, with `VisibilityTimeout` 60, and the next plan showed no changes. `terraform destroy -var team=alpha` ended with `Destroy complete! Resources: 3 destroyed.`

### D. Fix the broken ones

| # | The break | What we saw | Why | Fix |
|---|---|---|---|---|
| 1 | A new terminal without `export AWS_ENDPOINT_URL`, then `aws s3 ls` | `An error occurred (InvalidAccessKeyId) when calling the ListBuckets operation: The AWS Access Key Id you provided does not exist in our records.` | The CLI went to the real AWS (`https://s3.eu-central-1.amazonaws.com`), which does not know the key `test` | `export AWS_ENDPOINT_URL=http://localhost:4566` in every terminal |
| 2 | `terraform plan -input=false` without `-var team=...` | `Error: No value for required variable` ... `The root module input variable "team" is not set, and has no default value.` | `team` has no default, and `-input=false` forbids asking for it | `-var team=alpha` (or a `terraform.tfvars` file) |
| 3 | A Lambda with `--handler handler.main` | `invoke` returns `"FunctionError": "Unhandled"`; `out.json`: `{"errorMessage": "Handler 'main' missing on module 'handler'", "errorType": "Runtime.HandlerNotFound"}` | The handler is `file.function`, and `handler.py` has no function `main` | `aws lambda update-function-configuration --function-name ... --handler handler.handler` |
| 4 | After `apply`, delete `terraform.tfstate` and `apply` again | The queue: `Creation complete`. The bucket: `BucketAlreadyOwnedByYou` (409). The table: `ResourceInUseException: Table already exists: alpha-notes`. After it, `terraform state list` shows only the queue | Without the state Terraform "forgot" what it made and tried to create everything again. SQS `CreateQueue` returns the existing queue when the name and settings are the same; S3 and DynamoDB refuse | `terraform import -var team=alpha aws_s3_bucket.backups alpha-backups` and `terraform import -var team=alpha aws_dynamodb_table.notes alpha-notes`; then `plan` shows no changes |

**Why do teams keep the state remotely?**
The state is the only record of what Terraform made, and break 4 shows what happens without it. Kept on one laptop, it can be lost, and colleagues or CI work with an old copy or none. A remote backend (for example an S3 bucket with locking, or HCP Terraform) gives one shared copy with versions and a lock, so two people cannot `apply` at the same time, and the secrets in the state stay off laptops and out of Git.
