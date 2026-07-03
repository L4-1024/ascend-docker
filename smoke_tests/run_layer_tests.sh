#!/usr/bin/env bash
# Unified in-container smoke test runner.
# Discovers and runs per-layer test scripts from /opt/smoke-tests/.
#
# Usage:
#   ascend-layer-tests              # run all layers in order
#   ascend-layer-tests 5 9          # run only layers 5 and 9
#   ascend-layer-tests --list       # list available layers
set -euo pipefail

TESTS_ROOT="${ASCEND_TESTS_ROOT:-/opt/smoke-tests}"
failed_layers=()
passed_layers=()
skipped_layers=()

usage() {
    cat <<'EOF'
Usage: ascend-layer-tests [OPTIONS] [LAYER_NUMBERS...]

Options:
  --list          List available layer test directories
  --verbose, -v   Show full script output
  --help, -h      Show this help

If no layer numbers are given, all available layers are tested in order.
EOF
}

verbose=0
layers=()

while [ "$#" -gt 0 ]; do
    case "$1" in
        --list)
            if [ -d "$TESTS_ROOT" ]; then
                echo "Available layer tests in ${TESTS_ROOT}:"
                for d in "$TESTS_ROOT"/*/; do
                    [ -d "$d" ] || continue
                    name="$(basename "$d")"
                    count="$(find "$d" -name '*.sh' -type f | wc -l)"
                    echo "  ${name} (${count} test scripts)"
                done
            else
                echo "No tests directory found at ${TESTS_ROOT}" >&2
                exit 1
            fi
            exit 0
            ;;
        --verbose|-v)
            verbose=1
            shift
            ;;
        --help|-h)
            usage
            exit 0
            ;;
        [0-9]*)
            layers+=("$1")
            shift
            ;;
        *)
            echo "Unknown option: $1" >&2
            usage
            exit 2
            ;;
    esac
done

if [ ! -d "$TESTS_ROOT" ]; then
    echo "❌ Test directory not found: ${TESTS_ROOT}" >&2
    echo "   Test scripts are copied during Docker build." >&2
    exit 1
fi

# Discover layers to test
if [ ${#layers[@]} -eq 0 ]; then
    for d in "$TESTS_ROOT"/*/; do
        [ -d "$d" ] || continue
        layers+=("$(basename "$d")")
    done
fi

if [ ${#layers[@]} -eq 0 ]; then
    echo "⚠️  No layer test directories found in ${TESTS_ROOT}" >&2
    exit 0
fi

echo "========================================"
echo "  Ascend Layer Smoke Tests"
echo "========================================"
echo ""

for layer in "${layers[@]}"; do
    layer_dir="${TESTS_ROOT}/${layer}"
    if [ ! -d "$layer_dir" ]; then
        echo "⚠️  Layer ${layer}: no test directory, skipping"
        skipped_layers+=("$layer")
        continue
    fi

    echo "----------------------------------------"
    echo "▶ Layer ${layer}"
    echo "----------------------------------------"

    layer_failed=0
    for script in "$layer_dir"/*.sh; do
        [ -f "$script" ] || continue
        script_name="$(basename "$script")"
        echo "  Running ${script_name}..."

        if [ "$verbose" -eq 1 ]; then
            if bash "$script"; then
                echo "  ✅ ${script_name} passed"
            else
                echo "  ❌ ${script_name} failed"
                layer_failed=1
            fi
        else
            output="$(bash "$script" 2>&1)" && rc=0 || rc=$?
            if [ "$rc" -eq 0 ]; then
                echo "  ✅ ${script_name} passed"
                # Show key output lines
                echo "$output" | grep -E '✅|OK' | head -10 | sed 's/^/    /'
            else
                echo "  ❌ ${script_name} failed (exit ${rc})"
                echo "$output" | tail -20 | sed 's/^/    /'
                layer_failed=1
            fi
        fi
    done

    if [ "$layer_failed" -eq 0 ]; then
        passed_layers+=("$layer")
        echo "  ✅ Layer ${layer}: ALL PASSED"
    else
        failed_layers+=("$layer")
        echo "  ❌ Layer ${layer}: FAILED"
    fi
    echo ""
done

echo "========================================"
echo "  Summary"
echo "========================================"
echo "  Passed:  ${#passed_layers[@]} (${passed_layers[*]:-none})"
echo "  Failed:  ${#failed_layers[@]} (${failed_layers[*]:-none})"
echo "  Skipped: ${#skipped_layers[@]} (${skipped_layers[*]:-none})"
echo ""

if [ ${#failed_layers[@]} -gt 0 ]; then
    echo "❌ OVERALL: FAIL"
    exit 1
else
    echo "✅ OVERALL: PASS"
    exit 0
fi
