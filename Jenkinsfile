// =============================================================================
// ChainVault FinOps — Hardened Declarative Jenkins CI/CD Pipeline
// CSC418 Lab Final: Secret Hygiene -> Pytest -> Docker Build -> Push -> K8s Deploy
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
        timestamps()
        timeout(time: 15, unit: 'MINUTES')
        disableConcurrentBuilds()
        buildDiscarder(logRotator(numToKeepStr: '10'))
    }

    environment {
        K8S_NAMESPACE = 'chainvault'
    }

    triggers {
        // Poll SCM fallback when GitHub webhook cannot reach a local Jenkins instance
        pollSCM('H/5 * * * *')
    }

    stages {
        stage('1. Checkout & Metadata') {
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
                sh '''#!/usr/bin/env bash
                    set -euo pipefail
                    FORBIDDEN=$(git ls-files | grep -E '(^|/)\\.env$|(^|/)k8s/02-secret\\.yaml$|\\.pem$|\\.key$|\\.ppk$|id_rsa|kubeconfig' || true)
                    if [ -n "$FORBIDDEN" ]; then
                        echo "ERROR: Forbidden secret/key files tracked in Git:"
                        echo "$FORBIDDEN"
                        exit 1
                    fi
                    echo "Secret hygiene check passed."
                '''
            }
        }

        stage('3. Automated Tests (pytest)') {
            steps {
                sh '''#!/usr/bin/env bash
                    set -euo pipefail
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
                sh '''#!/usr/bin/env bash
                    set -euo pipefail
                    docker build -f Dockerfile -t "chainvault-web:${IMAGE_TAG}" -t "chainvault-web:latest" .
                    docker build -f Dockerfile.witness -t "chainvault-witness:${IMAGE_TAG}" -t "chainvault-witness:latest" .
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
                    sh '''#!/usr/bin/env bash
                        set -euo pipefail
                        printf '%s' "$DH_TOKEN" | docker login -u "$DH_USER" --password-stdin
                        docker tag "chainvault-web:${IMAGE_TAG}" "${DH_USER}/chainvault-web:${IMAGE_TAG}"
                        docker tag "chainvault-web:latest" "${DH_USER}/chainvault-web:latest"
                        docker tag "chainvault-witness:${IMAGE_TAG}" "${DH_USER}/chainvault-witness:${IMAGE_TAG}"
                        docker tag "chainvault-witness:latest" "${DH_USER}/chainvault-witness:latest"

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
                    sh '''#!/usr/bin/env bash
                        set -euo pipefail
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
            echo "Pipeline failed! Check the failing stage logs before merging or deploying."
        }
    }
}
