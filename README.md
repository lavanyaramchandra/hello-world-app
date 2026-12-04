# Hello World — End-to-End CI/CD on AWS

A hands-on Python Flask DevSecOps project using GitHub, Jenkins, Docker, Pytest, SonarQube, Trivy, AWS IAM, ECR and EC2. Initially implemented and tested in a temporary Pluralsight AWS sandbox.

## 1. Architecture

```mermaid
flowchart TD
 A[Local development] -->|git push| B[GitHub]
 B -->|GitHub webhook| C[Jenkins on EC2]
 C --> D[Checkout]
 D --> E[Python Docker agent: Pytest]
 E --> F[Archive coverage]
 F --> G[SonarScanner on host]
 G --> H[SonarQube]
 H --> P[(PostgreSQL)]
 H -->|SonarQube webhook| I[Quality Gate]
 I -->|Pass| J[Docker build]
 I -->|Fail| X[Stop pipeline]
 J --> K[Trivy scan: report-only]
 K --> L[Private AWS ECR]
 L -->|Pull versioned image| M[EC2 application container]
 M --> N[Smoke test]
```

The sandbox uses one EC2 instance for Jenkins, SonarQube, PostgreSQL and the deployed application. A temporary Python container runs tests; a temporary Trivy container scans the final image. Jenkins and Docker Engine run on the host. No Kubernetes or Argo CD is required.

| Service | Port | Access |
|---|---:|---|
| SSH | 22 | Trusted administrator IP |
| Jenkins | 8080 | Administrator and GitHub webhook access; prefer HTTPS |
| SonarQube | 9000 | Prefer SSH tunnel |
| Application | 8081 | Host loopback by default; container listens on 8080 |
| PostgreSQL | 5432 | Internal Docker network only |

## 2. Repository structure

```text
hello-world-app/
├── app.py
├── test_app.py
├── requirements.txt
├── requirements-dev.txt
├── Dockerfile
├── Jenkinsfile
├── sonar-project.properties
├── .gitignore
├── .dockerignore
└── README.md
```

The actual repository was not fetched for this document. The examples below reconstruct the configuration discussed during the lab; compare them with the committed files before replacing anything.

## 3. Local development and testing

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest -v --cov=app --cov-report=term-missing --cov-report=xml --junitxml=test-results.xml
```

Ensure `requirements-dev.txt` installs the application requirements, pytest and pytest-cov. The original three tests passed, with six of seven statements covered (85.7%, rounded to 86% by Pytest).

Add these entries to both ignore files:

```gitignore
.venv/
__pycache__/
*.pyc
.DS_Store
.pytest_cache/
.coverage
coverage.xml
test-results.xml
```

Also exclude `.git/` and `.gitignore` in `.dockerignore`. Keep credentials and local environment files out of Git and the Docker build context.

```bash
git check-ignore -v .pytest_cache/ .coverage coverage.xml test-results.xml
```

## 4. Provision EC2

The validated lab used Ubuntu on an m5.large (8 GiB RAM nominal) with a 30 GiB EBS root disk. This instance type is not assumed to be free-tier eligible. For a personal account, check current regional pricing, account credits and eligibility before provisioning. Jenkins plus SonarQube and PostgreSQL may exceed the resources of a small free-tier instance.

Connect using the actual key and IP:

```bash
ssh -i /path/to/key.pem ubuntu@EC2_PUBLIC_IP
free -h
lsblk
df -Th /
hostname -I
```

If EBS has already been expanded but the root partition has not, the lab used the following commands for its NVMe ext4 root device. Verify your own device and filesystem first; take a snapshot before resizing.

```bash
sudo growpart -N /dev/nvme0n1 1
sudo growpart /dev/nvme0n1 1
sudo resize2fs /dev/nvme0n1p1
df -Th /
```

The lab root filesystem increased from 6.7 GiB to 28 GiB. Do not run these commands blindly on another disk layout.

## 5. Install Jenkins and Docker

Install a Java version supported by your chosen Jenkins LTS release (Java 21 is an example; verify compatibility), Git, curl and Docker. For Ubuntu distributions providing these packages:

```bash
sudo apt update
sudo apt install -y fontconfig openjdk-21-jre git curl docker.io
sudo systemctl enable --now docker
```

Follow the current official Jenkins Debian/Ubuntu installation instructions to add the signed LTS repository and its current signing key: https://www.jenkins.io/doc/book/installing/linux/#debianubuntu

```bash
sudo apt update
apt-cache policy jenkins
sudo apt install -y jenkins
sudo systemctl enable --now jenkins
sudo usermod -aG docker jenkins
sudo systemctl restart jenkins
sudo -u jenkins docker version
sudo cat /var/lib/jenkins/secrets/initialAdminPassword
```

Docker group membership grants root-equivalent host access. Restrict Jenkins administration and builds to trusted code. Prefer isolated build agents for production.

Complete the Jenkins setup wizard and install/verify these plugins: Pipeline, Git, GitHub, Docker Pipeline, JUnit, Credentials Binding and SonarQube Scanner for Jenkins. Verify timestamps support as well.

Create a Pipeline job named `hello-world-cicd`, select Pipeline script from SCM, Git, your repository URL, branch `*/main`, and script path `Jenkinsfile`. Configure **GitHub hook trigger for GITScm polling**. Use Jenkins credentials for private Git repositories if needed.

### GitHub webhook

In GitHub repository Settings > Webhooks > Add webhook:

- Payload URL: `https://JENKINS_HOST/github-webhook/` (lab used HTTP on EC2 port 8080).
- Content type: `application/json`.
- Event: push; Active enabled.
- Configure a shared secret where supported and validate delivery.

GitHub must be able to reach this endpoint. Do not expose the entire Jenkins administration UI unnecessarily. A reverse proxy with HTTPS and restricted administrative access is preferred. Verify HTTP 200 delivery and an automatic build after a push to main.

## 6. SonarQube and PostgreSQL

Check host limits:

```bash
sysctl vm.max_map_count
sysctl fs.file-max
```

The lab reported `vm.max_map_count=1048576` and `fs.file-max=9223372036854775807`. Compare your host limits against the requirements of the selected SonarQube version before changing them.

Create the network and protected configuration files:

```bash
mkdir -p ~/sonar-setup
cd ~/sonar-setup
umask 077
sudo docker network create sonar-network
read -rsp 'Database password: ' DB_PASSWORD; echo
printf 'POSTGRES_USER=sonar\nPOSTGRES_DB=sonarqube\nPOSTGRES_PASSWORD=%s\n' "$DB_PASSWORD" > db.env
printf 'SONAR_JDBC_URL=jdbc:postgresql://sonar-db:5432/sonarqube\nSONAR_JDBC_USERNAME=sonar\nSONAR_JDBC_PASSWORD=%s\n' "$DB_PASSWORD" > sonar.env
unset DB_PASSWORD
```

Use a strong single-line password. Keep these files outside the repository. Docker administrators can inspect container environment variables.

```bash
sudo docker run -d --name sonar-db \
  --network sonar-network --restart unless-stopped \
  --env-file db.env \
  -v sonar-db-data:/var/lib/postgresql/data postgres:16
sudo docker exec sonar-db pg_isready -U sonar -d sonarqube

sudo docker run -d --name sonarqube \
  --network sonar-network --restart unless-stopped \
  -p 127.0.0.1:9000:9000 --env-file sonar.env \
  --ulimit nofile=131072:131072 --ulimit nproc=8192:8192 \
  -v sonarqube-data:/opt/sonarqube/data \
  -v sonarqube-extensions:/opt/sonarqube/extensions \
  -v sonarqube-logs:/opt/sonarqube/logs sonarqube:community
sudo docker logs -f sonarqube
# Ctrl+C exits log monitoring, not the container.
curl http://localhost:9000/api/system/status
```

The database volume name above is a suggested name for a fresh installation, not a verified historical volume name. The lab used Community Build 26.12.0.136340 and PostgreSQL 16. Pin compatible image versions/digests for repeatable installations.

From your Mac, use an SSH tunnel:

```bash
ssh -i /path/to/key.pem -N -L 9000:localhost:9000 -L 8080:localhost:8080 ubuntu@EC2_PUBLIC_IP
```

Open http://localhost:9000. On a fresh installation, change the default admin password immediately.

Create a local project named `Hello World Application` with exact project key `Hello-World-Application` and main branch `main`. Use the instance default new-code definition (Previous version). Generate a Project Analysis Token for this project.

In Jenkins:

| Location | Configuration |
|---|---|
| Manage Jenkins > Credentials | Secret text, ID `sonarqube-token` |
| Manage Jenkins > System > SonarQube servers | Name `SonarQube`, URL `http://localhost:9000`, select token |
| Manage Jenkins > Tools | SonarQube Scanner named `SonarScanner`, automatic installation |

The lab scanner version was 8.5.0.16571. The scanner executes on the host, not in the Python container, so localhost is correct.

### sonar-project.properties

```properties
sonar.projectKey=Hello-World-Application
sonar.projectName=Hello World Application
sonar.projectVersion=1.0
sonar.sources=.
sonar.inclusions=app.py,Dockerfile
sonar.tests=.
sonar.test.inclusions=test_app.py
sonar.exclusions=.venv/**,**/__pycache__/**,.pytest_cache/**
sonar.python.coverage.reportPaths=coverage.xml
sonar.sourceEncoding=UTF-8
```

### SonarQube webhook

In Administration > Configuration > Webhooks, create `jenkins-quality-gate` with URL `http://EC2_PRIVATE_IP:8080/sonarqube-webhook/` (retain trailing slash). From inside the SonarQube container, localhost would refer to that container, not Jenkins.

If private destinations are blocked, add only the Jenkins private IP to `sonar.validateWebhooks.allowedAddresses` (Allowed addresses). Do not disable validation globally. Verify container-to-host connectivity, for example:

```bash
sudo docker exec sonarqube curl -I --connect-timeout 5 http://EC2_PRIVATE_IP:8080/login
```

If curl is unavailable, use an equivalent trusted diagnostic container on the same network. Configure a shared webhook secret in SonarQube and Jenkins Secret text credential `sonar-webhook-secret`; the reference pipeline below assumes this is configured. Secret validation was not confirmed in the lab.

GitHub webhook starts the pipeline; SonarQube webhook delivers the completed quality result. Jenkins waits at most five minutes and stops if the gate fails. The successful lab gate returned OK after three seconds.

## 7. Application image and Trivy

Original Dockerfile (lab, not hardened):

```dockerfile
FROM python:3.14-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
EXPOSE 8080
CMD ["python", "app.py"]
```

The same Python base image is used for the temporary test agent. The application image is a separate artifact containing the runtime and app.

```bash
sudo docker images
sudo docker pull aquasec/trivy:latest
sudo docker run --rm aquasec/trivy:latest --version
sudo docker run --rm \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v trivy-cache:/root/.cache/trivy \
  aquasec/trivy:latest image --scanners vuln hello-world-app:11
```

Replace 11 with an existing build tag. The lab used Trivy 0.77.0. The first scan downloads its vulnerability database; the named volume preserves it. The scanner does not start the application. Socket access is root-equivalent; prefer a pinned trusted scanner and isolated scanning or image archive input in production.

The lab used `--severity HIGH,CRITICAL --exit-code 0` to report vulnerabilities without blocking deployment. This is not a security approval. Use `--exit-code 1` after defining and meeting an appropriate security policy.

## 8. AWS IAM and ECR

Create a **private** ECR repository `hello-world-app` in the deployment region. Choose immutable tags and AES-256 encryption. Configure registry scanning as appropriate; check charges. Do not confuse ECR Public's free pull pricing with AWS Free Tier.

Create an EC2-trusted IAM role and attach it via EC2 > Actions > Security > Modify IAM role. The lab used `AmazonEC2ContainerRegistryPowerUser`; prefer the following least-privilege policy for a personal account, replacing placeholders. The role trust policy must permit `ec2.amazonaws.com` to assume the role.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {"Effect":"Allow","Action":"ecr:GetAuthorizationToken","Resource":"*"},
    {"Effect":"Allow","Action":["ecr:BatchCheckLayerAvailability","ecr:InitiateLayerUpload","ecr:UploadLayerPart","ecr:CompleteLayerUpload","ecr:PutImage","ecr:BatchGetImage","ecr:GetDownloadUrlForLayer","ecr:ListImages"],"Resource":"arn:aws:ecr:REGION:ACCOUNT_ID:repository/hello-world-app"}
  ]
}
```

Install AWS CLI v2 using the official instructions if missing: https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html

```bash
aws --version
aws sts get-caller-identity
sudo -u jenkins aws sts get-caller-identity
```

Use the instance role rather than storing AWS access keys. Restrict access to instance metadata and use IMDSv2; co-located workloads are a reason to separate production build and deployment hosts.

Manual publishing example (replace placeholders and use an existing tag):

```bash
AWS_REGION=us-east-1
ECR_REGISTRY=ACCOUNT_ID.dkr.ecr.us-east-1.amazonaws.com
aws ecr get-login-password --region "$AWS_REGION" | sudo docker login --username AWS --password-stdin "$ECR_REGISTRY"
sudo docker tag hello-world-app:12 "$ECR_REGISTRY/hello-world-app:12"
sudo docker push "$ECR_REGISTRY/hello-world-app:12"
sudo docker logout "$ECR_REGISTRY"
```

Tagging adds a reference to the same local image; pushing uploads it. Pulling retrieves the image; running creates a container. ECR is central versioned storage, not a running application server.

## 9. Reference Jenkinsfile

This consolidated example is reconstructed from the conversation, with explicit webhook secret validation, a Bash pipefail check for AWS login, and loopback-only deployment. It has not been executed as a whole. Compare with the working GitHub Jenkinsfile. Replace ACCOUNT_ID and verify tool names, credentials and region before use. Do not add a duplicate ECR stage.

```groovy
pipeline {
    agent any
    environment {
        AWS_REGION = 'us-east-1'
        AWS_ACCOUNT_ID = 'ACCOUNT_ID'
        ECR_REGISTRY = "${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com"
        ECR_REPOSITORY = 'hello-world-app'
    }
    options {
        skipDefaultCheckout(true)
        disableConcurrentBuilds()
        timestamps()
    }
    stages {
        stage('Checkout') {
            steps { checkout scm; sh 'ls -ltr' }
        }
        stage('Build and Test') {
            agent {
                docker {
                    image 'python:3.14-slim'
                    reuseNode true
                }
            }
            steps {
                sh '''
                    python -m venv .venv
                    . .venv/bin/activate
                    pip install -r requirements-dev.txt
                    python -m pytest -v --cov=app --cov-report=term-missing --cov-report=xml --junitxml=test-results.xml
                '''
            }
            post { always { junit 'test-results.xml' } }
        }
        stage('Archive Coverage Report') {
            steps { archiveArtifacts artifacts: 'coverage.xml' }
        }
        stage('Static Code Analysis') {
            steps {
                script {
                    def scannerHome = tool 'SonarScanner'
                    withSonarQubeEnv('SonarQube') {
                        sh "${scannerHome}/bin/sonar-scanner"
                    }
                }
            }
        }
        stage('Quality Gate') {
            steps {
                timeout(time: 5, unit: 'MINUTES') {
                    waitForQualityGate abortPipeline: true, webhookSecretId: 'sonar-webhook-secret'
                }
            }
        }
        stage('Build Docker Image') {
            steps { sh 'docker build -t hello-world-app:${BUILD_NUMBER} .' }
        }
        stage('Trivy Image Scan') {
            steps {
                sh '''
                    docker run --rm \
                      -v /var/run/docker.sock:/var/run/docker.sock \
                      -v trivy-cache:/root/.cache/trivy \
                      aquasec/trivy:latest image --scanners vuln \
                      --severity HIGH,CRITICAL --exit-code 0 hello-world-app:${BUILD_NUMBER}
                '''
            }
        }
        stage('Push Image to ECR') {
            steps {
                sh '''#!/bin/bash
                    set -euo pipefail
                    aws ecr get-login-password --region "$AWS_REGION" | docker login --username AWS --password-stdin "$ECR_REGISTRY"
                    docker tag "hello-world-app:$BUILD_NUMBER" "$ECR_REGISTRY/$ECR_REPOSITORY:$BUILD_NUMBER"
                    docker push "$ECR_REGISTRY/$ECR_REPOSITORY:$BUILD_NUMBER"
                '''
            }
        }
        stage('Deploy to EC2') {
            steps {
                sh '''
                    docker pull "$ECR_REGISTRY/$ECR_REPOSITORY:$BUILD_NUMBER"
                    if docker container inspect hello-world-container >/dev/null 2>&1; then
                        docker rm -f hello-world-container
                    fi
                    docker run -d --name hello-world-container \
                      --restart unless-stopped -p 127.0.0.1:8081:8080 \
                      "$ECR_REGISTRY/$ECR_REPOSITORY:$BUILD_NUMBER"
                '''
            }
        }
        stage('Smoke Test') {
            steps {
                sh '''
                    curl --fail --retry 10 --retry-connrefused --retry-delay 2 --max-time 5 http://localhost:8081/ -o smoke-response.html
                    grep -q 'Hello World' smoke-response.html
                    echo 'Smoke test passed!'
                '''
            }
        }
    }
    post {
        always { sh 'docker logout "$ECR_REGISTRY" || true' }
        success { echo 'CI Pipeline Successful!' }
        failure { echo 'CI Pipeline Failed!' }
    }
}
```

All stages belong inside `stages`. `reuseNode true` shares the host workspace with the Python testing container so coverage remains available for SonarScanner. With immutable ECR tags, a repeated push of an existing tag can fail; preserve unique build identifiers across Jenkins reinstalls.

## 10. Validate end-to-end deployment

```bash
sudo docker ps
curl -f http://localhost:8081/
sudo docker inspect hello-world-container --format '{{.Config.Image}}'
```

From the Mac:

```bash
ssh -i /path/to/key.pem -N -L 8081:localhost:8081 ubuntu@EC2_PUBLIC_IP
```

Open http://localhost:8081. For direct EC2 public IP access, the lab discussed `-p 8081:8080` plus a security group rule restricted to My IP. Keep loopback and SSH tunneling for the vulnerable learning image.

Change the paragraph in app.py, retain the Hello World heading, run Pytest locally, commit and push to main (or merge a feature PR). Do not manually trigger Jenkins. Verify all stages, the new ECR tag, the deployed image reference and updated browser content. This end-to-end demonstration was completed in the lab.

## 11. Troubleshooting lessons

| Symptom | Resolution |
|---|---|
| Jenkins apt package has no installation candidate | Configure the signed Jenkins repository and run apt update; use plain URLs, not Markdown links, in shell commands. |
| GitHub password authentication rejected / 403 | Use a PAT with repository Contents read/write access or SSH; verify account and repository spelling. Never commit the token. |
| git push origin main rejected | Fetch remote changes; check current branch; push feature branch and merge PR or cherry-pick the intended fix into synchronized main. Never force-push as a shortcut. |
| Undefined section stage | Move the new stage inside the stages block, before its closing brace. |
| No tool named SonarScanner | Configure the exact tool name under Manage Jenkins > Tools. |
| SonarQube NOT_FOUND / unauthorized | Match the exact case-sensitive project key `Hello-World-Application`; verify project token and Execute Analysis permission. |
| Scanner dashboard localhost link fails on Mac | Use an SSH tunnel or the actual EC2 address if appropriately secured. |
| Webhook rejects private IP | Allow only the trusted Jenkins IP in SonarQube Allowed addresses; retain validation. |
| AWS CLI unable to locate credentials | Attach a suitable EC2 IAM role and verify the Jenkins user's STS identity. |
| Two image tags have the same image ID | Identical image content/build cache; tags are references, not separate copies. |
| Application unreachable | Check docker ps, local curl, port mapping and security group; Jenkins uses 8080, app uses host 8081. |

## 12. Results and remaining work

Validated in the lab: three Pytest tests passed; SonarQube displayed 85.7% coverage, 0% duplication and a passed Quality Gate. Automated gate returned OK in three seconds. Docker build, Trivy scan, IAM authentication, private ECR publishing and automated deployment were completed; updated application content was visible in the browser.

SonarQube reported three security issues: binding to all interfaces, CSRF protection and default root user. Trivy reported eight Python package vulnerabilities (five high, two medium, one low) plus OS findings; the pasted OS report was incomplete. These are historical scan results, not a current security assessment.

- [x] End-to-end CI/CD demonstration
- [ ] Review and remediate security findings; use a production WSGI server and non-root runtime user
- [ ] Review CSRF applicability as endpoints/authentication evolve
- [ ] Refresh base images and dependencies; pin verified versions and rescan
- [ ] Enforce Trivy failure policy and test failed Quality Gate behavior
- [ ] Confirm signed webhook delivery and harden Jenkins access with HTTPS
- [ ] Manual and automated rollback; retain previous known-good ECR images
- [ ] Separate build and runtime hosts/roles; avoid root-equivalent shared Docker access
- [ ] Infrastructure as code (Terraform), backups, monitoring and deployment without downtime

Rollback is not implemented in the reference pipeline. It removes the previous container before starting the new one, so a failed startup can cause downtime. A future rollback should capture the previous known-good image reference, redeploy it on failure and verify health.

## 13. Personal AWS account and cost control

GitHub preserves source and pipeline definitions, not Jenkins settings, SonarQube database, tokens, IAM roles or ECR images. Recreate those resources and update both webhooks, the project token, region/account settings and EC2 addresses. Never reuse sandbox credentials.

Check EC2, EBS, public IPv4, ECR storage/scanning and data transfer pricing before starting. Free-tier eligibility depends on account and current offers. Set a budget alert (not a hard spending cap), use a small supported instance only if resource requirements fit, and configure ECR lifecycle retention while preserving rollback versions. Stop or terminate unused instances as appropriate; stopped instances can still incur storage charges. Delete unneeded volumes, snapshots, images and public IP allocations when finished. Back up anything required before deleting resources.

## References

- Jenkins installation: https://www.jenkins.io/doc/book/installing/linux/
- Jenkins Pipeline syntax: https://www.jenkins.io/doc/book/pipeline/syntax/
- SonarQube Community Build: https://docs.sonarsource.com/sonarqube-community-build/
- Docker documentation: https://docs.docker.com/
- Trivy documentation: https://trivy.dev/latest/docs/
- AWS ECR: https://docs.aws.amazon.com/AmazonECR/latest/userguide/what-is-ecr.html
- AWS pricing: https://aws.amazon.com/pricing/

Documentation links are provided for future verification; current versions and pricing were not independently checked while preparing this README.
