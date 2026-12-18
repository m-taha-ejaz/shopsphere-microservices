// ============================================================================
//  ShopSphere CI/CD Pipeline
//  CSC418 DevOps for Cloud Computing - Lab Project
//  Muhammad Taha Ejaz (FA23-BCT-028)
//
//  Stages: 1 Code Fetch -> 2 Build -> 3 Unit Tests -> 4 Docker Images
//          -> 5 Functional Tests -> 6 Kubernetes Deploy -> 7 Monitoring
//          -> 8 Cleanup                    (stages are added checkpoint by checkpoint)
// ============================================================================
pipeline {
    agent any

    triggers {
        githubPush()            // run automatically on every push (GitHub webhook)
    }

    options {
        skipDefaultCheckout(true)   // checkout happens explicitly in stage 1
        timestamps()
        disableConcurrentBuilds()
        buildDiscarder(logRotator(numToKeepStr: '20'))
        timeout(time: 60, unit: 'MINUTES')
    }

    environment {
        SERVICES = 'user-service product-service order-service frontend'
    }

    stages {
        stage('1. Code Fetch') {
            steps {
                cleanWs()
                script {
                    def scmVars = checkout scm
                    env.GIT_COMMIT  = scmVars.GIT_COMMIT
                    env.GIT_BRANCH  = scmVars.GIT_BRANCH
                    env.GIT_URL     = scmVars.GIT_URL
                    env.SHORT_SHA   = sh(script: 'git rev-parse --short HEAD', returnStdout: true).trim()
                    currentBuild.description = "${env.GIT_BRANCH} @ ${env.SHORT_SHA}"
                }
                sh '''
                    echo "================ REPOSITORY INFORMATION ================"
                    echo "Repository URL : ${GIT_URL}"
                    echo "Branch         : ${GIT_BRANCH}"
                    echo "Commit (full)  : ${GIT_COMMIT}"
                    echo "Commit (short) : ${SHORT_SHA}"
                    git log -1 --date=format:'%Y-%m-%d %H:%M:%S' \
                        --pretty=format:'Author         : %an%nDate           : %ad%nMessage        : %s%n'
                    echo "--------------------- CHECKOUT STATUS -------------------"
                    git status
                    echo "Checkout status: SUCCESS"
                    echo "------------------- WORKSPACE CONTENTS ------------------"
                    ls -la
                    echo "========================================================="
                '''
            }
        }
    }

    post {
        success { echo "Pipeline SUCCEEDED for commit ${env.SHORT_SHA}" }
        failure { echo "Pipeline FAILED - later stages were skipped. Check the stage logs above." }
    }
}
