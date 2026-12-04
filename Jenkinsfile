
pipeline {
    agent any
    environment {
    AWS_REGION = 'us-east-1'
    AWS_ACCOUNT_ID = '404006608273'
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
            steps {
                checkout scm
                sh 'ls -ltr'
            }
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
                    python --version

                    python -m venv .venv
                    . .venv/bin/activate

                    pip install -r requirements-dev.txt

                    python -m pytest -v --cov=app --cov-report=term-missing --cov-report=xml --junitxml=test-results.xml
                '''
            }

            post {
                always {
                    junit 'test-results.xml'
                }
            }
        }

        stage('Archive Coverage Report') {
            steps {
                archiveArtifacts artifacts: 'coverage.xml'
            }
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
            waitForQualityGate abortPipeline: true
        }
    }
}
stage('Build Docker Image') {
    steps {
        sh 'docker build -t hello-world-app:${BUILD_NUMBER} .'
    }
}
stage('Trivy Image Scan') {
    steps {
        sh '''
            docker run --rm \
                -v /var/run/docker.sock:/var/run/docker.sock \
                -v trivy-cache:/root/.cache/trivy \
                aquasec/trivy:latest image \
                --scanners vuln \
                --severity HIGH,CRITICAL \
                --exit-code 0 \
                hello-world-app:${BUILD_NUMBER}
        '''
    }
}
stage('Push Image to ECR') {
    steps {
        sh '''
            aws ecr get-login-password --region ${AWS_REGION} |
            docker login --username AWS --password-stdin ${ECR_REGISTRY}

            docker tag hello-world-app:${BUILD_NUMBER} \
            ${ECR_REGISTRY}/${ECR_REPOSITORY}:${BUILD_NUMBER}

            docker push ${ECR_REGISTRY}/${ECR_REPOSITORY}:${BUILD_NUMBER}
        '''
    }
}
stage('Deploy to EC2') {
    steps {
        sh '''
            docker pull ${ECR_REGISTRY}/${ECR_REPOSITORY}:${BUILD_NUMBER}

            if docker container inspect hello-world-container >/dev/null 2>&1; then
                docker rm -f hello-world-container
            fi

            docker run -d \
                --name hello-world-container \
                --restart unless-stopped \
                -p 127.0.0.1:8081:8080 \
                ${ECR_REGISTRY}/${ECR_REPOSITORY}:${BUILD_NUMBER}
        '''
    }
    post {
        always {
            sh 'docker logout ${ECR_REGISTRY}'
        }
    }
}
stage('Smoke Test') {
    steps {
        sh '''
            curl --fail --retry 10 \
                --retry-connrefused \
                --retry-delay 2 \
                --max-time 5 \
                http://localhost:8081/ \
                -o smoke-response.html

            grep -q "Hello World" smoke-response.html

            echo "Smoke test passed!"
        '''
    }
}
}

    post {
        success {
            echo 'CI Pipeline Successful!'
        }

        failure {
            echo 'CI Pipeline Failed!'
        }
    }
}

