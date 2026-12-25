#!/usr/bin/env bash
# Install an image release, start an existing installation, or upgrade it in place.
set -euo pipefail
fail() { printf '\n%s\n' "$*" >&2; exit 1; }
say() { printf '\n%s\n' "$*"; }
version=0.4.1
repository=${RAGDEV_REPOSITORY:-ghcr.io/gh-account77783/rag-developer-kit}
project=${RAGDEV_PROJECT:-ragdev}
monitoring=()
upgrade=
case "${1:-}" in
  --upgrade) upgrade=yes; shift; [ "$#" -ge 1 ] || fail "Name the installation directory."
             version=${2:-$version} ;;
  --monitoring) monitoring=(--monitoring); shift ;;
  -*) fail "Usage: bash setup.sh [--monitoring] [FOLDER] or bash setup.sh --upgrade FOLDER [VERSION]" ;;
esac
[[ "$project" =~ ^(ragdev|rdk)(-[a-z0-9][a-z0-9-]{0,39})?$ ]] || fail "Invalid Compose project."
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+(-rc[0-9]+)?$ || "$version" = latest ]] || fail "Invalid version."
folder=$(realpath -m "${1:-$HOME/ragdev}")
[ "$(uname -s)" = Linux ] || fail "Use Linux or Ubuntu under WSL."
case "$folder" in /mnt/*) fail "Choose a private Linux folder such as ~/ragdev." ;; esac
[ "$(id -u)" != 0 ] || fail "Run this as yourself, without sudo."
docker compose version >/dev/null || fail "Install Docker Compose first."
docker info >/dev/null 2>&1 || fail "Start Docker and check access to it."
python3 -c 'import tomllib' 2>/dev/null || fail "Python 3.11 or newer is needed."
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
here="$tmp/release"
mkdir "$here"

get_image() {
  if [ "${RAGDEV_OFFLINE:-0}" = 1 ]; then
    docker image inspect "$1" >/dev/null
  else
    docker pull "$1"
  fi
}

get_release() {
  local variant=
  if [ "$upgrade" ] && grep -Eq '^RAGDEV_REQUIREMENTS="local"$' "$folder/compose.env"; then
    variant=-local
  fi
  if [ "$version" = latest ]; then
    get_image "$repository:latest$variant"
    version=$(docker run --rm --name "$project-version-$$" --network none --entrypoint /opt/ragdev/bin/python \
      "$repository:latest$variant" -I -B -c 'import rag_developer_kit as r; print(r.__version__)')
    [[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail "Invalid latest version."
  fi
  app="$repository:$version$variant"
  get_image "$app"
  # Extract only the operator files shipped inside the wheel. No checkout or Docker build.
  docker run --name "$project-installer-$$" --rm --network none --entrypoint tar "$app" \
    -C /opt/ragdev/share/ragdev -cf - setup.sh tools config deploy | tar -C "$here" --no-same-owner -xf -
  actual=$(sed -n 's/^version=\([0-9.]*\)$/\1/p' "$here/setup.sh")
  [[ "$actual" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail "Invalid installer version."
  [ "${version%%-rc*}" = "$actual" ] || fail "Image and installer versions differ."
  keycloak="$repository:$version-keycloak"
  get_image "$keycloak"
}

if [ "$upgrade" ]; then
  if [ ! -x "$folder/ragdev" ] && [ -e "$folder/ragdev" ]; then fail "The ragdev path is occupied."; fi
  launcher="$folder/ragdev"
  if [ ! -x "$launcher" ] && [ -x "$folder/gm" ]; then fail "This is still 0.1. Upgrade it to 0.3.3 first, with the setup.sh of that release."; fi
  [ -x "$launcher" ] && [ -f "$folder/compose.env" ] || fail "Choose an existing installation."
  get_release
  python3 "$here/deploy/docker/operations.py" "$launcher" install-upgrade "$app" "$keycloak"
  say "Upgraded. Use $folder/ragdev to manage this installation."
  exit 0
fi

new=
if [ -x "$folder/ragdev" ]; then
  say "Starting the existing installation in $folder."
else
  if [ -x "$folder/gm" ]; then fail "This is still 0.1. Upgrade it to 0.3.3 first, with the setup.sh of that release."; fi
  [ ! -e "$folder" ] || fail "Choose a new directory or an existing installation."
  leftover=$(docker volume ls -q --filter "label=com.docker.compose.project=$project")
  [ -z "$leftover" ] || fail "This project has data. Use its existing settings directory."
  get_release
  new=yes
  cat <<'MENU'

Which AI models should answer questions?
  1) NVIDIA's hosted models. Needs a trial key from https://build.nvidia.com
  2) Amazon Bedrock. Needs a Bedrock key.
  3) A model on this computer, through Ollama. Free and private, and no key. Downloads about
     12 GB, needs 16 GB of memory, and is slow without an NVIDIA graphics card.
  4) Any other service that speaks the OpenAI API. Needs its address, model names and key.
  5) None, just to look around. No key; answers are copied sentences.
With 1, 2 and 4, passages from your documents are sent to that service.
MENU
  models=
  while [ -z "$models" ]; do
    read -rp "Choose 1 to 5: " choice
    case "$choice" in 1) models=nvidia ;; 2) models=bedrock ;; 3) models=ollama ;; 4) models=custom ;;
      5) models=diagnostic ;; *) echo "Choose a number from 1 to 5." ;; esac
  done
  more=()
  # Asks until the answer in $value is a whole number or empty.
  ask_number() {
    while read -rp "$1" value; do
      case "$value" in *[!0-9]*) echo "Give a whole number, or leave it empty." ;; *) return 0 ;; esac
    done
    return 1
  }
  if [ "$models" = custom ]; then
    read -rp "Address, such as https://api.openai.com/v1: " value; more+=(--base-url "$value")
    read -rp "Model that answers: " value; more+=(--answer-model "$value")
    read -rp "Embedding model, for searching (leave empty to run one on this computer): " value
    if [ -n "$value" ]; then
      more+=(--search-model "$value")
      read -rp "How many numbers its vectors hold, such as 1536: " value; more+=(--dimension "$value")
    fi
    ask_number "Requests a minute your account may make with the answering model (empty for no limit): "
    case "$value" in '') ;; 0) fail "Your account may not use this model. Choose another." ;;
      *) more+=(--limit "$value") ;; esac
  fi
  case " $models ${more[*]} " in *" ollama "*|*" custom "*)
    if [[ " ${more[*]} " != *" --search-model "* ]] && { [ -e /usr/lib/wsl/lib/libcuda.so.1 ] \
        || docker info 2>/dev/null | grep -q '^ *Runtimes:.*nvidia'; }; then more+=(--gpu); fi ;; esac
  case "$models" in nvidia|ollama|custom)
    echo
    echo "Connecting facts helps with questions that need more than one file. For that, the model reads"
    echo "every passage you upload, in the background: about one request for each. The model that answers"
    echo "does it; another model can be named later in a profile (deploy/docker/README.md)."
    read -rp "Connect facts across files? (y/N) " value
    case "$value" in [yY]*)
      more+=(--facts)
      if [ "$models" != ollama ]; then
        echo "Reading facts and answering share your service's limit of requests a minute."
        ask_number "How many of them may reading facts use (a number, or empty for a third of the limit): "
        [ -z "$value" ] || more+=(--facts-limit "$value")
      fi ;; esac ;; esac
  key=()
  case "$models" in nvidia|bedrock|custom)
    read -rsp "Paste your key and press Enter (it stays hidden): " value; echo
    file="$tmp/model-key"  # Readable only by you, and removed when this ends.
    printf '%s' "$value" > "$file"; unset value
    key=(--key-file "$file") ;; esac
  python3 "$here/tools/docker_configuration.py" --project "$project" --models "$models" "${key[@]}" "${more[@]}" "${monitoring[@]}" "$folder" >/dev/null
  python3 "$here/deploy/docker/operations.py" "$folder/ragdev" install "$app" "$keycloak"
fi

if grep -q '= download-models ' "$folder/ragdev" && [ ! -e "$folder/models/ollama/.complete" ]; then
  say "Downloading the models that run on this computer."
  "$folder/ragdev" download-models || fail "The download did not finish. Run ./setup.sh again to carry on."
fi

say "Starting. The first time, this downloads services for several minutes."
"$folder/ragdev" up -d --no-build
# A server that kept running reads changed settings only when it starts again, for example after
# "ragdev use" was broken off.
if [ ! "$new" ]; then
  started=$(docker inspect -f '{{.State.StartedAt}}' "$("$folder/ragdev" ps -q reader)" 2>/dev/null || true)
  if [ "$started" ] && [ -n "$(find "$folder/reader.toml" "$folder/reader.env" -newermt "$started")" ]; then
    say "The settings changed since the server started, so it starts again."
    "$folder/ragdev" restart reader worker
  fi
fi
address=$(sed -n 's/^RAGDEV_READER_URL="\(.*\)"$/\1/p' "$folder/compose.env")
for _ in $(seq 120); do
  if [ "$(curl -s -o /dev/null -w '%{http_code}' "$address/" || true)" = 200 ]; then ready=yes; break; fi
  sleep 5
done
[ "${ready:-}" ] || fail "RAG Developer Kit did not start within ten minutes. See why: $folder/ragdev logs --tail 50"

if [ "$new" ]; then
  read -rp $'\nYour email address, for signing in: ' email
  say "Your account:"
  "$folder/ragdev" admin accounts create "$email" --admin </dev/null \
    || say "No account was made. Try again: $folder/ragdev admin accounts create YOUR-EMAIL --admin"
fi

if [ -f "$folder/grafana-password" ]; then
  say "Charts: http://localhost:3000, user admin, password in $folder/grafana-password"
fi

# Prints what each failed model was for, and leaves those jobs in $failed.
check_models() {
  local said
  failed= checked=
  if checked=$("$folder/ragdev" admin models </dev/null \
      2> >(grep --line-buffered '^Checking' >&2)); then return 0; fi
  said=$(printf '%s' "$checked" | python3 -c 'import json, sys
jobs = {"answers": "writing answers", "search": "searching", "ranking": "ranking results", "facts": "connecting facts",
        "checks": "checking answers"}
bad = [item for item in json.load(sys.stdin) if not item["works"]]
print(" ".join(item["use"] for item in bad))
for item in bad:
    print("- {} ({}): {}".format(jobs.get(item["use"], item["use"]), item["model"], item["problem"]))' 2>/dev/null) \
    || said=$'other\n'"- The check itself did not finish. See: $folder/ragdev logs --tail 50 reader"
  failed=${said%%$'\n'*}
  printf '%s\n' "${said#*$'\n'}"
  return 1
}

# One list to keep: what runs, what was left out and how to turn that on.
summary() {
  python3 - "$folder" "${email:-}" "$1" 3<<<"$checked" <<'SUMMARY'
import json, os, sys, tomllib
folder, email, ranking = sys.argv[1:]
settings = tomllib.load(open(f"{folder}/reader.toml", "rb"))
settings = settings.get("ragdev", settings)
try:
    models = {item["use"]: item for item in json.load(os.fdopen(3))}
except ValueError:
    models = {}
def line(name, text):
    print(f"  {name:<10}{text}")
if email:
    line("Sign in", f"{email}, with the password shown above. You choose your own the first time.")
    line("", f"Forgotten: {folder}/ragdev admin accounts reset-password {email}")
if os.path.exists(f"{folder}/grafana-password"):
    line("Charts", f"http://localhost:3000, user admin, password in {folder}/grafana-password")
for use, name in (("answers", "Answers"), ("search", "Search"), ("ranking", "Ranking"), ("facts", "Facts"), ("checks", "Checks")):
    if use in models:
        line(name, f"{models[use]['model']}, {models[use].get('where', '')}".rstrip(", "))
restart = f"then: {folder}/ragdev restart reader worker"
if models and "ranking" not in models:
    if ranking not in ("", "none"):
        line("Ranking", f'off. To turn it on: reranker_provider = "{ranking}" in {folder}/reader.toml,')
        line("", restart)
    else:
        line("Ranking", "off. It is optional: https://github.com/gh-account77783/rag-developer-kit/blob/master/documentation/models.md")
if "answers" in models and "facts" not in models:
    if settings.get("answer_provider") == "ollama":
        line("Facts", f'off. To connect facts across files: facts_provider = "ollama" in {folder}/reader.toml,')
    else:
        line("Facts", f"off. To connect facts across files: facts_base_url and facts_model in {folder}/reader.toml,")
        line("", f"RAGDEV_FACTS_API_KEY in {folder}/reader.env,")
    line("", restart)
SUMMARY
}

if [ "$new" ]; then
  ranking=$(sed -n 's/^reranker_provider = "\(.*\)"$/\1/p' "$folder/reader.toml")
  say "Checking the models."
  if ! check_models; then
    choices=()  # Offered now, because the search model cannot be changed once a file was added.
    # If answers fail as well, it is rather the key or the whole provider.
    if [[ " $failed " == *" search "* && " $failed " != *" answers "* ]] && ! grep -q '^embedding_provider = "ollama"' "$folder/reader.toml"; then
      echo
      echo "Without searching, no file can be added. A free model on this computer can do it from now on. It"
      echo "takes about 11 GB of disk and 2 GB of memory. Your provider still writes the answers."
      read -rp "Search on this computer? (y/N) " value || value=
      case "$value" in [yY]*) choices+=(search-here) ;; esac
    fi
    if [[ " $failed " == *" ranking "* && " $failed " != *" answers "* ]]; then
      echo
      echo "Ranking puts the best passages first. Without it, answers can miss a detail more often. You can"
      echo "turn it on again at any time: write reranker_provider = \"$ranking\" in reader.toml and restart."
      read -rp "Go without ranking for now? (y/N) " value || value=
      case "$value" in [yY]*) choices+=(no-ranking) ;; esac
    fi
    if [ "${#choices[@]}" -gt 0 ] && "$folder/ragdev" use "${choices[@]}" </dev/null; then
      say "Checking the models again."
      check_models || true
    fi
  fi
  if [ "$failed" ]; then
    fail "RAG Developer Kit is running at $address, but it is NOT READY: a model did not work.
If the provider is having trouble, try the check again later:
  $folder/ragdev admin models
Before you add a file, searching can move to this computer:
  $folder/ragdev use search-here
Otherwise correct reader.toml or reader.env in $folder, then run:
  $folder/ragdev restart reader worker && $folder/ragdev admin models
Until a file has been added, you can also change the embedding model there.
Stop it with $folder/ragdev down."
  fi
  say "RAG Developer Kit is ready: $address"
  summary "$ranking" || true  # Only the list would be lost.
else
  say "RAG Developer Kit is running: $address
Check its models with $folder/ragdev admin models"
fi
echo "Stop it with $folder/ragdev down; your documents stay. Start it again with ./setup.sh${1:+ $folder}"
