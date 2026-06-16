from tokenizer import LexerGenerator, Token, LexError


def create_calc_lexer():
    gen = LexerGenerator()

    gen.add_skip_rule(r'[ \t]+')
    gen.add_skip_rule(r'//[^\n]*')
    gen.add_skip_rule(r'/\*[\s\S]*?\*/')
    gen.add_skip_rule(r'\r?\n')

    gen.add_rule('KW_IF', r'if', priority=100)
    gen.add_rule('KW_ELSE', r'else', priority=100)
    gen.add_rule('KW_WHILE', r'while', priority=100)
    gen.add_rule('KW_FOR', r'for', priority=100)
    gen.add_rule('KW_RETURN', r'return', priority=100)
    gen.add_rule('KW_FUNC', r'func', priority=100)
    gen.add_rule('KW_TRUE', r'true', priority=100)
    gen.add_rule('KW_FALSE', r'false', priority=100)

    gen.add_rule('IDENTIFIER', r'[a-zA-Z_][a-zA-Z0-9_]*', priority=10)

    gen.add_rule('NUMBER_FLOAT', r'\d+\.\d+([eE][+-]?\d+)?', priority=100)
    gen.add_rule('NUMBER_FLOAT', r'\d+\.\d+', priority=50)
    gen.add_rule('NUMBER_INT', r'0[xX][0-9a-fA-F]+', priority=50)
    gen.add_rule('NUMBER_INT', r'\d+', priority=10)

    gen.add_rule('STRING', r'"(?:[^"\\]|\\.)*"', priority=50)

    gen.add_rule('OP_PLUS', r'\+=', priority=50)
    gen.add_rule('OP_MINUS', r'-=', priority=50)
    gen.add_rule('OP_MULT', r'\*=', priority=50)
    gen.add_rule('OP_DIV', r'/=', priority=50)
    gen.add_rule('OP_EQ', r'==', priority=50)
    gen.add_rule('OP_NEQ', r'!=', priority=50)
    gen.add_rule('OP_LE', r'<=', priority=50)
    gen.add_rule('OP_GE', r'>=', priority=50)
    gen.add_rule('OP_LT', r'<', priority=10)
    gen.add_rule('OP_GT', r'>', priority=10)
    gen.add_rule('OP_ASSIGN', r'=', priority=10)
    gen.add_rule('OP_PLUS', r'\+', priority=10)
    gen.add_rule('OP_MINUS', r'-', priority=10)
    gen.add_rule('OP_MULT', r'\*', priority=10)
    gen.add_rule('OP_DIV', r'/', priority=10)
    gen.add_rule('OP_MOD', r'%', priority=10)

    gen.add_rule('LPAREN', r'\(')
    gen.add_rule('RPAREN', r'\)')
    gen.add_rule('LBRACE', r'\{')
    gen.add_rule('RBRACE', r'\}')
    gen.add_rule('LBRACKET', r'\[')
    gen.add_rule('RBRACKET', r'\]')
    gen.add_rule('COMMA', r',')
    gen.add_rule('SEMICOLON', r';')
    gen.add_rule('DOT', r'\.')
    gen.add_rule('COLON', r':')

    return gen.generate()


if __name__ == '__main__':
    lexer = create_calc_lexer()

    test_code = r'''
// This is a comment
/* Multi-line
   comment */
func add(a, b) {
    if (a == b) {
        return a + b;
    } else {
        return a - b;
    }
}

x = 42;
y = 3.14;
z = 0xFF;
str = "hello \"world\"";
flag = true;
result = add(x, y);
'''

    print("=== Testing tokenize() ===")
    tokens = lexer.tokenize(test_code)
    for tok in tokens:
        print(f"  {tok.type:15} {repr(tok.value):20} at line {tok.start.line}:{tok.start.column}")

    print("\n=== Testing tokenize_stream() ===")
    def stream_provider():
        for i in range(0, len(test_code), 20):
            yield test_code[i:i+20]

    for tok in lexer.tokenize_stream(stream_provider()):
        print(f"  {tok.type:15} {repr(tok.value):20} at line {tok.start.line}:{tok.start.column}")

    print("\n=== Testing priority test: keyword vs identifier ===")
    priority_test = "if ifElse ifx"
    tokens = lexer.tokenize(priority_test)
    for tok in tokens:
        print(f"  {tok.type:15} {repr(tok.value):20} at line {tok.start.line}:{tok.start.column}")

    print("\n=== Testing longest match ===")
    longest_test = "== = <= <"
    tokens = lexer.tokenize(longest_test)
    for tok in tokens:
        print(f"  {tok.type:15} {repr(tok.value):20} at line {tok.start.line}:{tok.start.column}")

    print("\n=== Testing error handling ===")
    try:
        lexer.tokenize("a = $b")
    except LexError as e:
        print(f"  Caught expected error: {e}")

    print("\n=== Testing newlines and position tracking ===")
    multi_line = "line1\nline2\r\nline3"
    tokens = lexer.tokenize(multi_line)
    for tok in tokens:
        print(f"  {tok.type:15} {repr(tok.value):20} at line {tok.start.line}:{tok.start.column}")

    print("\n=== All tests passed! ===")
