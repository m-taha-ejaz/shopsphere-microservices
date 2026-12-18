// ============================================================================
//  ShopSphere CI/CD Pipeline
//  CSC418 DevOps for Cloud Computing - Lab Project
//  Muhammad Taha Ejaz (FA23-BCT-028)
//
//  Stages: 1 Code Fetch -> 2 Build -> 3 Unit Tests -> 4 Docker Images
//          -> 5 Functional Tests -> 6 Kubernetes Deploy -> 7 Monitoring
//          -> 8 Cleanup                    (stages are added checkpoint by checkpoint)
// ============================================================================
// ---------------------------------------------------------------------------
// Helpers: run the same steps for every microservice, in parallel branches
// ---------------------------------------------------------------------------
def serviceList() {
    return ['user-service', 'product-service', 'order-service', 'frontend']
}

def runPerService(String label, boolean failFast, Closure body) {
    def branches = [:]
    for (String svc : serviceList()) {
        def s = svc                       // capture loop variable for the closure
        branches["${label} ${s}".toString()] = { body(s) }
    }
    branches.failFast = failFast
    parallel branches
}

pipeline {
    agent any

    triggers {
        githubPush()            // run automatically on every push (GitHub webhook)
    }

    parameters {
        booleanParam(name: 'DEMO_FUNCTIONAL_FAILURE', defaultValue: false,
                     description: 'Run one deliberately failing Selenium test to demonstrate failure screenshots and the quality gate')
    }

    options {
        skipDefaultCheckout(true)   // checkout happens explicitly in stage 1
        timestamps()
        disableConcurrentBuilds()
        buildDiscarder(logRotator(numToKeepStr: '20'))
        timeout(time: 60, unit: 'MINUTES')
    }

    environment {
        // Docker image used as the build agent for every Python microservice
        BUILD_IMAGE  = 'python:3.12-slim'
        // Shared pip cache on the host so dependencies are downloaded only once
        AGENT_ARGS   = '-v /var/lib/jenkins/.cache/pip:/pip-cache -e PIP_CACHE_DIR=/pip-cache -e HOME=/tmp'
        MIN_COVERAGE = '80'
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

        stage('2. Build') {
            steps {
                script {
                    // Each microservice is built in parallel inside its own
                    // python:3.12-slim container (Docker as the build agent).
                    runPerService('Build', true) { svc ->
                        docker.image(env.BUILD_IMAGE).inside(env.AGENT_ARGS) {
                            dir("services/${svc}") {
                                sh """
                                    echo ">>> Building ${svc} in container: \$(python --version)"
                                    python -m venv .venv
                                    . .venv/bin/activate
                                    pip install --quiet -r requirements-dev.txt
                                    echo ">>> Installed dependencies:"
                                    pip list --format=freeze | grep -iE 'flask|sqlalchemy|psycopg|requests|prometheus|gunicorn|pytest'
                                    pip check
                                    python -m compileall -q -x '(\\.venv|tests)' .
                                    python -c "import app; print('>>> ${svc}: import OK')"
                                    echo ">>> BUILD SUCCESS: ${svc}"
                                """
                            }
                        }
                    }
                }
            }
            post {
                failure { echo 'BUILD FAILED - unit tests, image creation and deployment will NOT run.' }
            }
        }

        stage('3. Unit Tests') {
            steps {
                script {
                    runPerService('Test', false) { svc ->
                        docker.image(env.BUILD_IMAGE).inside(env.AGENT_ARGS) {
                            dir("services/${svc}") {
                                sh """
                                    . .venv/bin/activate
                                    mkdir -p reports
                                    pytest -W ignore::ResourceWarning \
                                        --junitxml=reports/junit.xml \
                                        --cov=. --cov-report=term \
                                        --cov-report=xml:reports/coverage.xml \
                                        --cov-report=html:reports/htmlcov \
                                        --cov-fail-under=${env.MIN_COVERAGE}
                                """
                            }
                        }
                    }
                }
            }
            post {
                always {
                    junit testResults: 'services/*/reports/junit.xml', allowEmptyResults: false
                    script {
                        for (String svc : serviceList()) {
                            publishHTML(target: [
                                reportName: "Coverage ${svc}",
                                reportDir: "services/${svc}/reports/htmlcov",
                                reportFiles: 'index.html',
                                keepAll: true, alwaysLinkToLastBuild: true, allowMissing: true
                            ])
                        }
                    }
                }
                failure { echo 'UNIT TESTS FAILED - Docker images will NOT be built or deployed.' }
            }
        }

        stage('4. Docker Images') {
            steps {
                script {
                    // Unique, traceable tag: <build number>-<git commit>, e.g. 7-a1b2c3d
                    env.IMAGE_TAG = "${env.BUILD_NUMBER}-${env.SHORT_SHA}"
                }
                withCredentials([usernamePassword(credentialsId: 'dockerhub-creds',
                                                  usernameVariable: 'DOCKERHUB_USER',
                                                  passwordVariable: 'DOCKERHUB_TOKEN')]) {
                    script { env.REGISTRY = env.DOCKERHUB_USER }   // reused by later stages
                    sh '''
                        echo "$DOCKERHUB_TOKEN" | docker login -u "$DOCKERHUB_USER" --password-stdin

                        for svc in user-service product-service order-service frontend; do
                            IMAGE="$DOCKERHUB_USER/shopsphere-$svc"
                            echo "================ Building $IMAGE:$IMAGE_TAG ================"
                            docker build \
                                --label org.opencontainers.image.revision="$GIT_COMMIT" \
                                --label org.opencontainers.image.version="$IMAGE_TAG" \
                                --label org.opencontainers.image.source="$GIT_URL" \
                                -t "$IMAGE:$IMAGE_TAG" \
                                -t "$IMAGE:latest" \
                                "services/$svc"
                        done

                        echo "================ Images built in this run ================"
                        docker images --filter "reference=$DOCKERHUB_USER/shopsphere-*:$IMAGE_TAG" \
                            --format "table {{.Repository}}\t{{.Tag}}\t{{.ID}}\t{{.Size}}"

                        for svc in user-service product-service order-service frontend; do
                            IMAGE="$DOCKERHUB_USER/shopsphere-$svc"
                            echo "================ Pushing $IMAGE ================"
                            docker push "$IMAGE:$IMAGE_TAG"
                            docker push "$IMAGE:latest"
                        done
                        docker logout
                    '''
                }
            }
            post {
                success { echo "Images pushed to DockerHub with tag ${env.IMAGE_TAG} (and 'latest')." }
                failure { echo 'IMAGE BUILD/PUSH FAILED - functional tests and deployment will NOT run.' }
            }
        }

        stage('5. Functional Tests') {
            environment {
                // A separate compose project per build, so runs never collide
                COMPOSE = "docker compose -p shopsphere-ci-${env.BUILD_NUMBER} -f docker-compose.yml -f docker-compose.test.yml"
            }
            steps {
                sh '''
                    # Test exactly the images built and pushed in stage 4
                    export DOCKERHUB_USER="$REGISTRY" IMAGE_TAG="$IMAGE_TAG"
                    export HOST_UID="$(id -u)" HOST_GID="$(id -g)"
                    export DEMO_FAILURE="$( [ "$DEMO_FUNCTIONAL_FAILURE" = "true" ] && echo 1 || true )"
                    rm -rf tests/functional/reports

                    echo "========== Starting test environment (images tagged $IMAGE_TAG) =========="
                    $COMPOSE up -d --no-build --wait --wait-timeout 240
                    $COMPOSE ps
                    echo "========== Images under test =========="
                    $COMPOSE images

                    echo "========== Running Selenium WebDriver tests =========="
                    $COMPOSE run --rm functional-tests
                '''
            }
            post {
                always {
                    junit testResults: 'tests/functional/reports/functional-results.xml', allowEmptyResults: true
                    publishHTML(target: [
                        reportName: 'Selenium Functional Test Report',
                        reportDir: 'tests/functional/reports',
                        reportFiles: 'functional-report.html',
                        keepAll: true, alwaysLinkToLastBuild: true, allowMissing: true
                    ])
                    archiveArtifacts artifacts: 'tests/functional/reports/**', allowEmptyArchive: true
                    sh '''
                        export DOCKERHUB_USER="$REGISTRY" IMAGE_TAG="$IMAGE_TAG"
                        $COMPOSE logs --no-color > functional-test-environment.log 2>&1 || true
                        $COMPOSE down -v --remove-orphans || true
                    '''
                    archiveArtifacts artifacts: 'functional-test-environment.log', allowEmptyArchive: true
                }
                failure {
                    echo 'FUNCTIONAL TESTS FAILED - screenshots of failed tests are archived under Build Artifacts. Deployment will NOT run.'
                }
            }
        }
    }

    post {
        success { echo "Pipeline SUCCEEDED for commit ${env.SHORT_SHA}" }
        failure { echo "Pipeline FAILED - later stages were skipped. Check the stage logs above." }
    }
}
