#!/bin/bash
# Install sdk-reviewer hook

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
GUARDIAN_HOME="$HOME/.claude-guardian"
VENV_DIR="$SCRIPT_DIR/.venv"

echo "=== Installing SDK Reviewer ==="

# Create guardian directory if needed
mkdir -p "$GUARDIAN_HOME"

# Create virtualenv if needed
if [ ! -d "$VENV_DIR" ]; then
    echo "Creating virtualenv..."
    python3 -m venv "$VENV_DIR"
fi

# Install package
echo "Installing package..."
source "$VENV_DIR/bin/activate"
pip install -e "$SCRIPT_DIR" --quiet

# Copy config if not exists
CONFIG_FILE="$GUARDIAN_HOME/reviewer-config.json"
if [ ! -f "$CONFIG_FILE" ]; then
    echo "Creating config file..."
    cp "$SCRIPT_DIR/config.example.json" "$CONFIG_FILE"
    echo "Edit $CONFIG_FILE to configure your proxy settings"
fi

# Show hook configuration
echo ""
echo "=== Installation Complete ==="
echo ""
echo "Add this to your ~/.claude/settings.json hooks.PreToolUse:"
echo ""
echo '  {'
echo '    "matcher": "Bash",'
echo '    "hooks": ['
echo '      {'
echo '        "type": "command",'
echo "        \"command\": \"$VENV_DIR/bin/python $SCRIPT_DIR/hook.py\","
echo '        "timeout": 120'
echo '      }'
echo '    ]'
echo '  }'
echo ""
echo "Config file: $CONFIG_FILE"
echo "Log file: $GUARDIAN_HOME/sdk-reviewer.log"
