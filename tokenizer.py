import re
import json
import os
import sys
import io
import html
import tomllib
from typing import List, Tuple, Optional, Generator, Union, Callable, Dict, Any, Set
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
    def from_dict(cls, data: Dict[str, Any], index: int = -1) -> 'LexRule':
        idx_info = f" (rule #{index + 1})" if index >= 0 else ""
        if "name" not in data:
            raise ValueError(f"Missing required field 'name' in rule{idx_info}")
        if "pattern" not in data:
            raise ValueError(f"Missing required field 'pattern' in rule '{data.get('name', '?')}'{idx_info}")
        try:
            re.compile(data["pattern"])
        except re.error as e:
            raise ValueError(f"Invalid regex pattern in rule '{data['name']}'{idx_info}: {e}")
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

    def tokenize_debug(self, text: str, show_skipped: bool = False) -> List[Dict[str, Any]]:
        steps = []
        pos = 0
        n = len(text)
        current_pos = Position()
        self.set_source_text(text)

        while pos < n:
            candidates = []
            for rule in self._rules:
                match = rule.compiled.match(text, pos)
                if match:
                    mt = match.group(0)
                    candidates.append({
                        "rule_name": rule.name,
                        "pattern": rule.pattern,
                        "priority": rule.priority,
                        "skip": rule.skip,
                        "matched_text": mt,
                        "match_length": len(mt),
                    })

            result = self._try_match(text, pos, text_is_complete=True)

            if result is None:
                step = {
                    "position": {"line": current_pos.line, "column": current_pos.column, "offset": pos},
                    "char": text[pos],
                    "candidates": candidates,
                    "winner": None,
                    "reason": "no_match",
                    "error": f"No rule matches character {repr(text[pos])}",
                }
                steps.append(step)
                error = LexError("Unexpected character", current_pos.copy(), text[pos], source_text=text, error_type="unexpected_char")
                raise error

            rule, matched_text, new_pos, _, is_unclosed = result

            if is_unclosed:
                reason_detail = "unclosed_token"
                if rule.pattern.startswith(r'/\*'):
                    reason_detail = "unclosed_comment"
                elif rule.pattern.startswith('"') or rule.pattern.startswith("'"):
                    reason_detail = "unclosed_string"
                step = {
                    "position": {"line": current_pos.line, "column": current_pos.column, "offset": pos},
                    "char": text[pos],
                    "candidates": candidates,
                    "winner": {
                        "rule_name": rule.name,
                        "pattern": rule.pattern,
                        "priority": rule.priority,
                        "skip": rule.skip,
                        "matched_text": matched_text,
                        "match_length": len(matched_text),
                    },
                    "reason": reason_detail,
                    "error": f"Unclosed token: {rule.name}",
                }
                steps.append(step)
                if rule.pattern.startswith(r'/\*'):
                    raise LexError("Unclosed multi-line comment", current_pos.copy(), matched_text[0], source_text=text, error_type="unclosed_comment")
                elif rule.pattern.startswith('"') or rule.pattern.startswith("'"):
                    raise LexError("Unclosed string literal", current_pos.copy(), matched_text[0], source_text=text, error_type="unclosed_string")
                else:
                    raise LexError("Unclosed token", current_pos.copy(), matched_text[0], source_text=text, error_type="unexpected_char")

            winner_info = {
                "rule_name": rule.name,
                "pattern": rule.pattern,
                "priority": rule.priority,
                "skip": rule.skip,
                "matched_text": matched_text,
                "match_length": len(matched_text),
            }

            other_longest = [c for c in candidates if c["match_length"] == len(matched_text) and c["rule_name"] != rule.name]
            if other_longest:
                reason = f"longest_match_then_priority: length={len(matched_text)}, winner priority={rule.priority} beats {', '.join(f'{c['rule_name']}(pri={c['priority']})' for c in other_longest)}"
            elif len(matched_text) > 1 and any(c["match_length"] < len(matched_text) for c in candidates):
                shorter = [c for c in candidates if c["match_length"] < len(matched_text)]
                reason = f"longest_match: length={len(matched_text)} beats {', '.join(f'{c['rule_name']}(len={c['match_length']})' for c in shorter)}"
            elif len(candidates) == 1:
                reason = "only_match"
            else:
                reason = "matched"

            start_pos = current_pos.copy()
            current_pos.advance(matched_text)
            end_pos = current_pos.copy()

            step = {
                "position": {"line": start_pos.line, "column": start_pos.column, "offset": pos},
                "char": text[pos],
                "candidates": candidates,
                "winner": winner_info,
                "reason": reason,
            }
            steps.append(step)

            pos = new_pos

        return steps

    @staticmethod
    def format_debug_steps(steps: List[Dict[str, Any]]) -> str:
        lines = []
        lines.append("=" * 80)
        lines.append("  LEXER DEBUG - Rule Matching Details")
        lines.append("=" * 80)
        for i, step in enumerate(steps):
            pos = step["position"]
            winner = step["winner"]
            reason = step.get("reason", "")
            error = step.get("error", "")
            candidates = step["candidates"]

            lines.append("")
            lines.append(f"  Step {i + 1}  at Line {pos['line']}, Col {pos['column']} (offset {pos['offset']})")
            lines.append(f"  Char: {repr(step.get('char', ''))}")

            if len(candidates) > 0:
                lines.append(f"  Candidates ({len(candidates)}):")
                for j, c in enumerate(candidates):
                    mark = " <-- WINNER" if winner and c["rule_name"] == winner["rule_name"] else ""
                    skip_marker = " [SKIP]" if c.get("skip") else ""
                    lines.append(
                        f"    {j + 1}. {c['rule_name']:<20} "
                        f"len={c['match_length']:<3} pri={c['priority']:<4}"
                        f"{skip_marker}"
                        f"  match={repr(c['matched_text'])}"
                        f"{mark}"
                    )

            if winner:
                skip_marker = " [SKIP]" if winner.get("skip") else ""
                lines.append(f"  Selected: {winner['rule_name']} = {repr(winner['matched_text'])}{skip_marker}")
                lines.append(f"  Reason:   {reason}")
            elif error:
                lines.append(f"  ERROR: {error}")

            lines.append(f"  {'─' * 76}")

        lines.append("")
        return "\n".join(lines)

    def print_debug(self, steps: List[Dict[str, Any]]) -> None:
        print(self.format_debug_steps(steps))

    def tokenize_incremental(self, old_text: str, new_text: str,
                             change_start: int, change_end_old: int,
                             change_end_new: int,
                             old_tokens: List[Token],
                             show_skipped: bool = False) -> List[Token]:
        if old_text == new_text:
            return old_tokens

        delta = change_end_new - change_end_old

        rescan_start = 0
        for line in old_text.splitlines(True):
            if len(line) + rescan_start > change_start:
                break
            rescan_start += len(line)

        rescan_end = len(new_text)
        nl = new_text.find('\n', change_end_new)
        if nl >= 0:
            rescan_end = nl + 1

        before_tokens = [tok for tok in old_tokens if tok.end.offset <= rescan_start]

        rescan_text = new_text[rescan_start:rescan_end]
        rescan_tokens = self.tokenize(rescan_text, show_skipped=show_skipped)

        prefix_text = new_text[:rescan_start]
        line_offset_count = prefix_text.count('\n')

        for tok in rescan_tokens:
            tok.start = Position(
                line=tok.start.line + line_offset_count,
                column=tok.start.column,
                offset=tok.start.offset + rescan_start
            )
            tok.end = Position(
                line=tok.end.line + line_offset_count,
                column=tok.end.column,
                offset=tok.end.offset + rescan_start
            )

        after_tokens_raw = [tok for tok in old_tokens if tok.start.offset >= rescan_end - delta]

        for tok in after_tokens_raw:
            new_start_offset = tok.start.offset + delta
            new_end_offset = tok.end.offset + delta

            new_prefix = new_text[:new_start_offset]
            new_start_line = new_prefix.count('\n') + 1
            last_nl = new_prefix.rfind('\n')
            new_start_col = new_start_offset - last_nl if last_nl >= 0 else new_start_offset + 1

            new_prefix_end = new_text[:new_end_offset]
            new_end_line = new_prefix_end.count('\n') + 1
            last_nl_end = new_prefix_end.rfind('\n')
            new_end_col = new_end_offset - last_nl_end if last_nl_end >= 0 else new_end_offset + 1

            tok.start = Position(line=new_start_line, column=new_start_col, offset=new_start_offset)
            tok.end = Position(line=new_end_line, column=new_end_col, offset=new_end_offset)

        return before_tokens + rescan_tokens + after_tokens_raw

    @staticmethod
    def _token_category(tok: Token) -> str:
        t = tok.type
        if t.startswith("KW_"):
            return "keyword"
        if t == "STRING":
            return "string"
        if t.startswith("NUMBER_"):
            return "number"
        if t.startswith("OP_") or t in ("ARROW", "SPREAD"):
            return "operator"
        if t in ("LPAREN", "RPAREN", "LBRACE", "RBRACE", "LBRACKET", "RBRACKET"):
            return "delimiter"
        if t in ("COMMA", "SEMICOLON", "DOT", "OP_COLON", "OP_QUESTION"):
            return "punctuation"
        if t == "IDENTIFIER":
            return "identifier"
        if tok.skip:
            if "comment" in t.lower() or tok.value.startswith("//") or tok.value.startswith("/*"):
                return "comment"
            return "whitespace"
        return "plain"

    _ANSI_STYLES: Dict[str, str] = {
        "keyword": "\033[1;35m",
        "string": "\033[0;32m",
        "number": "\033[0;33m",
        "operator": "\033[0;36m",
        "delimiter": "\033[0;36m",
        "punctuation": "\033[0;37m",
        "identifier": "\033[0;37m",
        "comment": "\033[0;90m",
        "whitespace": "\033[0;90m",
        "plain": "\033[0;37m",
    }
    _ANSI_RESET = "\033[0m"

    def format_ansi(self, tokens: List[Token]) -> str:
        parts = []
        for tok in tokens:
            cat = self._token_category(tok)
            style = self._ANSI_STYLES.get(cat, self._ANSI_STYLES["plain"])
            parts.append(f"{style}{tok.value}{self._ANSI_RESET}")
        return "".join(parts)

    def print_ansi(self, tokens: List[Token]) -> None:
        print(self.format_ansi(tokens))

    _HTML_STYLES: Dict[str, str] = {
        "keyword": "color: #c678dd; font-weight: bold;",
        "string": "color: #98c379;",
        "number": "color: #d19a66;",
        "operator": "color: #56b6c2;",
        "delimiter": "color: #56b6c2;",
        "punctuation": "color: #abb2bf;",
        "identifier": "color: #e06c75;",
        "comment": "color: #5c6370; font-style: italic;",
        "whitespace": "",
        "plain": "color: #abb2bf;",
    }

    def format_html(self, tokens: List[Token], title: str = "Tokenized Source",
                    standalone: bool = True) -> str:
        body_parts = []
        for tok in tokens:
            cat = self._token_category(tok)
            style = self._HTML_STYLES.get(cat, self._HTML_STYLES["plain"])
            escaped = html.escape(tok.value)
            if style:
                body_parts.append(f'<span style="{style}">{escaped}</span>')
            else:
                body_parts.append(escaped)

        body = "".join(body_parts)
        if not standalone:
            return body

        return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>{html.escape(title)}</title>
<style>
  body {{ background: #282c34; color: #abb2bf; font-family: 'Consolas', 'Monaco', monospace; font-size: 14px; padding: 20px; margin: 0; }}
  pre {{ margin: 0; line-height: 1.5; tab-size: 4; }}
  .legend {{ margin-bottom: 16px; padding: 10px; background: #21252b; border-radius: 6px; }}
  .legend span {{ margin-right: 16px; font-size: 12px; }}
</style>
</head>
<body>
<div class="legend">
<span style="color:#c678dd;font-weight:bold">&#9632; keyword</span>
<span style="color:#98c379">&#9632; string</span>
<span style="color:#d19a66">&#9632; number</span>
<span style="color:#56b6c2">&#9632; operator</span>
<span style="color:#e06c75">&#9632; identifier</span>
<span style="color:#5c6370;font-style:italic">&#9632; comment</span>
</div>
<pre>{body}</pre>
</body>
</html>"""

    _LSP_SCOPES: Dict[str, str] = {
        "keyword": "keyword",
        "string": "string",
        "number": "constant.numeric",
        "operator": "keyword.operator",
        "delimiter": "punctuation",
        "punctuation": "punctuation",
        "identifier": "variable",
        "comment": "comment",
        "whitespace": "",
        "plain": "source",
    }

    _VS_CODE_TOKEN_TYPES: Dict[str, str] = {
        "keyword": "keyword",
        "string": "string",
        "number": "number",
        "operator": "operator",
        "delimiter": "delimiter",
        "punctuation": "delimiter",
        "identifier": "variable",
        "comment": "comment",
        "whitespace": "",
        "plain": "text",
    }

    def get_semantic_tokens(self, text: str, show_skipped: bool = False) -> Dict[str, Any]:
        tokens = self.tokenize(text, show_skipped=True)
        semantic_tokens = []
        for tok in tokens:
            if tok.skip and not show_skipped:
                continue
            cat = self._token_category(tok)
            scope = self._LSP_SCOPES.get(cat, "source")
            vs_type = self._VS_CODE_TOKEN_TYPES.get(cat, "text")
            semantic_tokens.append({
                "tokenType": vs_type,
                "languageScope": scope,
                "category": cat,
                "startLine": tok.start.line,
                "startCol": tok.start.column,
                "endLine": tok.end.line,
                "endCol": tok.end.column,
                "startOffset": tok.start.offset,
                "endOffset": tok.end.offset,
                "text": tok.value,
                "skip": tok.skip,
            })
        return {
            "version": 1,
            "tokenCount": len(semantic_tokens),
            "tokens": semantic_tokens,
        }

    def get_semantic_tokens_delta_encoded(self, text: str, show_skipped: bool = False) -> Dict[str, Any]:
        tokens = self.tokenize(text, show_skipped=True)
        data = []
        prev_line = 0
        prev_col = 0
        token_types_list: List[str] = []
        token_modifiers_list: List[str] = []
        type_idx_map: Dict[str, int] = {}

        for tok in tokens:
            if tok.skip and not show_skipped:
                continue
            cat = self._token_category(tok)
            vs_type = self._VS_CODE_TOKEN_TYPES.get(cat, "text")
            if vs_type not in type_idx_map:
                type_idx_map[vs_type] = len(token_types_list)
                token_types_list.append(vs_type)

            delta_line = tok.start.line - 1 - prev_line
            if delta_line == 0:
                delta_start_char = tok.start.column - 1 - prev_col
            else:
                delta_start_char = tok.start.column - 1
            token_len = tok.end.offset - tok.start.offset
            token_type_idx = type_idx_map[vs_type]
            token_mod = 0

            data.extend([delta_line, delta_start_char, token_len, token_type_idx, token_mod])
            prev_line = tok.start.line - 1
            prev_col = tok.start.column - 1

        return {
            "version": 1,
            "data": data,
            "tokenTypes": token_types_list,
            "tokenModifiers": token_modifiers_list,
        }


class LexerGenerator:
    def __init__(self):
        self.rules: List[LexRule] = []

    def add_rule(self, name: str, pattern: str, priority: int = 0,
                 skip: bool = False, flags: int = 0) -> None:
        self.rules.append(LexRule(name, pattern, priority, skip, flags))

    def add_skip_rule(self, pattern: str, priority: int = 0, flags: int = 0) -> None:
        self.rules.append(LexRule("__SKIP__", pattern, priority, True, flags))

    @staticmethod
    def _detect_format(filepath: str) -> str:
        ext = os.path.splitext(filepath)[1].lower()
        fmt_map = {'.json': 'json', '.yaml': 'yaml', '.yml': 'yaml', '.toml': 'toml'}
        if ext in fmt_map:
            return fmt_map[ext]
        raise ValueError(
            f"Unsupported rules file format: '{ext}'. "
            f"Supported formats: .json, .yaml/.yml, .toml"
        )

    @staticmethod
    def _parse_rules_data(data: Any, filepath: str) -> List[Dict[str, Any]]:
        if not isinstance(data, dict):
            raise ValueError(f"Rules file '{filepath}': top-level must be a mapping/dict")
        if "rules" not in data:
            raise ValueError(f"Rules file '{filepath}': missing required 'rules' key")
        rules_data = data["rules"]
        if not isinstance(rules_data, list):
            raise ValueError(f"Rules file '{filepath}': 'rules' must be a list/array")
        return rules_data

    def _load_rules_from_data(self, rules_data: List[Dict[str, Any]], filepath: str) -> None:
        self.rules = []
        errors = []
        for i, rule_data in enumerate(rules_data):
            if not isinstance(rule_data, dict):
                errors.append(f"  Rule #{i + 1}: expected a mapping/dict, got {type(rule_data).__name__}")
                continue
            try:
                rule = LexRule.from_dict(rule_data, index=i)
                self.rules.append(rule)
            except ValueError as e:
                errors.append(f"  Rule #{i + 1} ('{rule_data.get('name', '?')}'): {e}")
        if errors:
            header = f"Errors loading rules from '{filepath}':\n"
            raise ValueError(header + "\n".join(errors))

    def load_rules_from_file(self, filepath: str) -> None:
        if not os.path.exists(filepath):
            raise FileNotFoundError(f"Rules file not found: {filepath}")

        fmt = self._detect_format(filepath)

        try:
            if fmt == 'json':
                with open(filepath, 'r', encoding='utf-8') as f:
                    data = json.load(f)
            elif fmt == 'yaml':
                try:
                    import yaml
                except ImportError:
                    raise ImportError("PyYAML is required for .yaml/.yml rules files. Install: pip install pyyaml")
                with open(filepath, 'r', encoding='utf-8') as f:
                    data = yaml.safe_load(f)
            elif fmt == 'toml':
                with open(filepath, 'rb') as f:
                    data = tomllib.load(f)
            else:
                raise ValueError(f"Unsupported format: {fmt}")
        except (json.JSONDecodeError, ValueError) as e:
            raise ValueError(f"Failed to parse '{filepath}' as {fmt.upper()}: {e}")
        except ImportError:
            raise
        except Exception as e:
            if fmt == 'yaml':
                raise ValueError(f"Failed to parse '{filepath}' as YAML: {e}")
            raise ValueError(f"Failed to read '{filepath}': {e}")

        rules_data = self._parse_rules_data(data, filepath)
        self._load_rules_from_data(rules_data, filepath)

    def save_rules_to_file(self, filepath: str, metadata: Optional[Dict[str, Any]] = None) -> None:
        fmt = self._detect_format(filepath)
        data = {
            "metadata": metadata or {"name": "lexer_rules", "version": "1.0"},
            "rules": [rule.to_dict() for rule in self.rules]
        }

        if fmt == 'json':
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
        elif fmt == 'yaml':
            try:
                import yaml
            except ImportError:
                raise ImportError("PyYAML is required for .yaml/.yml output. Install: pip install pyyaml")
            with open(filepath, 'w', encoding='utf-8') as f:
                yaml.dump(data, f, default_flow_style=False, allow_unicode=True, sort_keys=False)
        elif fmt == 'toml':
            raise ValueError("TOML output is not supported (TOML does not easily support mixed-type arrays). Use .json or .yaml instead.")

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

    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')

    parser = argparse.ArgumentParser(
        description='Lexer Generator - Tokenize source code with custom rules',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Examples:
  python tokenizer.py -r rules.json -s source.calc
  python tokenizer.py -r rules.yaml -s source.calc --output ansi
  python tokenizer.py -r rules.toml -s source.calc --output html -o highlight.html
  python tokenizer.py -r rules.json -s source.calc --debug
  python tokenizer.py -r rules.json -s source.calc --show-skipped --output json
""")
    parser.add_argument('-r', '--rules', required=True, help='Path to rules file (.json, .yaml, .yml, .toml)')
    parser.add_argument('-s', '--source', required=True, help='Path to source file to tokenize')
    parser.add_argument('--show-skipped', action='store_true', help='Show skipped tokens (whitespace, comments)')
    parser.add_argument('--streaming', action='store_true', help='Use streaming tokenization')
    parser.add_argument('--output', choices=['table', 'json', 'both', 'ansi', 'html', 'lsp', 'lsp-delta'], default='table',
                        help='Output format (default: table)')
    parser.add_argument('-o', '--output-file', help='Write output to file (for json/html formats)')
    parser.add_argument('--debug', action='store_true', help='Show rule matching debug info')

    args = parser.parse_args()

    try:
        lexer = create_lexer_from_rules_file(args.rules)

        with open(args.source, 'r', encoding='utf-8') as f:
            source_text = f.read()

        if args.debug:
            try:
                steps = lexer.tokenize_debug(source_text, show_skipped=args.show_skipped)
                lexer.print_debug(steps)
            except LexError as e:
                print(format_lex_error(e, source_text), file=sys.stderr)
                exit(1)
            return

        if args.streaming:
            def stream_gen():
                for i in range(0, len(source_text), 1024):
                    yield source_text[i:i + 1024]
            tokens = list(lexer.tokenize_stream(stream_gen(), show_skipped=args.show_skipped))
        else:
            tokens = lexer.tokenize(source_text, show_skipped=args.show_skipped)

        if args.output == 'table':
            lexer.print_tokens(tokens)
        elif args.output == 'json':
            json_output = json.dumps([tok.to_dict() for tok in tokens], indent=2, ensure_ascii=False)
            if args.output_file:
                with open(args.output_file, 'w', encoding='utf-8') as f:
                    f.write(json_output)
                print(f"JSON output written to: {args.output_file}")
            else:
                print(json_output)
        elif args.output == 'both':
            lexer.print_tokens(tokens)
            json_output = json.dumps([tok.to_dict() for tok in tokens], indent=2, ensure_ascii=False)
            if args.output_file:
                with open(args.output_file, 'w', encoding='utf-8') as f:
                    f.write(json_output)
                print(f"JSON output written to: {args.output_file}")
            else:
                print(json_output)
        elif args.output == 'ansi':
            lexer.print_ansi(tokens)
        elif args.output == 'html':
            html_output = lexer.format_html(tokens, title=os.path.basename(args.source))
            if args.output_file:
                with open(args.output_file, 'w', encoding='utf-8') as f:
                    f.write(html_output)
                print(f"HTML output written to: {args.output_file}")
            else:
                print(html_output)
        elif args.output == 'lsp':
            with open(args.source, 'r', encoding='utf-8') as f:
                source_text = f.read()
            lsp_result = lexer.get_semantic_tokens(source_text, show_skipped=args.show_skipped)
            print(json.dumps(lsp_result, indent=2, ensure_ascii=False))
        elif args.output == 'lsp-delta':
            with open(args.source, 'r', encoding='utf-8') as f:
                source_text = f.read()
            lsp_result = lexer.get_semantic_tokens_delta_encoded(source_text, show_skipped=args.show_skipped)
            print(json.dumps(lsp_result, indent=2, ensure_ascii=False))

    except LexError as e:
        with open(args.source, 'r', encoding='utf-8') as f:
            source_text = f.read()
        print(format_lex_error(e, source_text), file=sys.stderr)
        exit(1)
    except (FileNotFoundError, ValueError, ImportError) as e:
        print(f"Error: {e}", file=sys.stderr)
        exit(1)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        exit(1)


if __name__ == '__main__':
    main()
