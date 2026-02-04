# Usage: make release VERSION=0.1.0
#        make unrelease VERSION=0.1.0
#
# Project information is stored in PROJECT.yml
# Releases can only be performed from entries in CHANGELOG.yml:
#  For main branch:
#    must not have a dash in the version (bare X.Y.Z)
#    will result in docker latest tag if the version is highest non-prerelease
#    will result in a docker edge tag if it is the highest version overall
#  For other branches:
#    must have a dash-suffix in the version (X.Y.Z-description)
#    are marked as prerelease in github
#    must have a branch in the CHANGELOG.yml entry that matches the git branch
#    will result in a docker edge tag if it is the highest version overall

IMAGE=$(shell yq e .image PROJECT.yml)
SHORT_DESC=$(shell yq e .description PROJECT.yml)
PLATFORMS=$(shell yq e '.platforms | join(" ")' PROJECT.yml)

VERSIONS=$(shell yq e 'keys | .[]' CHANGELOG.yml \
                  | sed -e 's/^v//' | sort -t. -k1,1n -k2,2n -k3,3n)
PRERELEASE=$(shell echo $(VERSIONS) | tr ' ' '\n' | tail -n 1)
LATEST=$(shell echo $(VERSIONS) | tr ' ' '\n' | grep -vF '-' | tail -n 1)
EDGE=$(if $(filter $(LATEST)-%,$(PRERELEASE)),$(LATEST),$(PRERELEASE))

CLEAN=$(shell echo $(VERSION) | sed -e 's/^v//')
VER=$(if $(CLEAN),$(CLEAN),$(if $(filter main,$(GIT_BRANCH)),$(LATEST),$(EDGE)))
MAJOR=$(shell echo $(VER) | cut -d. -f1)
MINOR=$(shell echo $(VER) | cut -d. -f1-2)

GIT_BRANCH=$(shell git rev-parse --abbrev-ref HEAD)

DOCKER_UNRELEASE_TAGS=$(VER) $(if $(filter $(VER),$(EDGE)),edge) \
	$(if $(filter $(VER),$(LATEST)),latest $(MINOR) $(MAJOR))

OS=$(shell uname -s | tr '[:upper:]' '[:lower:]')
ARCH=$(shell uname -m | sed -e 's/aarch64/arm64/;s/x86_64/amd64/;s/i686/386/')
export DOCKER_PLATFORM=linux/$(ARCH)

.PHONY: build build-clean build-all test run info release unrelease
.PHONY: check_version check_git_status check_tools
.PHONY: github_release github_unrelease docker_release docker_unrelease
.PHONY: docker_release_edge docker_release_latest lint

build:
	docker buildx build --load -t $(IMAGE):build --progress plain .

build-clean:
	docker buildx build --load -t $(IMAGE):build --progress plain --no-cache .

build-all:
	docker buildx build -t $(IMAGE):build --progress plain --push \
	  --platform $(subst $(shell echo " "),$(shell echo ","),$(PLATFORMS)) .
	docker pull $(IMAGE):build

build-all-clean:
	docker buildx build -t $(IMAGE):build --progress plain --push --no-cache \
	  --platform $(subst $(shell echo " "),$(shell echo ","),$(PLATFORMS)) .
	docker pull $(IMAGE):build

test: build
	docker run --rm -v $(PWD)/app:/app/app -v $(PWD)/tests:/app/tests $(IMAGE):build pytest -v

lint: build
	docker run --rm -v $(PWD)/app:/app/app -v $(PWD)/tests:/app/tests $(IMAGE):build ruff check app tests

run:
	docker run --rm -e GOOGLE_MAPS_API_KEY=$${GOOGLE_MAPS_API_KEY} -p 8000:8000 $(IMAGE):build

info:
	@echo IMAGE: $(IMAGE)
	@echo SHORT_DESC: $(SHORT_DESC)
	@echo PLATFORMS: $(PLATFORMS)
	@echo VERSION: $(VER)
	@echo MINOR: $(MINOR)
	@echo MAJOR: $(MAJOR)
	@echo VERSIONS: $(VERSIONS)
	@echo PRERELEASE: $(PRERELEASE)
	@echo LATEST: $(LATEST)
	@echo EDGE: $(EDGE)
	@echo GIT_BRANCH: $(GIT_BRANCH)
	@echo OS: $(OS)
	@echo ARCH: $(ARCH)

check_version:
	@if ! echo '$(VERSIONS)' | tr ' ' '\n' | grep -qF '$(VER)'; then \
	  echo "Error: Must provide a version number as found in CHANGELOG.yml" >&2; \
	  exit 1; \
	fi
	@ver_branch="$$(yq e '.["v$(VER)"].branch // "main"' CHANGELOG.yml)"; \
	if [ "$$ver_branch" != "$(GIT_BRANCH)" ]; then \
	  echo "Error: CHANGELOG.yml branch $$ver_branch for v$(VER)" \
	       "mismatches current branch $(GIT_BRANCH)" >&2; \
	  exit 1; \
	fi
	@if [ "$$(yq e '.["v$(VER)"].description' CHANGELOG.yml)" = "" ]; then \
	  echo "Error: CHANGELOG.yml is missing description for v$(VER)" >&2; \
	  exit 1; \
	fi

check_tools:
	@docker pushrm 2>&1 | grep -q "is not a docker command" && { \
	  echo "Error: docker pushrm not found. Install the docker-pushrm plugin" >&2; \
	  echo "  https://github.com/christian-korneck/docker-pushrm" >&2; \
	  exit 1; \
	} || true
	@command -v hub-tool >/dev/null 2>&1 || { \
	  echo "Error: hub-tool not found. Install with: brew install hub-tool" >&2; \
	  exit 1; \
	}

check_git_status:
	@if [ "$$(git status --porcelain | wc -l)" -gt 0 ]; then \
	  echo "Git working copy is not up to date" >&2; \
	  exit 1; \
	fi
	@if ! git diff-index --quiet HEAD --; then \
	  echo "Git working tree is not clean" >&2; \
	  exit 1; \
	fi
	@ver_is_prerelease=no; \
	case "$(VER)" in \
	  *-*) ver_is_prerelease=yes ;; \
	esac; \
	if [ "$$ver_is_prerelease" = "yes" ] && [ "$(GIT_BRANCH)" = "main" ]; then \
	  echo "release must be on feature branch for prerelease" >&2; \
	  exit 1; \
	fi; \
	if [ "$$ver_is_prerelease" = "no" ] && [ "$(GIT_BRANCH)" != "main" ]; then \
	  echo "release must be on main branch for non-prerelease" >&2; \
	  exit 1; \
	fi
	@changelog_branch="$$(yq e '.["v$(VER)"].branch // "main"' CHANGELOG.yml)"; \
	if [ "$$changelog_branch" != "$(GIT_BRANCH)" ]; then \
	  echo "git branch $(GIT_BRANCH) does not match branch $$changelog_branch" \
	       "in CHANGELOG.yml for prerelease $(VER)" >&2; \
	  exit 1; \
	fi

github_unrelease:
	gh release delete -y v$(VER) || true
	git push --delete origin v$(VER) || true

github_release: check_version check_git_status
	gh release delete -y v$(VER) || true
	git push --delete origin v$(VER) || true
	gh release create --title v$(VER) --target $(GIT_BRANCH) \
	  --notes "$$(yq e '.["v$(VER)"].description' CHANGELOG.yml)" \
	  $(if $(filter main,$(GIT_BRANCH)),,--prerelease) \
	  v$(VER)

docker_release_edge:
	docker buildx imagetools create -t $(IMAGE):edge $(IMAGE):$(VER)

docker_release_latest: check_version check_tools
	docker buildx imagetools create -t $(IMAGE):latest $(IMAGE):$(VER)
	docker pushrm $(IMAGE) -s "$(SHORT_DESC)"
	docker buildx imagetools create -t $(IMAGE):latest $(IMAGE):$(VER)
	docker buildx imagetools create -t $(IMAGE):$(MINOR) $(IMAGE):$(VER)
	docker buildx imagetools create -t $(IMAGE):$(MAJOR) $(IMAGE):$(VER)

docker_release: check_version check_tools test build-all
	docker buildx imagetools create --tag $(IMAGE):$(VER) $(IMAGE):build
	@if [ "$(VER)" = "$(EDGE)" ]; then \
	  $(MAKE) docker_release_edge VERSION=$(VER); \
	fi
	@if [ "$(VER)" = "$(LATEST)" ]; then \
	  $(MAKE) docker_release_latest VERSION=$(VER); \
	fi

docker_unrelease: check_tools
	@for tag in $(DOCKER_UNRELEASE_TAGS); do \
	  [ -n "$$tag" ] || continue; \
	  yes | hub-tool tag rm $(IMAGE):$$tag || true; \
	done

release: github_release docker_release

unrelease: github_unrelease docker_unrelease
