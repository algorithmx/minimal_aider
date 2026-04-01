#!/bin/bash
#
# diff_compare.sh
# Compares the minimal set files with their originals in the aider source tree
# to verify they are identical copies.
#
# Usage: ./diff_compare.sh

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
AIDER_ROOT="$(dirname "$SCRIPT_DIR")"

echo "========================================="
echo "Comparing minimal set files with originals"
echo "========================================="
echo ""

# List of files to compare (relative to minimal_set dir)
declare -A FILES=(
    ["base_coder.py"]="aider/coders/base_coder.py"
    ["llm.py"]="aider/llm.py"
    ["models.py"]="aider/models.py"
    ["sendchat.py"]="aider/sendchat.py"
    ["main.py"]="aider/main.py"
    ["args.py"]="aider/args.py"
    ["base_prompts.py"]="aider/coders/base_prompts.py"
    ["aider/mcp/__init__.py"]="aider/mcp/__init__.py"
    ["aider/mcp/server.py"]="aider/mcp/server.py"
)

all_identical=true

for minimal_rel in "${!FILES[@]}"; do
    original_rel="${FILES[$minimal_rel]}"
    minimal_file="$SCRIPT_DIR/$minimal_rel"
    original_file="$AIDER_ROOT/$original_rel"

    echo "Comparing: $minimal_rel"
    echo "  Minimal: $minimal_file"
    echo "  Original: $original_file"

    if [ ! -f "$minimal_file" ]; then
        echo "  ❌ ERROR: Minimal file not found!"
        all_identical=false
        echo ""
        continue
    fi

    if [ ! -f "$original_file" ]; then
        echo "  ❌ ERROR: Original file not found!"
        all_identical=false
        echo ""
        continue
    fi

    # Compare files
    if diff -q "$minimal_file" "$original_file" > /dev/null 2>&1; then
        echo "  ✅ Files are identical"
    else
        echo "  ❌ Files differ!"
        echo ""
        echo "  Differences:"
        diff -u "$minimal_file" "$original_file" | head -50
        all_identical=false
    fi
    echo ""
done

echo "========================================="
if [ "$all_identical" = true ]; then
    echo "✅ All files are identical to originals"
    exit 0
else
    echo "❌ Some files differ from originals"
    exit 1
fi
