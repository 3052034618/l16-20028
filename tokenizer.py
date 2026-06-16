import re
import json
import os
from typing import List, Tuple, Optional, Generator, Union, Callable, Dict, Any
from dataclasses import dataclass, field, asdict


@dataclass
class Position:
    line: int = 1
    column: int = 1
    offset: int = 0

    def advance(self, text: str) -> None:
        for ch in text:
            if ch == '\n':
                self.line += 1
                self.column = 1
            elif ch == '\r':
                self.column = 1
            else:
                self.column += 1
            self.offset += 1

    def copy(self) -> 'Position':
        return Position(self.line, self.column, self.offset)

    def __repr__(self) -> str:
        return f"Position(line={self.line}, col={self.column}, offset={self.offset})"


@dataclass
class Token:
    type: str
    value: str
    start: Position
    end: Position
    skip: bool = False

    def __repr__(self) -> str:
        skip_str = " [SKIP]" if self.skip else ""
        return (f"Token({self.type}, {repr(self.value)}, "
                f"start=({self.start.line}:{self.start.column}), "
                f"end=({self.end.line}:{self.end.column}){skip_str})")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "type": self.type,
            "value": self.value,
            "skip": self.skip,
            "start": {"line": self.start.line, "column": self.start.column, "offset": self.start.offset},
            "end": {"line": self.end.line, "column": self.end.column, "offset": self.end.offset}
        }


@dataclass
class LexRule:
    name: str
    pattern: str
    priority: int = 0
    skip: bool = False
    flags: int = 0
    _compiled: Optional[re.Pattern] = field(default=None, repr=False)

    def compile(self) -> None:
        if self._compiled is None:
            self._compiled = re.compile(self.pattern, self.flags)

    @property
    def compiled(self) -> re.Pattern:
        self.compile()
        return self._compiled

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "pattern": self.pattern,
            "priority": self.priority,
            "skip": self.skip,
            "flags": self.flags
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'LexRule':
        flags = data.get("flags", 0)
        if isinstance(flags, list):
            flag_val = 0
            for f in flags:
                if hasattr(re, f):
                    flag_val |= getattr(re, f)
            flags = flag_val
        return cls(
            name=data["name"],
            pattern=data["pattern"],
            priority=data.get("priority", 0),
            skip=data.get("skip", False),
            flags=flags
        )


@dataclass
class LexError(Exception):
    message: str
    position: Position
    offending_char: str
    source_text: Optional[str] = None
    error_type: str = "unexpected_char"

    def format_error(self, source_lines: Optional[List[str]] = None) -> str:
        lines = []
        lines.append(f"LexicalError [{self.error_type}] at line {self.position.line}, column {self.position.column}")
        lines.append(f"  Message: {self.message}")
        lines.append(f"  Offending character: {repr(self.offending_char)}")

        if source_lines and self.position.line <= len(source_lines):
            line_text = source_lines[self.position.line - 1].rstrip('\n').rstrip('\r')
            lines.append(f"  Line {self.position.line}: {line_text}")
            marker = " " * (len(f"  Line {self.position.line}: ") + self.position.column - 1) + "^"
            lines.append(marker)

        return "\n".join(lines)

    def __str__(self) -> str:
        return self.format_error()


class Tokenizer:
    def __init__(self, rules: List[LexRule]):
        self._rules = sorted(rules, key=lambda r: (-r.priority, r.name))
        for rule in self._rules:
            rule.compile()
        self._source_lines: Optional[List[str]] = None

    def set_source_text(self, text: str) -> None:
        self._source_lines = text.splitlines()

    def _detect_partial_match(self, text: str, pos: int) -> Optional[Tuple[LexRule, int, bool]]:
        remaining = text[pos:]
        if not remaining:
            return None

        for rule in self._rules:
            pattern = rule.pattern
            for i in range(1, len(remaining) + 1):
                prefix = remaining[:i]
                test_str = prefix + "x"
                try:
                    m = rule.compiled.match(test_str)
                    if m and m.end() > len(prefix):
                        return (rule, i, False)
                except Exception:
                    continue

                if pattern.startswith(r'/\*') and prefix.startswith('/*'):
                    is_unclosed = '*/' not in prefix
                    return (rule, i, is_unclosed)
                if pattern.startswith(r'//') and prefix.startswith('//') and '\n' not in prefix:
                    return (rule, i, False)
                if pattern.startswith('"') and prefix.startswith('"'):
                    has_escape = False
                    quote_count = 0
                    for j, ch in enumerate(prefix):
                        if ch == '\\' and not has_escape:
                            has_escape = True
                            continue
                        if ch == '"' and not has_escape:
                            quote_count += 1
                        has_escape = False
                    is_unclosed = quote_count < 2
                    return (rule, i, is_unclosed)
                if pattern.startswith("'") and prefix.startswith("'"):
                    has_escape = False
                    quote_count = 0
                    for j, ch in enumerate(prefix):
                        if ch == '\\' and not has_escape:
                            has_escape = True
                            continue
                        if ch == "'" and not has_escape:
                            quote_count += 1
                        has_escape = False
                    is_unclosed = quote_count < 2
                    return (rule, i, is_unclosed)

        return None

    def _try_match(self, text: str, pos: int,
                   text_is_complete: bool = True) -> Optional[Tuple[LexRule, str, int, bool, bool]]:
        best_match = None
        best_length = -1
        best_rule = None

        remaining = text[pos:]

        special_rules = []
        if remaining.startswith('/*'):
            special_rules = [r for r in self._rules if r.pattern.startswith(r'/\*')]
        elif remaining.startswith('"'):
            special_rules = [r for r in self._rules if r.pattern.startswith('"')]
        elif remaining.startswith("'"):
            special_rules = [r for r in self._rules if r.pattern.startswith("'")]

        if special_rules:
            for rule in special_rules:
                match = rule.compiled.match(text, pos)
                if match:
                    matched_text = match.group(0)
                    matched_length = len(matched_text)

                    is_unclosed = False
                    if text_is_complete:
                        if rule.pattern.startswith(r'/\*') and '*/' not in matched_text:
                            is_unclosed = True
                        elif (rule.pattern.startswith('"') or rule.pattern.startswith("'")):
                            first_char = matched_text[0]
                            if matched_text.startswith(first_char) and not matched_text.endswith(first_char):
                                is_unclosed = True

                    needs_more = (not text_is_complete) and (pos + matched_length) == len(text)

                    if needs_more and not text_is_complete:
                        partial = self._detect_partial_match(text, pos)
                        if partial:
                            partial_rule, partial_len, partial_unclosed = partial
                            if partial_len > matched_length:
                                return (partial_rule, text[pos:pos + partial_len], pos + partial_len, True, partial_unclosed)

                    return (rule, matched_text, pos + matched_length, needs_more, is_unclosed)

            partial = self._detect_partial_match(text, pos)
            if partial:
                partial_rule, partial_len, partial_unclosed = partial
                matched_text = text[pos:pos + partial_len]
                return (partial_rule, matched_text, pos + partial_len, not text_is_complete, partial_unclosed)

        for rule in self._rules:
            match = rule.compiled.match(text, pos)
            if match:
                matched_text = match.group(0)
                matched_length = len(matched_text)

                if matched_length > best_length:
                    best_length = matched_length
                    best_match = matched_text
                    best_rule = rule
                elif matched_length == best_length and best_rule is not None:
                    if rule.priority > best_rule.priority:
                        best_match = matched_text
                        best_rule = rule

        if best_match is not None:
            needs_more = (not text_is_complete) and (pos + best_length) == len(text)
            is_unclosed = False

            if needs_more and not text_is_complete:
                remaining_after = text[pos + best_length:]
                if len(remaining_after) == 0:
                    partial = self._detect_partial_match(text, pos)
                    if partial:
                        partial_rule, partial_len, partial_unclosed = partial
                        if partial_len > best_length:
                            return (partial_rule, text[pos:pos + partial_len], pos + partial_len, True, partial_unclosed)

            return (best_rule, best_match, pos + best_length, needs_more, is_unclosed)

        partial = self._detect_partial_match(text, pos)
        if partial:
            partial_rule, partial_len, partial_unclosed = partial
            matched_text = text[pos:pos + partial_len]
            return (partial_rule, matched_text, pos + partial_len, not text_is_complete, partial_unclosed)

        return None

    def _tokenize_iter(self, text: str, show_skipped: bool = False) -> Generator[Token, None, None]:
        pos = 0
        n = len(text)
        current_pos = Position()
        self.set_source_text(text)

        while pos < n:
            result = self._try_match(text, pos, text_is_complete=True)
            if result is None:
                error = LexError(
                    "Unexpected character",
                    current_pos.copy(),
                    text[pos],
                    source_text=text,
                    error_type="unexpected_char"
                )
                raise error

            rule, matched_text, new_pos, _, is_unclosed = result

            if is_unclosed:
                if rule.pattern.startswith(r'/\*'):
                    error = LexError(
                        "Unclosed multi-line comment",
                        current_pos.copy(),
                        matched_text[0] if matched_text else '',
                        source_text=text,
                        error_type="unclosed_comment"
                    )
                elif rule.pattern.startswith('"') or rule.pattern.startswith("'"):
                    error = LexError(
                        "Unclosed string literal",
                        current_pos.copy(),
                        matched_text[0] if matched_text else '',
                        source_text=text,
                        error_type="unclosed_string"
                    )
                else:
                    error = LexError(
                        "Unclosed token",
                        current_pos.copy(),
                        matched_text[0] if matched_text else '',
                        source_text=text,
                        error_type="unexpected_char"
                    )
                raise error

            start_pos = current_pos.copy()
            current_pos.advance(matched_text)
            end_pos = current_pos.copy()

            if not rule.skip or show_skipped:
                yield Token(rule.name, matched_text, start_pos, end_pos, skip=rule.skip)

            pos = new_pos

    def tokenize(self, text: str, show_skipped: bool = False) -> List[Token]:
        return list(self._tokenize_iter(text, show_skipped=show_skipped))

    def tokenize_stream(self, stream: Union[str, Generator[str, None, None], Callable[[], Optional[str]]],
                        chunk_size: int = 1024, show_skipped: bool = False) -> Generator[Token, None, None]:
        buffer = ""
        pos = 0
        current_pos = Position()
        eof_reached = False
        min_buffer_size = 4096
        full_text = []

        if isinstance(stream, str):
            def _gen():
                yield stream
            stream_iter = _gen()
        elif callable(stream):
            def _gen():
                while True:
                    chunk = stream()
                    if chunk is None:
                        return
                    yield chunk
            stream_iter = _gen()
        else:
            stream_iter = stream

        def _read_next_chunk() -> bool:
            nonlocal buffer, pos, eof_reached, full_text
            try:
                chunk = next(stream_iter)
                buffer = buffer[pos:]
                pos = 0
                if chunk is None or chunk == "":
                    eof_reached = True
                else:
                    buffer += chunk
                    full_text.append(chunk)
                return True
            except StopIteration:
                buffer = buffer[pos:]
                pos = 0
                eof_reached = True
                return True

        while True:
            if not eof_reached and len(buffer) - pos < min_buffer_size:
                _read_next_chunk()
                if eof_reached and len(buffer) == 0:
                    break
                continue

            matched_any = False
            while pos < len(buffer):
                remaining = len(buffer) - pos
                if not eof_reached and remaining < min_buffer_size:
                    break

                result = self._try_match(buffer, pos, text_is_complete=eof_reached)
                if result is None:
                    if eof_reached:
                        if pos < len(buffer):
                            full_src = "".join(full_text)
                            error = LexError(
                                "Unexpected character at end of input",
                                current_pos.copy(),
                                buffer[pos],
                                source_text=full_src,
                                error_type="unexpected_char"
                            )
                            raise error
                    break

                rule, matched_text, new_pos, needs_more, is_unclosed = result

                if needs_more and not eof_reached:
                    break

                if rule is None:
                    break

                if is_unclosed and eof_reached:
                    full_src = "".join(full_text)
                    if rule.pattern.startswith(r'/\*'):
                        error = LexError(
                            "Unclosed multi-line comment",
                            current_pos.copy(),
                            matched_text[0] if matched_text else '',
                            source_text=full_src,
                            error_type="unclosed_comment"
                        )
                        raise error
                    elif rule.pattern.startswith('"') or rule.pattern.startswith("'"):
                        error = LexError(
                            "Unclosed string literal",
                            current_pos.copy(),
                            matched_text[0] if matched_text else '',
                            source_text=full_src,
                            error_type="unclosed_string"
                        )
                        raise error

                start_pos = current_pos.copy()
                current_pos.advance(matched_text)
                end_pos = current_pos.copy()

                if not rule.skip or show_skipped:
                    yield Token(rule.name, matched_text, start_pos, end_pos, skip=rule.skip)

                pos = new_pos
                matched_any = True

            if eof_reached:
                if pos < len(buffer):
                    full_src = "".join(full_text)
                    error = LexError(
                        "Unexpected character at end of input",
                        current_pos.copy(),
                        buffer[pos],
                        source_text=full_src,
                        error_type="unexpected_char"
                    )
                    raise error
                break

            if not matched_any and len(buffer) > 0 and not eof_reached:
                _read_next_chunk()
                continue

            if pos >= len(buffer) and not eof_reached:
                _read_next_chunk()
            elif not eof_reached:
                _read_next_chunk()
            else:
                break

    def format_tokens(self, tokens: List[Token]) -> str:
        lines = []
        lines.append(f"{'Type':<20} {'Skip':<6} {'Start':<12} {'End':<12} {'Value'}")
        lines.append("-" * 100)
        for tok in tokens:
            skip_str = "SKIP" if tok.skip else ""
            start_str = f"{tok.start.line}:{tok.start.column}"
            end_str = f"{tok.end.line}:{tok.end.column}"
            value_repr = repr(tok.value)
            if len(value_repr) > 50:
                value_repr = value_repr[:47] + "..."
            lines.append(f"{tok.type:<20} {skip_str:<6} {start_str:<12} {end_str:<12} {value_repr}")
        lines.append("-" * 100)
        lines.append(f"Total tokens: {len(tokens)}")
        return "\n".join(lines)

    def print_tokens(self, tokens: List[Token]) -> None:
        print(self.format_tokens(tokens))


class LexerGenerator:
    def __init__(self):
        self.rules: List[LexRule] = []

    def add_rule(self, name: str, pattern: str, priority: int = 0,
                 skip: bool = False, flags: int = 0) -> None:
        self.rules.append(LexRule(name, pattern, priority, skip, flags))

    def add_skip_rule(self, pattern: str, priority: int = 0, flags: int = 0) -> None:
        self.rules.append(LexRule("__SKIP__", pattern, priority, True, flags))

    def load_rules_from_file(self, filepath: str) -> None:
        if not os.path.exists(filepath):
            raise FileNotFoundError(f"Rules file not found: {filepath}")

        with open(filepath, 'r', encoding='utf-8') as f:
            data = json.load(f)

        if "rules" not in data:
            raise ValueError("Invalid rules file: missing 'rules' key")

        self.rules = []
        for rule_data in data["rules"]:
            rule = LexRule.from_dict(rule_data)
            self.rules.append(rule)

    def save_rules_to_file(self, filepath: str, metadata: Optional[Dict[str, Any]] = None) -> None:
        data = {
            "metadata": metadata or {"name": "lexer_rules", "version": "1.0"},
            "rules": [rule.to_dict() for rule in self.rules]
        }
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

    def generate(self) -> Tokenizer:
        return Tokenizer(self.rules)


def format_lex_error(error: LexError, source_text: Optional[str] = None) -> str:
    if source_text:
        lines = source_text.splitlines()
        return error.format_error(lines)
    return str(error)


def create_lexer_from_rules_file(rules_file: str) -> Tokenizer:
    gen = LexerGenerator()
    gen.load_rules_from_file(rules_file)
    return gen.generate()


def tokenize_file(source_file: str, rules_file: str, show_skipped: bool = False,
                  use_streaming: bool = False) -> List[Token]:
    lexer = create_lexer_from_rules_file(rules_file)

    with open(source_file, 'r', encoding='utf-8') as f:
        source_text = f.read()

    if use_streaming:
        def stream_gen():
            for i in range(0, len(source_text), 1024):
                yield source_text[i:i + 1024]
        tokens = list(lexer.tokenize_stream(stream_gen(), show_skipped=show_skipped))
    else:
        tokens = lexer.tokenize(source_text, show_skipped=show_skipped)

    return tokens


def main() -> None:
    import argparse
    import sys
    import io

    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')

    parser = argparse.ArgumentParser(description='Lexer Generator - Tokenize source code with custom rules')
    parser.add_argument('-r', '--rules', required=True, help='Path to JSON rules file')
    parser.add_argument('-s', '--source', required=True, help='Path to source file to tokenize')
    parser.add_argument('--show-skipped', action='store_true', help='Show skipped tokens (whitespace, comments)')
    parser.add_argument('--streaming', action='store_true', help='Use streaming tokenization')
    parser.add_argument('--output', choices=['table', 'json', 'both'], default='table',
                        help='Output format (default: table)')
    parser.add_argument('-o', '--output-file', help='Write JSON output to file')

    args = parser.parse_args()

    try:
        lexer = create_lexer_from_rules_file(args.rules)

        with open(args.source, 'r', encoding='utf-8') as f:
            source_text = f.read()

        if args.streaming:
            def stream_gen():
                for i in range(0, len(source_text), 1024):
                    yield source_text[i:i + 1024]
            tokens = list(lexer.tokenize_stream(stream_gen(), show_skipped=args.show_skipped))
        else:
            tokens = lexer.tokenize(source_text, show_skipped=args.show_skipped)

        if args.output in ['table', 'both']:
            lexer.print_tokens(tokens)

        if args.output in ['json', 'both']:
            json_output = json.dumps([tok.to_dict() for tok in tokens], indent=2, ensure_ascii=False)
            if args.output_file:
                with open(args.output_file, 'w', encoding='utf-8') as f:
                    f.write(json_output)
                print(f"\nJSON output written to: {args.output_file}")
            elif args.output == 'json':
                print(json_output)

    except LexError as e:
        with open(args.source, 'r', encoding='utf-8') as f:
            source_text = f.read()
        print(format_lex_error(e, source_text))
        exit(1)
    except Exception as e:
        print(f"Error: {e}")
        exit(1)


if __name__ == '__main__':
    main()
