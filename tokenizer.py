import re
from typing import List, Tuple, Optional, Generator, Union, Callable
from dataclasses import dataclass, field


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

    def __repr__(self) -> str:
        return f"Token({self.type}, {repr(self.value)}, start={self.start}, end={self.end})"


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


@dataclass
class LexError(Exception):
    message: str
    position: Position
    offending_char: str

    def __str__(self) -> str:
        return (f"LexicalError at line {self.position.line}, "
                f"column {self.position.column}: {self.message}, "
                f"offending character: {repr(self.offending_char)}")


class Tokenizer:
    def __init__(self, rules: List[LexRule]):
        self._rules = sorted(rules, key=lambda r: (-r.priority, r.name))
        for rule in self._rules:
            rule.compile()

    def _try_match(self, text: str, pos: int,
                   text_is_complete: bool = True) -> Optional[Tuple[LexRule, str, int, bool]]:
        best_match = None
        best_length = -1
        best_rule = None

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
            return (best_rule, best_match, pos + best_length, needs_more)

        return None

    def _tokenize_iter(self, text: str) -> Generator[Token, None, None]:
        pos = 0
        n = len(text)
        current_pos = Position()

        while pos < n:
            result = self._try_match(text, pos, text_is_complete=True)
            if result is None:
                raise LexError(
                    "Unexpected character",
                    current_pos.copy(),
                    text[pos]
                )

            rule, matched_text, new_pos, _ = result
            start_pos = current_pos.copy()
            current_pos.advance(matched_text)
            end_pos = current_pos.copy()

            if not rule.skip:
                yield Token(rule.name, matched_text, start_pos, end_pos)

            pos = new_pos

    def tokenize(self, text: str) -> List[Token]:
        return list(self._tokenize_iter(text))

    def tokenize_stream(self, stream: Union[str, Generator[str, None, None], Callable[[], Optional[str]]],
                        chunk_size: int = 1024) -> Generator[Token, None, None]:
        buffer = ""
        pos = 0
        current_pos = Position()
        eof_reached = False
        min_buffer_size = 1024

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
            nonlocal buffer, pos, eof_reached
            try:
                chunk = next(stream_iter)
                buffer = buffer[pos:]
                pos = 0
                if chunk is None or chunk == "":
                    eof_reached = True
                else:
                    buffer += chunk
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
                            raise LexError(
                                "Unexpected character at end of input",
                                current_pos.copy(),
                                buffer[pos]
                            )
                    break

                rule, matched_text, new_pos, needs_more = result

                if needs_more and not eof_reached:
                    break

                if rule is None:
                    break

                start_pos = current_pos.copy()
                current_pos.advance(matched_text)
                end_pos = current_pos.copy()

                if not rule.skip:
                    yield Token(rule.name, matched_text, start_pos, end_pos)

                pos = new_pos
                matched_any = True

            if eof_reached:
                if pos < len(buffer):
                    raise LexError(
                        "Unexpected character at end of input",
                        current_pos.copy(),
                        buffer[pos]
                    )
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


class LexerGenerator:
    def __init__(self):
        self.rules: List[LexRule] = []

    def add_rule(self, name: str, pattern: str, priority: int = 0,
                 skip: bool = False, flags: int = 0) -> None:
        self.rules.append(LexRule(name, pattern, priority, skip, flags))

    def add_skip_rule(self, pattern: str, priority: int = 0, flags: int = 0) -> None:
        self.rules.append(LexRule("__SKIP__", pattern, priority, True, flags))

    def generate(self) -> Tokenizer:
        return Tokenizer(self.rules)
