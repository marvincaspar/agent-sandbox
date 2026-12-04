# Shared by the Pi and OpenCode launchers. Populates git_flags.
function configure_git() {
    local forward_agent="${1:-false}"
    local git_name git_email entry count=0
    local git_config=()
    git_name="$(git config --get user.name || true)"
    git_email="$(git config --get user.email || true)"
    [[ -z "${git_name}" ]] || git_config+=("user.name=${git_name}")
    [[ -z "${git_email}" ]] || git_config+=("user.email=${git_email}")

    if [[ "$(git config --type=bool --get commit.gpgsign || true)" == true ]]; then
        configure_git_signing
    elif [[ "${forward_agent}" == true && -n "${SSH_AUTH_SOCK:-}" ]]; then
        configure_ssh_agent
    fi

    for entry in "${git_config[@]+"${git_config[@]}"}"; do
        git_flags+=(--env "GIT_CONFIG_KEY_${count}=${entry%%=*}"
                    --env "GIT_CONFIG_VALUE_${count}=${entry#*=}")
        count=$((count + 1))
    done
    if [[ "${count}" -gt 0 ]]; then
        git_flags+=(--env "GIT_CONFIG_COUNT=${count}")
    fi
}

function configure_ssh_agent() {
    if [[ -z "${SSH_AUTH_SOCK:-}" || ! -S "${SSH_AUTH_SOCK}" ]]; then
        echo "Error: SSH_AUTH_SOCK must point to a running host SSH agent" >&2
        return 1
    fi
    local agent_socket agent_gid
    case "$(uname -s)" in
        Darwin) agent_socket="/run/host-services/ssh-auth.sock"; agent_gid=0 ;;
        Linux) agent_socket="${SSH_AUTH_SOCK}"; agent_gid="$(stat -Lc '%g' "${agent_socket}")" ;;
        *) echo "Error: SSH agent forwarding is supported on macOS Docker Desktop and Linux" >&2; return 1 ;;
    esac
    if [[ "${agent_socket}" == *,* ]]; then
        echo "Error: SSH_AUTH_SOCK must not contain mount delimiters" >&2
        return 1
    fi
    git_flags+=(
        --mount "type=bind,source=${agent_socket},target=/run/ssh-agent"
        --group-add "${agent_gid}"
        --env SSH_AUTH_SOCK=/run/ssh-agent
    )
}

function configure_git_signing() {
    if [[ "$(git config --get gpg.format || true)" != ssh ]]; then
        echo "Error: the sandbox supports SSH signing only; set gpg.format=ssh on the host" >&2
        return 1
    fi

    local signing_key key_type
    signing_key="$(git config --path --get user.signingkey || true)"
    if [[ "${signing_key}" != /* || ! -f "${signing_key}" || "${signing_key}" == *,* ]]; then
        echo "Error: user.signingkey must name an existing public signing key without mount delimiters" >&2
        return 1
    fi
    read -r key_type _ < "${signing_key}" || true
    case "${key_type}" in
        ssh-*|ecdsa-sha2-*|sk-*) ;;
        *) echo "Error: user.signingkey must be a public signing key; private keys are never mounted" >&2; return 1 ;;
    esac
    if [[ -z "${git_name}" || -z "${git_email}" ]]; then
        echo "Error: SSH signing requires user.name and user.email on the host" >&2
        return 1
    fi
    configure_ssh_agent
    git_flags+=(
        --mount "type=bind,source=${signing_key},target=/run/git-signing-key.pub,readonly"
    )
    git_config+=(gpg.format=ssh user.signingkey=/run/git-signing-key.pub commit.gpgsign=true)
}
