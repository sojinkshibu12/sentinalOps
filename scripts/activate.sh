# Source from Bash to select the project toolchain in this shell.
if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    echo 'Use source scripts/activate.sh' >&2
    exit 1
fi

_sentinelops_activate() {
    local root jdk node_version node_home
    root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd) || return 1
    jdk="/usr/lib/jvm/java-21-openjdk-$(dpkg --print-architecture)"
    if [[ ! -x $jdk/bin/javac ]]; then
        jdk="$HOME/.local/share/sentinelops/jdk-21"
    fi
    node_version=$(<"$root/.nvmrc")
    node_home="${NVM_DIR:-$HOME/.nvm}/versions/node/v$node_version"
    if [[ ! -x $node_home/bin/node ]]; then
        node_home="$HOME/.local/share/sentinelops/node-v$node_version"
    fi
    if [[ ! -x $jdk/bin/javac || ! -f $root/.venv/bin/activate ]]; then
        echo 'Missing JDK 21 or virtual environment. See docs/development.md.' >&2
        return 1
    fi
    if [[ ! -x $node_home/bin/node && $(node -v 2>/dev/null) != "v$node_version" ]]; then
        echo "Install Node $node_version using nvm or the Ubuntu setup script." >&2
        return 1
    fi
    export JAVA_HOME="$jdk"
    source "$root/.venv/bin/activate" || return 1
    export PATH="$HOME/.local/share/sentinelops/bin:$JAVA_HOME/bin:$node_home/bin:$HOME/.local/bin:$PATH"
}
_sentinelops_activate || { unset -f _sentinelops_activate; return 1; }
unset -f _sentinelops_activate
