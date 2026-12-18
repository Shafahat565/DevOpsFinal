// =============================================================================
// ChainVault FinOps — Declarative Jenkins CI/CD Pipeline
// CSC418 Lab Final Requirement: Build, Test, Push, and Deploy stages.
//
// Required Jenkins Credentials (Manage Jenkins -> Credentials):
//   - dockerhub-creds : Username with password (Docker Hub username + Access Token)
//   - kubeconfig-file : Secret file (optional, for automated K8s deployment)
//
// Note: `branch 'main'` requires a Multibranch Pipeline job (or set a GitHub
//       webhook trigger in job settings alongside the Poll SCM fallback below).
// =============================================================================

pipeline {
    agent any

    options {
        disableConcurrentBuilds()
        timeout(time: 20, unit: 'MINUTES')
        buildDiscarder(logRotator(numToKeepStr: '10'))
    }

    environment {
        DOCKER_REPO_WEB     = "${env.DOCKER_USER ?: 'yourdockerhubuser'}/chainvault-web"
        DOCKER_REPO_WITNESS = "${env.DOCKER_USER ?: 'yourdockerhubuser'}/chainvault-witness"
        K8S_NAMESPACE       = 'chainvault'
    }

    triggers {
        // Poll SCM fallback when GitHub webhook cannot reach a local Jenkins instance
        pollSCM('H/5 * * * *')
    }

    stages {
        stage('1. Checkout') {
            steps {
                checkout scm
                script {
                    env.GIT_SHORT_SHA = sh(script: 'git rev-parse --short HEAD', returnStdout: true).trim()
                    env.IMAGE_TAG     = "${env.GIT_SHORT_SHA}-${env.BUILD_NUMBER}"
                }
                echo "Building ChainVault FinOps commit ${env.GIT_SHORT_SHA} (tag: ${env.IMAGE_TAG})"
            }
        }

        stage('2. Secret Hygiene Check') {
            steps {
                sh '''
                    if git ls-files | grep -Eq '(^|/)\\.env$|(^|/)k8s/02-secret\\.yaml$|\\.pem$|\\.key$|id_rsa'; then
                        echo "ERROR: Forbidden secret or private key file is tracked in Git!"
                        git ls-files | grep -E '(^|/)\\.env$|(^|/)k8s/02-secret\\.yaml$|\\.pem$|\\.key$|id_rsa'
                        exit 1
                    fi
                    echo "Secret hygiene check passed."
                '''
            }
        }

        stage('3. Automated Tests (pytest)') {
            steps {
                sh '''
                    python3 -m venv .venv-ci
                    . .venv-ci/bin/activate
                    python -m pip install --upgrade pip
                    pip install -r requirements-dev.txt
                    pytest -v --tb=short
                '''
            }
        }

        stage('4. Build Docker Images') {
            steps {
                sh '''
                    docker build -f Dockerfile -t "${DOCKER_REPO_WEB}:${IMAGE_TAG}" -t "${DOCKER_REPO_WEB}:latest" .
                    docker build -f Dockerfile.witness -t "${DOCKER_REPO_WITNESS}:${IMAGE_TAG}" -t "${DOCKER_REPO_WITNESS}:latest" .
                '''
            }
        }

        stage('5. Push Images to Docker Hub') {
            when {
                anyOf {
                    branch 'main'
                    branch 'master'
                }
            }
            steps {
                withCredentials([usernamePassword(
                    credentialsId: 'dockerhub-creds',
                    usernameVariable: 'DH_USER',
                    passwordVariable: 'DH_TOKEN'
                )]) {
                    sh '''
                        printf '%s' "$DH_TOKEN" | docker login -u "$DH_USER" --password-stdin
                        docker tag "${DOCKER_REPO_WEB}:${IMAGE_TAG}" "${DH_USER}/chainvault-web:${IMAGE_TAG}"
                        docker tag "${DOCKER_REPO_WEB}:latest" "${DH_USER}/chainvault-web:latest"
                        docker tag "${DOCKER_REPO_WITNESS}:${IMAGE_TAG}" "${DH_USER}/chainvault-witness:${IMAGE_TAG}"
                        docker tag "${DOCKER_REPO_WITNESS}:latest" "${DH_USER}/chainvault-witness:latest"

                        docker push "${DH_USER}/chainvault-web:${IMAGE_TAG}"
                        docker push "${DH_USER}/chainvault-web:latest"
                        docker push "${DH_USER}/chainvault-witness:${IMAGE_TAG}"
                        docker push "${DH_USER}/chainvault-witness:latest"
                    '''
                }
            }
        }

        stage('6. Deploy to Kubernetes (Rolling Update)') {
            when {
                anyOf {
                    branch 'main'
                    branch 'master'
                }
            }
            steps {
                withCredentials([
                    usernamePassword(credentialsId: 'dockerhub-creds', usernameVariable: 'DH_USER', passwordVariable: 'DH_TOKEN'),
                    file(credentialsId: 'kubeconfig-file', variable: 'KUBECONFIG')
                ]) {
                    sh '''
                        kubectl apply -f k8s/00-namespace.yaml
                        kubectl apply -f k8s/01-configmap.yaml
                        kubectl set image deployment/chainvault-web "web=${DH_USER}/chainvault-web:${IMAGE_TAG}" -n "${K8S_NAMESPACE}"
                        kubectl set image deployment/chainvault-witness "witness=${DH_USER}/chainvault-witness:${IMAGE_TAG}" -n "${K8S_NAMESPACE}"
                        kubectl rollout status deployment/chainvault-web -n "${K8S_NAMESPACE}" --timeout=180s
                        kubectl rollout status deployment/chainvault-witness -n "${K8S_NAMESPACE}" --timeout=120s
                    '''
                }
            }
        }
    }

    post {
        always {
            sh '''
                docker logout >/dev/null 2>&1 || true
                rm -rf .venv-ci || true
            '''
        }
        success {
            echo "Pipeline succeeded! ChainVault FinOps (${env.IMAGE_TAG}) passed all gates."
        }
        failure {
            echo "Pipeline failed! Fix the failing stage before merging or deploying."
        }
    }
}
