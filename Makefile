# AI-First Pipeline Makefile
# Provides convenient targets for common development tasks
# Targets prefixed with "vagrant-" are designed to run from the host and execute inside Vagrant VM

.PHONY: help
help: ## Show this help message
	@echo "AI-First Pipeline - Available targets:"
	@echo ""
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-30s\033[0m %s\n", $$1, $$2}'
	@echo ""
	@echo "Common workflows (host mode):"
	@echo "  make rebuild-dashboard             # Rebuild dashboard after code changes"
	@echo "  make rebuild-agent                 # Rebuild agent image"
	@echo "  make rebuild-all                   # Rebuild all images"
	@echo "  make status                        # Check cluster status"
	@echo ""
	@echo "Vagrant mode: use vagrant-* prefixed targets (e.g. make vagrant-status)"

##@ Vagrant: Dashboard Management

vagrant-build-dashboard: ## Build dashboard image only (no redeploy)
	vagrant ssh -c "cd /vagrant/deploy/scripts && sudo bash 05a-build-dashboard.sh"

vagrant-rebuild-dashboard: ## Rebuild and redeploy dashboard (for src code changes)
	@echo "==> Rebuilding dashboard image..."
	vagrant ssh -c "cd /vagrant/deploy/scripts && sudo bash 05a-build-dashboard.sh"
	vagrant ssh -c "kubectl delete pod -n ai-pipeline -l app=pipeline-dashboard --wait=false"
	@echo "==> Waiting for dashboard pod to be ready..."
	vagrant ssh -c "kubectl wait --for=condition=ready pod -n ai-pipeline -l app=pipeline-dashboard --timeout=60s" || true
	@echo "✓ Dashboard rebuilt and redeployed"
	@echo "   Access at: https://dashboard.local"

vagrant-dashboard-logs: ## Follow dashboard logs
	vagrant ssh -c "kubectl logs -n ai-pipeline -l app=pipeline-dashboard -f"

##@ Vagrant: Agent Management

vagrant-build-agent: ## Build agent image only (no pod restart needed)
	vagrant ssh -c "cd /vagrant/deploy/scripts && sudo bash 05b-build-agent.sh"

vagrant-rebuild-agent: ## Rebuild agent image (has Claude CLI, used for K8s jobs)
	@echo "==> Building pipeline-agent image..."
	vagrant ssh -c "cd /vagrant/deploy/scripts && sudo bash 05b-build-agent.sh"
	@echo "✓ Agent image rebuilt and imported to k3s"
	@echo "   New jobs will use the updated image"

vagrant-agent-test: ## Run a test job with the agent image
	@echo "==> Testing agent image..."
	vagrant ssh -c "kubectl run test-agent --rm -i --restart=Never --image=pipeline-agent:latest -n ai-pipeline -- claude --version" || true

##@ Vagrant: Emulator Management

vagrant-rebuild-jira: ## Rebuild and redeploy Jira emulator
	@echo "==> Rebuilding Jira emulator..."
	vagrant ssh -c "cd /vagrant/deploy/scripts && sudo bash 05b-build-jira-emulator.sh"
	vagrant ssh -c "kubectl rollout restart deployment/jira-emulator -n ai-pipeline"
	vagrant ssh -c "kubectl rollout status deployment/jira-emulator -n ai-pipeline --timeout=60s"
	@echo "✓ Jira emulator rebuilt and redeployed"

vagrant-rebuild-github: ## Rebuild and redeploy GitHub emulator
	@echo "==> Rebuilding GitHub emulator..."
	vagrant ssh -c "cd /vagrant/deploy/scripts && sudo bash 05a-build-github-emulator.sh"
	vagrant ssh -c "kubectl rollout restart deployment/github-emulator -n ai-pipeline"
	vagrant ssh -c "kubectl rollout status deployment/github-emulator -n ai-pipeline --timeout=60s"
	@echo "✓ GitHub emulator rebuilt and redeployed"

vagrant-rebuild-gitlab: ## Rebuild and redeploy GitLab emulator
	@echo "==> Rebuilding GitLab emulator..."
	vagrant ssh -c "cd /vagrant/deploy/scripts && sudo bash 05f-build-gitlab-emulator.sh"
	vagrant ssh -c "kubectl rollout restart deployment/gitlab-emulator -n ai-pipeline"
	vagrant ssh -c "kubectl rollout status deployment/gitlab-emulator -n ai-pipeline --timeout=60s"
	@echo "✓ GitLab emulator rebuilt and redeployed"

##@ Vagrant: Secrets Management

GCP_CREDS ?= $(HOME)/.config/gcloud/application_default_credentials.json

vagrant-push-gcp-creds: ## Install local ADC for vagrant and create/update the gcp-credentials secret
	@test -f "$(GCP_CREDS)" || { echo "ERROR: $(GCP_CREDS) not found. Run 'gcloud auth application-default login' first."; exit 1; }
	@echo "==> Installing GCP credentials for the vagrant user and ai-pipeline namespace..."
	cat "$(GCP_CREDS)" | vagrant ssh -c '\
		cat > /tmp/gcp-creds.json && \
		sudo install -d -m 700 -o vagrant -g vagrant /home/vagrant/.config/gcloud && \
		sudo install -m 600 -o vagrant -g vagrant /tmp/gcp-creds.json /home/vagrant/.config/gcloud/application_default_credentials.json && \
		kubectl -n ai-pipeline create secret generic gcp-credentials \
			--from-file=credentials.json=/tmp/gcp-creds.json \
			--dry-run=client -o yaml | kubectl apply -f - && \
		rm -f /tmp/gcp-creds.json'
	@echo "✓ ADC installed for vagrant and gcp-credentials secret created/updated"

##@ Vagrant: Full Stack Management

vagrant-build-all: ## Build dashboard, agent, and Markov images (no redeploy)
	@echo "==> Building dashboard, agent, and Markov images..."
	@$(MAKE) vagrant-build-dashboard
	@$(MAKE) vagrant-build-agent
	@$(MAKE) vagrant-rebuild-markov
	@echo "✓ Dashboard, agent, and Markov images built"

vagrant-rebuild-all: ## Redeploy dashboard and rebuild agent and Markov images
	@echo "==> Rebuilding dashboard, agent, and Markov images..."
	@$(MAKE) vagrant-rebuild-dashboard
	@$(MAKE) vagrant-build-agent
	@$(MAKE) vagrant-rebuild-markov
	@echo "✓ Dashboard redeployed; agent and Markov images rebuilt"

vagrant-rebuild-all-with-emulators: ## Rebuild all images including emulators
	@echo "==> Rebuilding all images (dashboard, agent, emulators)..."
	vagrant ssh -c "cd /vagrant/deploy/scripts && sudo bash 05-build-images.sh"
	@echo "✓ All images rebuilt"

vagrant-deploy-all: ## Run full deployment from scratch
	vagrant ssh -c "cd /vagrant/deploy/scripts && sudo bash deploy-all.sh"

vagrant-clone-repos: ## Clone component and third-party source repositories into /vagrant/checkouts
	vagrant ssh -c "cd /vagrant && PROJECT_ROOT=/vagrant bash deploy/scripts/00-clone-component-repos.sh && PROJECT_ROOT=/vagrant bash deploy/scripts/00-clone-third-party-dependencies.sh"

vagrant-restart-all: ## Restart all pipeline pods
	vagrant ssh -c "kubectl rollout restart deployment -n ai-pipeline"
	@echo "==> Waiting for rollouts to complete..."
	vagrant ssh -c "kubectl rollout status deployment --all -n ai-pipeline --timeout=120s"

##@ Vagrant: Status & Debugging

vagrant-status: ## Check cluster and pod status
	@echo "==> Cluster Status:"
	vagrant ssh -c "kubectl get nodes"
	@echo ""
	@echo "==> Pipeline Pods:"
	vagrant ssh -c "kubectl get pods -n ai-pipeline -o wide"
	@echo ""
	@echo "==> Pipeline Services:"
	vagrant ssh -c "kubectl get svc -n ai-pipeline"
	@echo ""
	@echo "==> Recent Jobs:"
	vagrant ssh -c "kubectl get jobs -n ai-pipeline --sort-by=.metadata.creationTimestamp | tail -10"

vagrant-images: ## List imported k3s images
	vagrant ssh -c "sudo k3s ctr images ls | grep -E 'ai-first-pipeline|pipeline-agent|github-emulator|gitlab-emulator|jira-emulator|ingress-proxy'"

vagrant-logs-dashboard: vagrant-dashboard-logs ## Alias for vagrant-dashboard-logs

vagrant-logs-jira: ## Follow Jira emulator logs
	vagrant ssh -c "kubectl logs -n ai-pipeline -l app=jira-emulator -f"

vagrant-logs-github: ## Follow GitHub emulator logs
	vagrant ssh -c "kubectl logs -n ai-pipeline -l app=github-emulator -f"

vagrant-logs-gitlab: ## Follow GitLab emulator logs
	vagrant ssh -c "kubectl logs -n ai-pipeline -l app=gitlab-emulator -f"

vagrant-deploy-gitlab-runner: ## Deploy GitLab Runner (in-cluster k8s executor)
	vagrant ssh -c "cd /vagrant/deploy/scripts && sudo bash 15-deploy-gitlab-runner.sh"

vagrant-logs-gitlab-runner: ## Follow GitLab Runner logs
	vagrant ssh -c "kubectl logs -n gitlab-runner -l app=gitlab-runner -f"

vagrant-gitlab-runner-status: ## Show GitLab Runner pod status
	vagrant ssh -c "kubectl get pods -n gitlab-runner -o wide"

vagrant-logs-mlflow: ## Follow MLflow logs
	vagrant ssh -c "kubectl logs -n ai-pipeline -l app=mlflow -f"

vagrant-logs-job: ## Follow last job logs (set JOB_NAME=<name> to specify)
	@if [ -z "$(JOB_NAME)" ]; then \
		echo "Finding most recent job..."; \
		JOB=$$(vagrant ssh -c "kubectl get jobs -n ai-pipeline --sort-by=.metadata.creationTimestamp -o name | tail -1"); \
		echo "Following logs for $$JOB"; \
		vagrant ssh -c "kubectl logs -n ai-pipeline $$JOB -f"; \
	else \
		vagrant ssh -c "kubectl logs -n ai-pipeline job/$(JOB_NAME) -f"; \
	fi

vagrant-describe-job: ## Describe last job (set JOB_NAME=<name> to specify)
	@if [ -z "$(JOB_NAME)" ]; then \
		JOB=$$(vagrant ssh -c "kubectl get jobs -n ai-pipeline --sort-by=.metadata.creationTimestamp -o name | tail -1"); \
		vagrant ssh -c "kubectl describe -n ai-pipeline $$JOB"; \
	else \
		vagrant ssh -c "kubectl describe -n ai-pipeline job/$(JOB_NAME)"; \
	fi

##@ Vagrant: Elasticsearch & Trace Sync

vagrant-sync-traces: ## Sync MLflow traces to Elasticsearch (incremental)
	@echo "==> Syncing MLflow traces to Elasticsearch..."
	vagrant ssh -c "kubectl exec -n ai-pipeline deploy/pipeline-dashboard -c dashboard -- uv run python /app/scripts/sync_mlflow_to_elastic.py"

vagrant-sync-traces-full: ## Full resync of all MLflow traces to Elasticsearch
	@echo "==> Full resync of MLflow traces to Elasticsearch..."
	vagrant ssh -c "kubectl exec -n ai-pipeline deploy/pipeline-dashboard -c dashboard -- uv run python /app/scripts/sync_mlflow_to_elastic.py --full"

vagrant-logs-elasticsearch: ## Follow Elasticsearch logs
	vagrant ssh -c "kubectl logs -n ai-pipeline -l app=elasticsearch -f"

##@ Vagrant: Markov Management

vagrant-markov-kill: ## Kill all running markov jobs and pods
	@echo "==> Deleting all markov jobs..."
	vagrant ssh -c "kubectl delete jobs -n ai-pipeline -l app=markov --wait=false 2>/dev/null" || true
	@echo "==> Deleting any orphaned markov pods..."
	vagrant ssh -c "kubectl delete pods -n ai-pipeline -l app=markov --wait=false 2>/dev/null" || true
	@echo "✓ All markov jobs and pods deleted"

vagrant-markov-status: ## Show markov run status
	vagrant ssh -c "kubectl get jobs -n ai-pipeline -l app=markov --sort-by=.metadata.creationTimestamp | tail -20"

vagrant-markov-logs: ## Follow markovd logs
	vagrant ssh -c "kubectl logs -n ai-pipeline -l app=markovd -f"

vagrant-rebuild-markovd: ## Rebuild and redeploy markovd
	@echo "==> Building markovd image..."
	vagrant ssh -c "cd /vagrant && bash deploy/scripts/05c-build-markovd.sh"
	@echo "==> Restarting markovd..."
	vagrant ssh -c "kubectl rollout restart deployment/markovd -n ai-pipeline"
	vagrant ssh -c "kubectl rollout status deployment/markovd -n ai-pipeline --timeout=60s"
	@echo "✓ markovd rebuilt and redeployed"

vagrant-rebuild-markov: ## Build and import the Markov job image
	@echo "==> Building Markov job image..."
	vagrant ssh -c "cd /vagrant && bash deploy/scripts/05d-build-markov.sh"
	@echo "✓ Markov job image rebuilt and imported"

vagrant-rebuild-ingress-proxy: ## Rebuild and redeploy ingress proxy (Go reverse proxy)
	@echo "==> Rebuilding ingress proxy..."
	vagrant ssh -c "cd /vagrant/deploy/scripts && sudo bash 09-deploy-ingress-proxy.sh"
	@echo "✓ Ingress proxy rebuilt and redeployed"

vagrant-rebuild-observatory: ## Rebuild and redeploy Observatory
	@echo "==> Building observatory image..."
	vagrant ssh -c "cd /vagrant && sudo bash deploy/scripts/05e-build-observatory.sh"
	@echo "==> Applying manifest and restarting observatory..."
	vagrant ssh -c "kubectl apply -f /vagrant/deploy/k8s/18-observatory.yaml"
	vagrant ssh -c "kubectl rollout restart deployment/observatory -n ai-pipeline"
	vagrant ssh -c "kubectl rollout status deployment/observatory -n ai-pipeline --timeout=120s"
	@echo "✓ Observatory rebuilt and redeployed"

vagrant-logs-observatory: ## Follow Observatory logs
	vagrant ssh -c "kubectl logs -n ai-pipeline -l app=observatory -f"

vagrant-rebuild-org-pulse: ## Rebuild and redeploy Org Pulse
	@echo "==> Building Org Pulse images..."
	vagrant ssh -c "cd /vagrant && sudo bash deploy/scripts/05l-build-org-pulse.sh"
	@echo "==> Applying manifest and restarting Org Pulse..."
	vagrant ssh -c "kubectl apply -f /vagrant/deploy/k8s/28-org-pulse.yaml"
	vagrant ssh -c "kubectl rollout restart deployment/org-pulse-backend deployment/org-pulse-frontend -n ai-pipeline"
	vagrant ssh -c "kubectl rollout status deployment/org-pulse-backend -n ai-pipeline --timeout=180s"
	vagrant ssh -c "kubectl rollout status deployment/org-pulse-frontend -n ai-pipeline --timeout=120s"
	@echo "✓ Org Pulse rebuilt and redeployed"

vagrant-logs-org-pulse: ## Follow Org Pulse backend logs
	vagrant ssh -c "kubectl logs -n ai-pipeline -l app=org-pulse,component=backend -f"

vagrant-rebuild-relay: ## Rebuild and redeploy Model Relay
	@echo "==> Building Model Relay image..."
	vagrant ssh -c "cd /vagrant && sudo bash deploy/scripts/05m-build-model-relay.sh"
	@echo "==> Applying manifest and restarting Model Relay..."
	vagrant ssh -c "kubectl apply -f /vagrant/deploy/k8s/29-model-relay.yaml"
	vagrant ssh -c "kubectl rollout restart deployment/model-relay -n ai-pipeline"
	vagrant ssh -c "kubectl rollout status deployment/model-relay -n ai-pipeline --timeout=180s"
	@echo "✓ Model Relay rebuilt and redeployed"

vagrant-logs-relay: ## Follow Model Relay logs
	vagrant ssh -c "kubectl logs -n ai-pipeline -l app=model-relay -f"

##@ Vagrant: Backup & Restore

vagrant-backup: ## Backup all service data to ./backups/<timestamp>/
	vagrant ssh -c "sudo bash /vagrant/deploy/scripts/backup.sh"

vagrant-backup-full: ## Backup all data including workspace and context PVCs
	vagrant ssh -c "sudo bash /vagrant/deploy/scripts/backup.sh --include-workspace --include-context"

vagrant-restore: ## Restore from backup (set BACKUP=<path>, e.g. BACKUP=/vagrant/backups/2026-05-01_143028)
	@if [ -z "$(BACKUP)" ]; then \
		echo "ERROR: Set BACKUP=<path> (e.g. make vagrant-restore BACKUP=/vagrant/backups/2026-05-01_143028)"; \
		echo "Run 'make vagrant-list-backups' to see available backups."; \
		exit 1; \
	fi
	vagrant ssh -c "sudo bash /vagrant/deploy/scripts/restore.sh $(BACKUP)"

vagrant-list-backups: ## List available backups
	vagrant ssh -c "bash /vagrant/deploy/scripts/list-backups.sh"

##@ Vagrant: Cleanup

vagrant-delete-jobs: ## Delete all completed/failed jobs
	vagrant ssh -c "kubectl delete jobs -n ai-pipeline --all"

vagrant-clean-images: ## Remove all local docker images (frees space)
	vagrant ssh -c "sudo docker system prune -af"

vagrant-reset: ## Delete namespace and reinstall (WARNING: destructive)
	@echo "WARNING: This will delete the ai-pipeline namespace and all resources!"
	@read -p "Are you sure? (yes/no): " confirm && [ "$$confirm" = "yes" ]
	vagrant ssh -c "kubectl delete namespace ai-pipeline || true"
	vagrant ssh -c "cd /vagrant/deploy/scripts && sudo bash deploy-all.sh"

##@ Host: K3s on Host (no Vagrant)
#
# These targets run k3s directly on the host machine.
# Deploy scripts use PROJECT_ROOT to find project files.

HOST_PROJECT_ROOT := $(shell pwd)
BREADBOARD_DOMAIN ?= local
BREADBOARD_SPLIT_DNS ?= 0
BREADBOARD_UPDATE_HOSTS ?= 0
FORCE_REBUILD ?= 1
# published (pinned GHCR releases) or local (build from checkouts); see docs/releases.md
BREADBOARD_IMAGE_SOURCE ?= published
export BREADBOARD_DOMAIN BREADBOARD_SPLIT_DNS BREADBOARD_UPDATE_HOSTS FORCE_REBUILD BREADBOARD_IMAGE_SOURCE

host-install-k3s: ## Install K3s on host with /data auto-detection
	sudo bash deploy/scripts/01-install-k3s-host.sh

host-kubeconfig: ## Install protected user kubeconfig and configure Bash selection
	bash deploy/scripts/host-kubeconfig.sh

host-deploy-all: ## Run full deployment from scratch on host
	sudo PROJECT_ROOT=$(HOST_PROJECT_ROOT) BREADBOARD_DOMAIN="$${BREADBOARD_DOMAIN}" BREADBOARD_SPLIT_DNS="$${BREADBOARD_SPLIT_DNS}" BREADBOARD_UPDATE_HOSTS="$${BREADBOARD_UPDATE_HOSTS}" FORCE_REBUILD="$${FORCE_REBUILD}" BREADBOARD_IMAGE_SOURCE="$${BREADBOARD_IMAGE_SOURCE}" bash deploy/scripts/deploy-all.sh

host-rebuild-prereqs: ## Install cert-manager, namespace, CA, secrets, storage, and RBAC on host
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/02-install-cert-manager.sh
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/03-setup-certificates.sh
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/04-extract-ca-cert.sh
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/06-create-secrets.sh
	kubectl apply -f deploy/k8s/03-storage.yaml
	kubectl apply -f deploy/k8s/14-pipeline-storage.yaml
	kubectl apply -f deploy/k8s/16-pipeline-rbac.yaml
	@echo "✓ Prerequisites ready in namespace ai-pipeline"

host-conformance-reset: ## Reset conformance state including the OpenShell gateway (prompts)
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/25-reset-conformance.sh

host-conformance: ## Run the Fullsend conformance triage and leave an evidence folder
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/24-run-conformance-triage.sh

host-conformance-all: ## Deploy, reset conformance state, then run the triage (prompts)
	sudo PROJECT_ROOT=$(HOST_PROJECT_ROOT) BREADBOARD_DOMAIN="$${BREADBOARD_DOMAIN}" BREADBOARD_SPLIT_DNS="$${BREADBOARD_SPLIT_DNS}" BREADBOARD_UPDATE_HOSTS="$${BREADBOARD_UPDATE_HOSTS}" FORCE_REBUILD="$${FORCE_REBUILD}" BREADBOARD_IMAGE_SOURCE="$${BREADBOARD_IMAGE_SOURCE}" bash deploy/scripts/deploy-all.sh
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/25-reset-conformance.sh
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/24-run-conformance-triage.sh

host-push-vertex-env: ## Update Vertex/Jira secrets from .env and restart resident consumers
	@test -f "$(HOST_PROJECT_ROOT)/.env" || { echo "ERROR: $(HOST_PROJECT_ROOT)/.env not found"; exit 1; }
	@echo "==> Updating pipeline secrets from .env..."
	sudo PROJECT_ROOT="$(HOST_PROJECT_ROOT)" bash deploy/scripts/06-create-secrets.sh
	@echo "==> Restarting workloads that consume the updated environment..."
	@for deployment in pipeline-dashboard observatory claude-agent github-actions-runner; do \
		if kubectl get deployment "$$deployment" -n ai-pipeline >/dev/null 2>&1; then \
			kubectl rollout restart "deployment/$$deployment" -n ai-pipeline; \
		else \
			echo "  - $$deployment not deployed; skipping"; \
		fi; \
	done
	@echo "✓ Vertex environment pushed and resident consumers restarted"

host-clone-repos: ## Clone component and third-party source repositories into checkouts on host
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/00-clone-component-repos.sh
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/00-clone-third-party-dependencies.sh

host-deploy-openshell: ## Deploy Agent Sandbox and OpenShell on host
	sudo PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/16-deploy-openshell.sh

host-build-dashboard: ## Build dashboard image on host
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/05a-build-dashboard.sh

host-rebuild-dashboard: ## Rebuild and redeploy dashboard on host
	@echo "==> Rebuilding dashboard image..."
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/05a-build-dashboard.sh
	bash deploy/scripts/apply-domain-manifests.sh deploy/k8s/20-pipeline-dashboard.yaml
	kubectl delete pod -n ai-pipeline -l app=pipeline-dashboard --wait=false
	@echo "==> Waiting for dashboard pod to be ready..."
	kubectl wait --for=condition=ready pod -n ai-pipeline -l app=pipeline-dashboard --timeout=60s || true
	@echo "✓ Dashboard rebuilt and redeployed"

host-rebuild-fullsend-dashboard: ## Rebuild and redeploy Fullsend dashboard on host
	@echo "==> Rebuilding Fullsend dashboard image..."
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/05j-build-fullsend-dashboard.sh
	bash deploy/scripts/apply-domain-manifests.sh deploy/k8s/26-fullsend-dashboard.yaml
	kubectl rollout restart deployment/fullsend-dashboard -n ai-pipeline
	kubectl rollout status deployment/fullsend-dashboard -n ai-pipeline --timeout=60s
	@echo "✓ Fullsend dashboard rebuilt and redeployed"

# Fullsend's behaviour-test suite against the emulator and the dev mint
# (.ledger/plans/fullsend-behaviour-tests-plan.md). bt-seed is idempotent:
# the pool org, its App installations and the test actors (tokens in the
# ignored deploy/fullsend/behaviour/.env.actors), then the mint's allowlists from
# deploy/fullsend/behaviour/pool.env (applying the manifest restarts the mint
# only when they changed). bt-run options: FEATURES (godog paths under
# e2e/behaviour), TAGS, CONCURRENCY, FULLSEND_REF (non-vendored at that ref),
# TIMEOUT (go test timeout, default 45m).
bt-seed: ## Seed the Fullsend behaviour-test pool org and mint allowlists
	python3 deploy/fullsend/seed/seed-behaviour-pool.py
	python3 deploy/fullsend/behaviour/mint-pool.py write
	bash deploy/scripts/apply-domain-manifests.sh deploy/k8s/24-fullsend-mint-dev.yaml
	kubectl rollout status deployment/fullsend-mint-dev -n ai-pipeline --timeout=120s

bt-run: ## Run Fullsend behaviour tests against the stack (FEATURES=, TAGS=, FULLSEND_REF=)
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) BT_FEATURES="$(FEATURES)" BT_TAGS="$(TAGS)" \
	  BT_CONCURRENCY="$(or $(CONCURRENCY),1)" BT_FULLSEND_REF="$(FULLSEND_REF)" \
	  BT_TIMEOUT="$(or $(TIMEOUT),45m)" \
	  bash deploy/fullsend/behaviour/run.sh

host-build-agent: ## Build agent image on host
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/05b-build-agent.sh

host-rebuild-agent: ## Rebuild agent image on host
	@echo "==> Building pipeline-agent image..."
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) DOCKER_BUILD_ARGS="$(DOCKER_BUILD_ARGS)" bash deploy/scripts/05b-build-agent.sh
	@echo "✓ Agent image rebuilt and imported to k3s"

host-agent-test: ## Run a test job with the agent image on host
	@echo "==> Testing agent image..."
	kubectl run test-agent --rm -i --restart=Never --image=pipeline-agent:latest -n ai-pipeline -- claude --version || true

host-rebuild-jira: ## Rebuild and redeploy Jira emulator on host
	@echo "==> Rebuilding Jira emulator..."
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/05b-build-jira-emulator.sh
	kubectl apply -f deploy/k8s/11-jira-emulator-config.yaml
	bash deploy/scripts/apply-domain-manifests.sh deploy/k8s/12-jira-emulator.yaml
	kubectl rollout restart deployment/jira-emulator -n ai-pipeline
	kubectl rollout status deployment/jira-emulator -n ai-pipeline --timeout=60s
	@echo "✓ Jira emulator rebuilt and redeployed"

host-rebuild-github: ## Rebuild and redeploy GitHub emulator on host
	@echo "==> Rebuilding GitHub emulator..."
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/05a-build-github-emulator.sh
	kubectl apply -f deploy/k8s/09-github-emulator-config.yaml
	bash deploy/scripts/apply-domain-manifests.sh deploy/k8s/10-github-emulator.yaml
	kubectl rollout restart deployment/github-emulator -n ai-pipeline
	kubectl rollout status deployment/github-emulator -n ai-pipeline --timeout=60s
	@echo "✓ GitHub emulator rebuilt and redeployed"

host-rebuild-gitlab: ## Rebuild and redeploy GitLab emulator on host
	@echo "==> Rebuilding GitLab emulator..."
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/05f-build-gitlab-emulator.sh
	bash deploy/scripts/apply-domain-manifests.sh deploy/k8s/19-gitlab-emulator.yaml
	kubectl rollout restart deployment/gitlab-emulator -n ai-pipeline
	kubectl rollout status deployment/gitlab-emulator -n ai-pipeline --timeout=60s
	@echo "✓ GitLab emulator rebuilt and redeployed"

host-build-all: ## Build dashboard, agent, and Markov images on host
	@echo "==> Building dashboard, agent, and Markov images..."
	@$(MAKE) host-build-dashboard
	@$(MAKE) host-build-agent
	@$(MAKE) host-rebuild-markov
	@echo "✓ Dashboard, agent, and Markov images built"

host-rebuild-all: ## Redeploy dashboard and rebuild agent and Markov images on host
	@echo "==> Rebuilding dashboard, agent, and Markov images..."
	@$(MAKE) host-rebuild-dashboard
	@$(MAKE) host-build-agent
	@$(MAKE) host-rebuild-markov
	@echo "✓ Dashboard redeployed; agent and Markov images rebuilt"

host-rebuild-all-with-emulators: ## Rebuild all images including emulators on host
	@echo "==> Rebuilding all images..."
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/05-build-images.sh
	@echo "✓ All images rebuilt"

host-restart-all: ## Restart all pipeline pods on host
	kubectl rollout restart deployment -n ai-pipeline
	@echo "==> Waiting for rollouts to complete..."
	kubectl rollout status deployment --all -n ai-pipeline --timeout=120s

host-status: ## Check cluster and pod status on host
	@echo "==> Cluster Status:"
	kubectl get nodes
	@echo ""
	@echo "==> Pipeline Pods:"
	kubectl get pods -n ai-pipeline -o wide
	@echo ""
	@echo "==> Pipeline Services:"
	kubectl get svc -n ai-pipeline
	@echo ""
	@echo "==> Recent Jobs:"
	kubectl get jobs -n ai-pipeline --sort-by=.metadata.creationTimestamp | tail -10

host-images: ## List imported k3s images on host
	sudo k3s ctr images ls | grep -E 'pipeline-agent|pipeline-dashboard|github-emulator|gitlab-emulator|jira-emulator|ingress-proxy|markov' || true

host-rebuild-ingress-proxy: ## Rebuild and redeploy ingress proxy on host
	@echo "==> Rebuilding ingress proxy..."
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/09-deploy-ingress-proxy.sh
	@echo "✓ Ingress proxy rebuilt and redeployed"

host-rebuild-observatory: ## Rebuild and redeploy Observatory on host
	@echo "==> Building observatory image..."
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/05e-build-observatory.sh
	@echo "==> Applying manifest and restarting observatory..."
	kubectl apply -f deploy/k8s/18-observatory.yaml
	kubectl rollout restart deployment/observatory -n ai-pipeline
	kubectl rollout status deployment/observatory -n ai-pipeline --timeout=120s
	@echo "✓ Observatory rebuilt and redeployed"

host-logs-observatory: ## Follow Observatory logs on host
	kubectl logs -n ai-pipeline -l app=observatory -f

host-deploy-org-pulse: ## Deploy Org Pulse (first time) on host
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/26-deploy-org-pulse.sh

host-rebuild-org-pulse: ## Rebuild and redeploy Org Pulse on host
	@echo "==> Building Org Pulse images..."
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/05l-build-org-pulse.sh
	@echo "==> Applying manifest and restarting Org Pulse..."
	bash deploy/scripts/apply-domain-manifests.sh deploy/k8s/28-org-pulse.yaml
	kubectl rollout restart deployment/org-pulse-backend deployment/org-pulse-frontend -n ai-pipeline
	kubectl rollout status deployment/org-pulse-backend -n ai-pipeline --timeout=180s
	kubectl rollout status deployment/org-pulse-frontend -n ai-pipeline --timeout=120s
	@echo "✓ Org Pulse rebuilt and redeployed"

host-logs-org-pulse: ## Follow Org Pulse backend logs on host
	kubectl logs -n ai-pipeline -l app=org-pulse,component=backend -f

host-deploy-relay: ## Deploy Model Relay (first time) on host
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/27-deploy-model-relay.sh

host-rebuild-relay: ## Rebuild and redeploy Model Relay on host
	@echo "==> Building Model Relay image..."
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/05m-build-model-relay.sh
	@echo "==> Applying manifest and restarting Model Relay..."
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/27-deploy-model-relay.sh
	kubectl rollout restart deployment/model-relay -n ai-pipeline
	kubectl rollout status deployment/model-relay -n ai-pipeline --timeout=180s
	@echo "✓ Model Relay rebuilt and redeployed"

host-relay-admin-key: ## Print the Model Relay admin console key
	@kubectl get secret model-relay-admin -n ai-pipeline -o jsonpath='{.data.admin-api-key}' | base64 -d; echo

host-logs-relay: ## Follow Model Relay logs on host
	kubectl logs -n ai-pipeline -l app=model-relay -f

host-rebuild-hooksink: ## Rebuild and redeploy the webhook sink on host
	@echo "==> Building webhook sink image..."
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/05n-build-hooksink.sh
	@echo "==> Applying manifest and restarting webhook sink..."
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/28-deploy-hooksink.sh
	kubectl rollout restart deployment/hooksink -n ai-pipeline
	kubectl rollout status deployment/hooksink -n ai-pipeline --timeout=120s
	@echo "✓ Webhook sink rebuilt and redeployed"

host-logs-hooksink: ## Follow webhook sink logs on host
	kubectl logs -n ai-pipeline -l app=hooksink -f

host-hooksink-tokens: ## Print the webhook sink admin key and default tokens
	@for key in admin-key default-sender-token default-consumer-token; do \
	  printf '%-24s ' "$$key"; \
	  kubectl get secret hooksink-tokens -n ai-pipeline -o jsonpath="{.data.$$key}" | base64 -d; echo; \
	done

host-deploy-dojo: ## Build and deploy optional Workflow Dojo (dojo.local) on host
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/05n-build-workflow-dojo.sh
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/28-deploy-workflow-dojo.sh
	@echo "✓ Workflow Dojo deployed; run make host-rebuild-ingress-proxy once to add the dojo.local route"

host-rebuild-dojo: ## Rebuild and redeploy Workflow Dojo on host
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/05n-build-workflow-dojo.sh
	bash deploy/scripts/workflow-dojo-admin-secret.sh
	kubectl apply -f deploy/k8s/31-workflow-dojo.yaml
	kubectl rollout restart deployment/workflow-dojo -n ai-pipeline
	kubectl rollout status deployment/workflow-dojo -n ai-pipeline --timeout=180s
	@echo "✓ Workflow Dojo rebuilt and redeployed"

host-dojo-relay-key: ## Provision (or with ROTATE=1, rotate) the Workflow Dojo relay key Secret
	python3 deploy/scripts/workflow-dojo-relay-key.py $(if $(ROTATE),--rotate,)

host-logs-dojo: ## Follow Workflow Dojo logs on host
	kubectl logs -n ai-pipeline -l app=workflow-dojo -f

host-logs-dashboard: ## Follow dashboard logs on host
	kubectl logs -n ai-pipeline -l app=pipeline-dashboard -f

host-logs-jira: ## Follow Jira emulator logs on host
	kubectl logs -n ai-pipeline -l app=jira-emulator -f

host-logs-github: ## Follow GitHub emulator logs on host
	kubectl logs -n ai-pipeline -l app=github-emulator -f

host-logs-gitlab: ## Follow GitLab emulator logs on host
	kubectl logs -n ai-pipeline -l app=gitlab-emulator -f

host-deploy-gitlab-runner: ## Deploy GitLab Runner (in-cluster k8s executor) on host
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/15-deploy-gitlab-runner.sh

host-logs-gitlab-runner: ## Follow GitLab Runner logs on host
	kubectl logs -n gitlab-runner -l app=gitlab-runner -f

host-gitlab-runner-status: ## Show GitLab Runner pod status on host
	kubectl get pods -n gitlab-runner -o wide

host-logs-mlflow: ## Follow MLflow logs on host
	kubectl logs -n ai-pipeline -l app=mlflow -f

host-logs-job: ## Follow last job logs on host (set JOB_NAME=<name> to specify)
	@if [ -z "$(JOB_NAME)" ]; then \
		echo "Finding most recent job..."; \
		JOB=$$(kubectl get jobs -n ai-pipeline --sort-by=.metadata.creationTimestamp -o name | tail -1); \
		echo "Following logs for $$JOB"; \
		kubectl logs -n ai-pipeline $$JOB -f; \
	else \
		kubectl logs -n ai-pipeline job/$(JOB_NAME) -f; \
	fi

host-describe-job: ## Describe last job on host (set JOB_NAME=<name> to specify)
	@if [ -z "$(JOB_NAME)" ]; then \
		JOB=$$(kubectl get jobs -n ai-pipeline --sort-by=.metadata.creationTimestamp -o name | tail -1); \
		kubectl describe -n ai-pipeline $$JOB; \
	else \
		kubectl describe -n ai-pipeline job/$(JOB_NAME); \
	fi

host-push-gcp-creds: ## Create/update gcp-credentials secret from local ADC
	@test -f "$(GCP_CREDS)" || { echo "ERROR: $(GCP_CREDS) not found. Run 'gcloud auth application-default login' first."; exit 1; }
	@echo "==> Pushing GCP credentials to ai-pipeline namespace..."
	kubectl -n ai-pipeline create secret generic gcp-credentials \
		--from-file=credentials.json="$(GCP_CREDS)" \
		--dry-run=client -o yaml | kubectl apply -f -
	@echo "✓ gcp-credentials secret created/updated in ai-pipeline namespace"

host-sync-traces: ## Sync MLflow traces to Elasticsearch on host (incremental)
	@echo "==> Syncing MLflow traces to Elasticsearch..."
	kubectl exec -n ai-pipeline deploy/pipeline-dashboard -c dashboard -- uv run python /app/scripts/sync_mlflow_to_elastic.py

host-sync-traces-full: ## Full resync of MLflow traces on host
	@echo "==> Full resync of MLflow traces to Elasticsearch..."
	kubectl exec -n ai-pipeline deploy/pipeline-dashboard -c dashboard -- uv run python /app/scripts/sync_mlflow_to_elastic.py --full

host-logs-elasticsearch: ## Follow Elasticsearch logs on host
	kubectl logs -n ai-pipeline -l app=elasticsearch -f

host-markov-kill: ## Kill all running markov jobs and pods on host
	@echo "==> Deleting all markov jobs..."
	kubectl delete jobs -n ai-pipeline -l app=markov --wait=false 2>/dev/null || true
	@echo "==> Deleting any orphaned markov pods..."
	kubectl delete pods -n ai-pipeline -l app=markov --wait=false 2>/dev/null || true
	@echo "✓ All markov jobs and pods deleted"

host-markov-status: ## Show markov run status on host
	kubectl get jobs -n ai-pipeline -l app=markov --sort-by=.metadata.creationTimestamp | tail -20

host-markov-logs: ## Follow markovd logs on host
	kubectl logs -n ai-pipeline -l app=markovd -f

host-deploy-markovd: ## Deploy markovd (first time) on host
	@echo "==> Deploying markovd..."
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/05c-build-markovd.sh
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/12-deploy-markovd.sh
	@echo "✓ markovd deployed"

host-rebuild-markovd: ## Rebuild and redeploy markovd on host
	@echo "==> Building markovd image..."
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/05c-build-markovd.sh
	@echo "==> Restarting markovd..."
	bash deploy/scripts/apply-domain-manifests.sh deploy/k8s/15-markovd.yaml
	kubectl rollout restart deployment/markovd -n ai-pipeline
	kubectl rollout status deployment/markovd -n ai-pipeline --timeout=60s
	@echo "✓ markovd rebuilt and redeployed"

host-rebuild-markov: ## Build and import the Markov job image on host
	@echo "==> Building Markov job image..."
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/05d-build-markov.sh
	@echo "✓ Markov job image rebuilt and imported"

host-backup: ## Backup all service data on host
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/backup.sh

host-backup-full: ## Backup all data including workspace and context on host
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/backup.sh --include-workspace --include-context

host-restore: ## Restore from backup on host (set BACKUP=<path>)
	@if [ -z "$(BACKUP)" ]; then \
		echo "ERROR: Set BACKUP=<path> (e.g. make host-restore BACKUP=backups/2026-05-01_143028)"; \
		echo "Run 'make host-list-backups' to see available backups."; \
		exit 1; \
	fi
	bash deploy/scripts/restore.sh $(BACKUP)

host-list-backups: ## List available backups on host
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/list-backups.sh

host-clean-all: ## Wipe ALL data from every service (irreversible)
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/clean-all.sh

host-clean-all-yes: ## Wipe ALL data without confirmation prompt
	PROJECT_ROOT=$(HOST_PROJECT_ROOT) bash deploy/scripts/clean-all.sh --yes

host-delete-jobs: ## Delete all completed/failed jobs on host
	kubectl delete jobs -n ai-pipeline --all

host-clean-images: ## Remove all local docker images on host (frees space)
	docker system prune -af

host-reset: ## Delete namespace and reinstall on host (WARNING: destructive)
	@echo "WARNING: This will delete the ai-pipeline namespace and all resources!"
	@read -p "Are you sure? (yes/no): " confirm && [ "$$confirm" = "yes" ]
	kubectl delete namespace ai-pipeline || true
	sudo PROJECT_ROOT=$(HOST_PROJECT_ROOT) BREADBOARD_DOMAIN="$${BREADBOARD_DOMAIN}" BREADBOARD_SPLIT_DNS="$${BREADBOARD_SPLIT_DNS}" BREADBOARD_UPDATE_HOSTS="$${BREADBOARD_UPDATE_HOSTS}" FORCE_REBUILD="$${FORCE_REBUILD}" BREADBOARD_IMAGE_SOURCE="$${BREADBOARD_IMAGE_SOURCE}" bash deploy/scripts/deploy-all.sh

##@ Lima: Apple Silicon VM (vz + Rosetta)

LIMA_INSTANCE ?= breadboard
LIMA_CONFIG   ?= deploy/lima/breadboard-vm.yaml

export LIMA_INSTANCE LIMA_CONFIG

lima-up: ## Start Lima with only the repository mounted writable
	python3 scripts/lima.py up

lima-halt: ## Stop Lima
	python3 scripts/lima.py halt

lima-shell: ## Open the Lima guest shell
	python3 scripts/lima.py shell

lima-status: ## Show Lima status
	python3 scripts/lima.py status

lima-install-k3s: ## Install K3s in Lima
	python3 scripts/lima.py install-k3s

lima-deploy-all: ## Deploy inside Lima
	python3 scripts/lima.py deploy-all

lima-kubeconfig: ## Fetch kubeconfig atomically with mode 600
	python3 scripts/lima.py kubeconfig

lima-configure-dns: ## Explicitly configure Split DNS in Lima
	python3 scripts/lima.py configure-dns

lima-validate: ## Validate the Lima cluster
	python3 scripts/lima.py validate

lima-delete: ## Delete the VM after confirmation
	python3 scripts/lima.py delete

lima-stop: lima-halt ## Alias for lima-halt

##@ Local Development (no Vagrant)

test: ## Run Python tests locally
	uv run pytest tests/ -v

lint: ## Run linters locally
	uv run ruff check src/ scripts/
	uv run mypy src/

format: ## Format code locally
	uv run ruff format src/ scripts/

sync: ## Sync Python dependencies
	uv sync

install-gitleaks: ## Install gitleaks to ./bin
	@echo "==> Installing gitleaks to ./bin..."
	@mkdir -p bin
	@curl -sSL https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_linux_x64.tar.gz | tar xz -C bin/
	@chmod +x bin/gitleaks
	@echo "✓ gitleaks installed to ./bin/gitleaks"

security: ## Run security scans (gitleaks)
	@echo "==> Running gitleaks to detect secrets..."
	@if [ -x ./bin/gitleaks ]; then \
		./bin/gitleaks detect --verbose; \
	elif command -v gitleaks &> /dev/null; then \
		gitleaks detect --verbose; \
	else \
		echo "ERROR: gitleaks not found"; \
		echo "Run: make install-gitleaks"; \
		exit 1; \
	fi
	@echo "✓ No secrets detected"

##@ Demos

demo-reset: ## Full demo reset via Markov (jira + github repos + seed RFE)
	markov run var/demos/end-to-end/

vagrant-demo-reset: ## Full demo reset via Markov (vagrant)
	vagrant ssh -c "cd /vagrant && markov run var/demos/end-to-end/"

##@ Shortcuts (point to host-* targets; change to vagrant-* if using VM)

rebuild-dashboard: host-rebuild-dashboard ## Shortcut
rebuild-agent: host-rebuild-agent ## Shortcut
rebuild-markovd: host-rebuild-markovd ## Shortcut
rebuild-all: host-rebuild-all ## Shortcut
markov-kill: host-markov-kill ## Shortcut
status: host-status ## Shortcut
logs: host-logs-dashboard ## Shortcut
backup: host-backup ## Shortcut
backup-full: host-backup-full ## Shortcut
restore: host-restore ## Shortcut
list-backups: host-list-backups ## Shortcut
clean-all: host-clean-all ## Shortcut

# Explicit rebuild commands retain local builds and deploy their local tags.
host-rebuild-dashboard host-rebuild-fullsend-dashboard host-rebuild-jira host-rebuild-github host-rebuild-gitlab host-rebuild-ingress-proxy host-rebuild-relay host-rebuild-hooksink host-rebuild-all-with-emulators: export BREADBOARD_IMAGE_SOURCE = local
