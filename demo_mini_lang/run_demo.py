#!/usr/bin/env python3
import subprocess
import sys
import os

script_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(script_dir)
tokenizer = os.path.join(parent_dir, "tokenizer.py")
python = sys.executable

def run_step(title, cmd):
    print()
    print("=" * 60)
    print(f"  {title}")
    print("=" * 60)
    print()
    result = subprocess.run(cmd, shell=True, capture_output=False, cwd=parent_dir)
    print()

def main():
    print()
    print("  MiniLang Tokenizer Demo")
    print("  =======================")
    print()

    rules_json = os.path.join(script_dir, "rules.json")
    rules_yaml = os.path.join(script_dir, "rules.yaml")
    rules_toml = os.path.join(script_dir, "rules.toml")
    source = os.path.join(script_dir, "source.mini")
    errors = os.path.join(script_dir, "errors.mini")
    html_out = os.path.join(script_dir, "highlight.html")

    run_step("1. Tokenize with JSON rules (table output)",
        f'"{python}" "{tokenizer}" -r "{rules_json}" -s "{source}"')

    run_step("2. Tokenize with YAML rules (table output)",
        f'"{python}" "{tokenizer}" -r "{rules_yaml}" -s "{source}"')

    run_step("3. Tokenize with TOML rules (table output)",
        f'"{python}" "{tokenizer}" -r "{rules_toml}" -s "{source}"')

    run_step("4. Show skipped tokens (whitespace & comments)",
        f'"{python}" "{tokenizer}" -r "{rules_json}" -s "{source}" --show-skipped')

    run_step("5. ANSI colored terminal output",
        f'"{python}" "{tokenizer}" -r "{rules_json}" -s "{source}" --output ansi')

    run_step("6. HTML syntax highlighting",
        f'"{python}" "{tokenizer}" -r "{rules_json}" -s "{source}" --output html -o "{html_out}"')

    run_step("7. LSP semantic tokens (JSON)",
        f'"{python}" "{tokenizer}" -r "{rules_json}" -s "{source}" --output lsp')

    run_step("8. LSP delta-encoded tokens",
        f'"{python}" "{tokenizer}" -r "{rules_json}" -s "{source}" --output lsp-delta')

    run_step("9. Debug mode - rule matching details",
        f'"{python}" "{tokenizer}" -r "{rules_json}" -s "{source}" --debug')

    run_step("10. Error reporting - illegal characters & unclosed tokens",
        f'"{python}" "{tokenizer}" -r "{rules_json}" -s "{errors}"')

    print()
    print("=" * 60)
    print("  Demo complete!")
    if os.path.exists(html_out):
        print(f"  HTML output: {html_out}")
    print("=" * 60)
    print()

if __name__ == "__main__":
    main()
