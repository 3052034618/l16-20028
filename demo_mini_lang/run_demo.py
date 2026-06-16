#!/usr/bin/env python3
import subprocess
import sys
import os

script_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(script_dir)
tokenizer = os.path.join(parent_dir, "tokenizer.py")
python = sys.executable

def fail(message):
    print()
    print("=" * 60)
    print(f"  DEMO FAILED - {message}")
    print("=" * 60)
    sys.exit(1)

def check_file(path, description):
    if not os.path.exists(path):
        fail(f"Missing {description}: {path}")
    print(f"  [OK] Found {description}")

def run_step(title, cmd, description, expect_fail=False, show_output=False):
    print()
    print("=" * 60)
    print(f"  {title}")
    print("=" * 60)
    print(f"  Command: {description}")
    print()

    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"

    stdout_opt = None if show_output else subprocess.DEVNULL
    stderr_opt = subprocess.STDOUT if show_output else subprocess.PIPE

    result = subprocess.run(cmd, shell=True, cwd=parent_dir, env=env,
                            stdout=stdout_opt, stderr=stderr_opt)

    if expect_fail:
        if result.returncode == 0:
            fail("Expected failure but got success")
        else:
            if not show_output and result.stderr:
                try:
                    err_lines = result.stderr.decode("utf-8", errors="replace").strip().split("\n")
                    for line in err_lines[:8]:
                        print(f"    {line}")
                except Exception:
                    pass
            print(f"  [OK] Expected error reported correctly (exit code {result.returncode})")
    else:
        if result.returncode != 0:
            if result.stderr:
                try:
                    err_detail = result.stderr.decode("utf-8", errors="replace").strip()
                    fail(f"Command failed with exit code {result.returncode}:\n{err_detail}")
                except Exception:
                    fail(f"Command failed with exit code {result.returncode}")
            else:
                fail(f"Command failed with exit code {result.returncode}")
        else:
            print(f"  [OK] Completed successfully")

def main():
    print()
    print("=" * 60)
    print("  MiniLang Tokenizer Demo")
    print("  =======================")
    print()
    print("  Checking all required files...")
    print()

    check_file(tokenizer, "tokenizer.py")
    check_file(os.path.join(script_dir, "rules.json"), "rules.json")
    check_file(os.path.join(script_dir, "rules.yaml"), "rules.yaml")
    check_file(os.path.join(script_dir, "rules.toml"), "rules.toml")
    check_file(os.path.join(script_dir, "source.mini"), "source.mini (normal source)")
    check_file(os.path.join(script_dir, "errors.mini"), "errors.mini (error source)")

    print()
    print("  All files OK. Starting demo...")
    print()
    print("  Note: Press Enter to continue after each step, or Ctrl+C to stop.")

    rules_json = os.path.join(script_dir, "rules.json")
    rules_yaml = os.path.join(script_dir, "rules.yaml")
    rules_toml = os.path.join(script_dir, "rules.toml")
    source = os.path.join(script_dir, "source.mini")
    errors = os.path.join(script_dir, "errors.mini")
    html_out = os.path.join(script_dir, "highlight.html")

    cmd = lambda extra: f'"{python}" "{tokenizer}" {extra}'

    run_step("Step 1/10: Tokenize with JSON rules (table output)",
        cmd(f'-r "{rules_json}" -s "{source}"'),
        'python tokenizer.py -r rules.json -s source.mini')

    run_step("Step 2/10: Tokenize with YAML rules (table output)",
        cmd(f'-r "{rules_yaml}" -s "{source}"'),
        'python tokenizer.py -r rules.yaml -s source.mini')

    run_step("Step 3/10: Tokenize with TOML rules (table output)",
        cmd(f'-r "{rules_toml}" -s "{source}"'),
        'python tokenizer.py -r rules.toml -s source.mini')

    run_step("Step 4/10: Show skipped tokens (whitespace & comments)",
        cmd(f'-r "{rules_json}" -s "{source}" --show-skipped'),
        'python tokenizer.py -r rules.json -s source.mini --show-skipped')

    run_step("Step 5/10: ANSI colored terminal output",
        cmd(f'-r "{rules_json}" -s "{source}" --output ansi'),
        'python tokenizer.py -r rules.json -s source.mini --output ansi',
        show_output=True)

    run_step("Step 6/10: Generate HTML syntax highlighting",
        cmd(f'-r "{rules_json}" -s "{source}" --output html -o "{html_out}"'),
        f'python tokenizer.py -r rules.json -s source.mini --output html -o highlight.html')
    if os.path.exists(html_out):
        size_kb = os.path.getsize(html_out) / 1024
        print(f"  HTML file size: {size_kb:.1f} KB")

    run_step("Step 7/10: LSP semantic tokens (JSON output for editors)",
        cmd(f'-r "{rules_json}" -s "{source}" --output lsp'),
        'python tokenizer.py -r rules.json -s source.mini --output lsp')

    run_step("Step 8/10: LSP delta-encoded tokens (VS Code format)",
        cmd(f'-r "{rules_json}" -s "{source}" --output lsp-delta'),
        'python tokenizer.py -r rules.json -s source.mini --output lsp-delta')

    run_step("Step 9/10: Debug mode - rule matching details",
        cmd(f'-r "{rules_json}" -s "{source}" --debug'),
        'python tokenizer.py -r rules.json -s source.mini --debug',
        show_output=True)

    run_step("Step 10/10: Error reporting - illegal characters & unclosed tokens",
        cmd(f'-r "{rules_json}" -s "{errors}"'),
        'python tokenizer.py -r rules.json -s errors.mini',
        expect_fail=True,
        show_output=True)

    print()
    print("=" * 60)
    print("  DEMO COMPLETE!")
    print("=" * 60)
    if os.path.exists(html_out):
        print(f"  HTML output: {html_out}")
    print()
    print("  CLI reference:")
    print("    python tokenizer.py -r rules.json -s source.mini")
    print("    python tokenizer.py -r rules.json -s source.mini --output ansi")
    print("    python tokenizer.py -r rules.json -s source.mini --output html -o out.html")
    print("    python tokenizer.py -r rules.json -s source.mini --output lsp")
    print("    python tokenizer.py -r rules.json -s source.mini --debug")
    print("    python tokenizer.py -r rules.json -s source.mini --show-skipped")
    print()

if __name__ == "__main__":
    main()
