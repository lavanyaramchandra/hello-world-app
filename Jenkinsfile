
pipeline {
    agent any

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

