from tokenizer import (
    LexerGenerator, Tokenizer, Token, LexError,
    create_lexer_from_rules_file, tokenize_file, format_lex_error
)
import sys
import os
import io

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')


def create_advanced_lexer():
    gen = LexerGenerator()
    gen.load_rules_from_file('rules_advanced.json')
    return gen.generate()


def print_separator(title: str):
    print("\n" + "=" * 80)
    print(f"  {title}")
    print("=" * 80)


def test_normal_tokenization():
    print_separator("Test 1: Normal Tokenization (Complex Example)")

    lexer = create_advanced_lexer()

    with open('example_complex.calc', 'r', encoding='utf-8') as f:
        source = f.read()

    print(f"Source file: example_complex.calc")
    print(f"Source length: {len(source)} characters\n")

    tokens = lexer.tokenize(source, show_skipped=False)
    lexer.print_tokens(tokens)

    print(f"\nSummary: {len(tokens)} non-skipped tokens")

    print("\n--- Keyword vs Identifier Resolution ---")
    keyword_tokens = [t for t in tokens if t.type.startswith('KW_')]
    print(f"Keywords found: {len(keyword_tokens)}")
    for t in keyword_tokens[:10]:
        print(f"  {t.type}: {repr(t.value)} at {t.start.line}:{t.start.column}")

    print("\n--- Different Number Bases ---")
    number_tokens = [t for t in tokens if t.type.startswith('NUMBER_')]
    print(f"Numbers found: {len(number_tokens)}")
    for t in number_tokens:
        print(f"  {t.type}: {repr(t.value)} at {t.start.line}:{t.start.column}")

    print("\n--- Complex Operators ---")
    op_tokens = [t for t in tokens if t.type.startswith('OP_') and len(t.value) > 1]
    print(f"Complex operators found: {len(op_tokens)}")
    for t in op_tokens[:15]:
        print(f"  {t.type}: {repr(t.value)} at {t.start.line}:{t.start.column}")


def test_show_skipped():
    print_separator("Test 2: Show Skipped Tokens")

    lexer = create_advanced_lexer()

    test_code = """// Single line comment
/* Multi
   line
   comment */
x = 42;  // trailing comment
"""

    print("Test code:")
    for i, line in enumerate(test_code.split('\n'), 1):
        print(f"  {i:2d}: {line}")

    print("\nTokens (including skipped):")
    tokens = lexer.tokenize(test_code, show_skipped=True)
    lexer.print_tokens(tokens)


def test_streaming_with_small_chunks():
    print_separator("Test 3: Streaming with Very Small Chunks (10 bytes)")
    print("Testing that long comments/strings are NOT incorrectly split")

    lexer = create_advanced_lexer()

    # Create a test with very long comment and string
    long_comment = "/* " + "This is a very long comment " * 20 + " */"
    long_string = '"' + "This is a very long string " * 20 + '"'
    test_code = f"""
{long_comment}
var x = {long_string};
var y = 42;
"""

    print(f"\nTest code includes:")
    print(f"  - Comment length: {len(long_comment)} chars")
    print(f"  - String length: {len(long_string)} chars")

    def stream_gen():
        for i in range(0, len(test_code), 10):
            chunk = test_code[i:i + 10]
            yield chunk

    print("\nTokens from streaming (chunk size = 10 bytes):")
    tokens = list(lexer.tokenize_stream(stream_gen(), show_skipped=False))

    comment_tokens = [t for t in tokens if 'comment' in t.value.lower() or t.skip]
    string_tokens = [t for t in tokens if t.type == 'STRING']

    print(f"\nResults:")
    print(f"  Total tokens: {len(tokens)}")
    print(f"  String tokens: {len(string_tokens)}")
    for t in string_tokens:
        preview = t.value[:40] + "..." if len(t.value) > 40 else t.value
        print(f"    {t.type}: {repr(preview)} at {t.start.line}:{t.start.column} (length={len(t.value)})")

    # Verify no incorrect splits
    div_tokens = [t for t in tokens if t.type == 'OP_DIV']
    mult_tokens = [t for t in tokens if t.type == 'OP_MULT']
    print(f"\n  Individual OP_DIV tokens: {len(div_tokens)} (should be 0, comment was split)")
    print(f"  Individual OP_MULT tokens: {len(mult_tokens)} (should be 0, comment was split)")

    if len(div_tokens) == 0 and len(mult_tokens) == 0:
        print("  ✓ SUCCESS: Comment/string correctly handled as single unit!")
    else:
        print("  ✗ FAILURE: Comment/string was incorrectly split!")


def test_illegal_character():
    print_separator("Test 4: Illegal Character Error")

    lexer = create_advanced_lexer()

    with open('test_illegal_char.calc', 'r', encoding='utf-8') as f:
        source = f.read()

    print("Source file: test_illegal_char.calc")
    print("Error expected at '$' character\n")

    try:
        tokens = lexer.tokenize(source)
        print("ERROR: Should have raised LexError!")
    except LexError as e:
        print("Caught expected error:")
        print(format_lex_error(e, source))


def test_unclosed_string():
    print_separator("Test 5: Unclosed String Error")

    lexer = create_advanced_lexer()

    with open('test_unclosed_string.calc', 'r', encoding='utf-8') as f:
        source = f.read()

    print("Source file: test_unclosed_string.calc")
    print("Error expected for unclosed string literal\n")

    try:
        tokens = list(lexer.tokenize_stream(iter([source[i:i+50] for i in range(0, len(source), 50)])))
        raise AssertionError("ERROR: Should have raised LexError for unclosed string!")
    except LexError as e:
        print("Caught expected error:")
        print(format_lex_error(e, source))
        assert e.error_type == "unclosed_string", f"Expected error_type 'unclosed_string', got '{e.error_type}'"
        print("  ✓ Error type is correctly reported as 'unclosed_string'")


def test_unclosed_comment():
    print_separator("Test 6: Unclosed Multi-line Comment Error")

    lexer = create_advanced_lexer()

    with open('test_unclosed_comment.calc', 'r', encoding='utf-8') as f:
        source = f.read()

    print("Source file: test_unclosed_comment.calc")
    print("Error expected for unclosed multi-line comment\n")

    try:
        tokens = list(lexer.tokenize_stream(iter([source[i:i+50] for i in range(0, len(source), 50)])))
        raise AssertionError("ERROR: Should have raised LexError for unclosed comment!")
    except LexError as e:
        print("Caught expected error:")
        print(format_lex_error(e, source))
        assert e.error_type == "unclosed_comment", f"Expected error_type 'unclosed_comment', got '{e.error_type}'"
        print("  ✓ Error type is correctly reported as 'unclosed_comment'")


def test_cli_interface():
    print_separator("Test 7: Command Line Interface")

    print("Available command:")
    print("  python tokenizer.py -r rules_advanced.json -s example_complex.calc")
    print("\nWith options:")
    print("  --show-skipped    Show whitespace/comments")
    print("  --streaming       Use streaming mode")
    print("  --output json     Output as JSON")
    print("  -o output.json    Write JSON to file")

    print("\n" + "-" * 80)
    print("Running CLI on example_complex.calc...")
    print("-" * 80)

    import subprocess
    import os
    cwd = os.path.dirname(os.path.abspath(__file__))
    result = subprocess.run(
        [sys.executable, 'tokenizer.py',
         '-r', 'rules_advanced.json',
         '-s', 'example_complex.calc'],
        capture_output=True,
        encoding='utf-8',
        cwd=cwd
    )

    if result.returncode == 0:
        output_lines = result.stdout.split('\n')
        print("\nFirst 30 lines of output:")
        for line in output_lines[:30]:
            print(line)
        if len(output_lines) > 30:
            print(f"... and {len(output_lines) - 30} more lines")
        print(f"\nExit code: {result.returncode} (SUCCESS)")
        assert len(output_lines) > 5, "CLI should produce meaningful output"
        print("  ✓ CLI produces valid output")
    else:
        print(f"Exit code: {result.returncode}")
        print(f"STDOUT: {result.stdout}")
        print(f"STDERR: {result.stderr}")
        raise AssertionError(f"CLI should exit with code 0, got {result.returncode}")


def test_json_output():
    print_separator("Test 8: JSON Output")

    lexer = create_advanced_lexer()

    test_code = "x = 42 + y;"
    tokens = lexer.tokenize(test_code)

    import json
    json_output = json.dumps([t.to_dict() for t in tokens], indent=2, ensure_ascii=False)
    print("Token JSON representation:")
    print(json_output)


def test_longest_match_and_priority():
    print_separator("Test 9: Longest Match & Priority Resolution")

    lexer = create_advanced_lexer()

    test_cases = [
        ("== = <= <", "Comparison operators"),
        ("=== !== ==", "Strict equality operators"),
        ("<< >> >>> <<= >>= >>>=", "Shift operators"),
        ("&& || !", "Logical operators"),
        ("& | ^ ~", "Bitwise operators"),
        ("+ - * / % **", "Arithmetic operators"),
        ("++ -- += -= *= /=", "Compound operators"),
        ("=> ... .", "Special operators"),
    ]

    for test_input, description in test_cases:
        print(f"\n{description}:")
        print(f"  Input: {repr(test_input)}")
        tokens = lexer.tokenize(test_input)
        for t in tokens:
            print(f"    {t.type:20} {repr(t.value):10} at {t.start.line}:{t.start.column}")


def test_keyword_identifier_conflict():
    print_separator("Test 10: Keyword vs Identifier Conflict Resolution")

    lexer = create_advanced_lexer()

    test_cases = [
        "class className",
        "if ifElse ifx",
        "for forEach",
        "while whileLoop",
        "return returnValue",
        "func function",
        "var variable",
        "const constant",
        "this thisThing",
        "super superMethod",
        "new newInstance",
    ]

    for test_input in test_cases:
        print(f"\nInput: {repr(test_input)}")
        tokens = lexer.tokenize(test_input)
        for t in tokens:
            marker = " [KEYWORD]" if t.type.startswith('KW_') else " [IDENTIFIER]"
            print(f"  {t.type:15} {repr(t.value):15} at {t.start.line}:{t.start.column}{marker}")


def run_all_tests():
    tests = [
        test_normal_tokenization,
        test_show_skipped,
        test_streaming_with_small_chunks,
        test_illegal_character,
        test_unclosed_string,
        test_unclosed_comment,
        test_cli_interface,
        test_json_output,
        test_longest_match_and_priority,
        test_keyword_identifier_conflict,
    ]

    passed = 0
    failed = 0

    for test in tests:
        try:
            test()
            passed += 1
        except Exception as e:
            print(f"\n✗ TEST FAILED: {test.__name__}")
            print(f"  Error: {e}")
            import traceback
            traceback.print_exc()
            failed += 1

    print_separator("SUMMARY")
    print(f"Tests passed: {passed}/{len(tests)}")
    print(f"Tests failed: {failed}/{len(tests)}")

    if failed == 0:
        print("\n✓ ALL TESTS PASSED!")
    else:
        print(f"\n✗ {failed} TEST(S) FAILED!")
        sys.exit(1)


if __name__ == '__main__':
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    run_all_tests()
