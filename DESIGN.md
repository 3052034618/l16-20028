# 分词器(Tokenizer)与词法分析引擎生成器

## 一、核心组件概览

### 1. Position 类 ([tokenizer.py L6-L27](file:///d:/trae-bz/TraeProjects/20028/tokenizer.py#L6-L27))
记录源码中的位置信息，包含行号、列号和全局偏移量。

### 2. Token 类 ([tokenizer.py L30-L38](file:///d:/trae-bz/TraeProjects/20028/tokenizer.py#L30-L38))
表示一个词法单元，包含类型、值、起始位置和结束位置。

### 3. LexRule 类 ([tokenizer.py L41-L57](file:///d:/trae-bz/TraeProjects/20028/tokenizer.py#L41-L57))
定义词法规则，包含规则名称、正则表达式、优先级、是否跳过等属性。

### 4. LexError 类 ([tokenizer.py L60-L69](file:///d:/trae-bz/TraeProjects/20028/tokenizer.py#L60-L69))
词法错误异常，包含错误信息、位置和违规字符。

### 5. Tokenizer 类 ([tokenizer.py L72-L232](file:///d:/trae-bz/TraeProjects/20028/tokenizer.py#L72-L232))
词法分析器核心，负责将输入文本转换为Token流。

### 6. LexerGenerator 类 ([tokenizer.py L235-L247](file:///d:/trae-bz/TraeProjects/20028/tokenizer.py#L235-L247))
词法分析器生成器，提供API让用户定义规则并生成Tokenizer实例。

---

## 二、设计原理详解

### 1. 最长匹配优先 (Longest Match First)

**实现位置**：[tokenizer.py L78-L103](file:///d:/trae-bz/TraeProjects/20028/tokenizer.py#L78-L103)

```python
def _try_match(self, text: str, pos: int, text_is_complete: bool = True):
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
```

**原理说明**：
- 在当前位置尝试所有规则的正则表达式
- 记录匹配长度最长的结果
- 例如，输入 `==` 时：
  - `OP_EQ (==)` 匹配长度为2
  - `OP_ASSIGN (=)` 匹配长度为1
  - 最终选择 `OP_EQ`，因为它匹配更长

**示例验证**：
```
输入: "== = <= <"
输出: OP_EQ('=='), OP_ASSIGN('='), OP_LE('<='), OP_LT('<')
```

---

### 2. 优先级裁决 (Priority Resolution)

**实现位置**：[tokenizer.py L92-L103](file:///d:/trae-bz/TraeProjects/20028/tokenizer.py#L92-L103)

```python
elif matched_length == best_length and best_rule is not None:
    if rule.priority > best_rule.priority:
        best_match = matched_text
        best_rule = rule
```

**原理说明**：
- 当多个规则匹配长度相同时，比较优先级
- 优先级高的规则获胜
- 规则在Tokenizer初始化时按优先级排序：`sorted(rules, key=lambda r: (-r.priority, r.name))`

**关键字优先于标识符的实现**：
```python
gen.add_rule('KW_IF', r'if', priority=100)      # 关键字优先级高
gen.add_rule('IDENTIFIER', r'[a-zA-Z_][a-zA-Z0-9_]*', priority=10)  # 标识符优先级低
```

**示例验证**：
```
输入: "if ifElse ifx"
输出: KW_IF('if'), IDENTIFIER('ifElse'), IDENTIFIER('ifx')
```
- `if` 同时匹配 `KW_IF` 和 `IDENTIFIER`，长度都是2
- 由于 `KW_IF` 优先级(100) > `IDENTIFIER` 优先级(10)，所以选择 `KW_IF`

---

### 3. 高效匹配：无需回溯

**实现位置**：[tokenizer.py L105-L130](file:///d:/trae-bz/TraeProjects/20028/tokenizer.py#L105-L130)

```python
def _tokenize_iter(self, text: str) -> Generator[Token, None, None]:
    pos = 0
    n = len(text)
    current_pos = Position()

    while pos < n:
        result = self._try_match(text, pos, text_is_complete=True)
        if result is None:
            raise LexError(...)

        rule, matched_text, new_pos, _ = result
        # ... 处理Token
        pos = new_pos  # 直接前进到匹配结束位置
```

**原理说明**：
- **贪心算法**：每次在当前位置找到最长匹配后，直接前进到该匹配的结束位置
- **无需回溯**：因为最长匹配原则保证了这是正确的选择
- **时间复杂度**：O(n)，每个字符只被处理一次
- **避免回溯的关键**：
  1. 所有规则在同一位置并行尝试
  2. 选择最长匹配后直接前进
  3. 不需要尝试其他可能的匹配路径

**对比回溯式方法**：
- 回溯式：匹配失败后回退位置，尝试其他规则，可能导致O(n²)复杂度
- 我们的方法：一次扫描，线性时间，效率更高

---

### 4. 行列位置跟踪

**实现位置**：[tokenizer.py L12-L21](file:///d:/trae-bz/TraeProjects/20028/tokenizer.py#L12-L21)

```python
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
```

**原理说明**：
- **换行处理**：
  - `\n` (LF)：行号+1，列号重置为1
  - `\r` (CR)：列号重置为1（兼容老式Mac格式）
  - `\r\n` (CRLF)：先处理`\r`（列号=1），再处理`\n`（行号+1，列号=1）
- **普通字符**：列号+1
- **全局偏移**：每个字符都+1

**位置记录**：
```python
start_pos = current_pos.copy()  # 匹配前记录起始位置
current_pos.advance(matched_text)  # 更新位置
end_pos = current_pos.copy()  # 匹配后记录结束位置
```

**示例验证**：
```
输入: "line1\nline2\r\nline3"
输出:
  IDENTIFIER 'line1' at line 1:1
  IDENTIFIER 'line2' at line 2:1
  IDENTIFIER 'line3' at line 3:1
```

---

### 5. 词法错误报告

**实现位置**：[tokenizer.py L107-L113](file:///d:/trae-bz/TraeProjects/20028/tokenizer.py#L107-L113)

```python
result = self._try_match(text, pos, text_is_complete=True)
if result is None:
    raise LexError(
        "Unexpected character",
        current_pos.copy(),
        text[pos]
    )
```

**原理说明**：
- 当 `_try_match` 返回 `None` 时，表示没有任何规则能匹配当前位置
- 立即抛出 `LexError` 异常，包含：
  1. 错误信息："Unexpected character"
  2. 当前位置：精确的行号和列号
  3. 违规字符：导致错误的字符

**错误格式**：
```
LexicalError at line 1, column 5: Unexpected character, offending character: '$'
```

**流式输入的错误处理**：
- 只有在明确到达EOF且缓冲区中仍有无法匹配的字符时才报错
- 避免在缓冲区不完整时误报错误

---

### 6. 流式输入支持

**实现位置**：[tokenizer.py L132-L232](file:///d:/trae-bz/TraeProjects/20028/tokenizer.py#L132-L232)

#### 核心设计

**缓冲策略**：
```python
min_buffer_size = 1024  # 最小缓冲区大小

while True:
    # 缓冲区不足时先读取更多数据
    if not eof_reached and len(buffer) - pos < min_buffer_size:
        _read_next_chunk()
        continue
    
    # 缓冲区足够时才进行匹配
    while pos < len(buffer):
        remaining = len(buffer) - pos
        if not eof_reached and remaining < min_buffer_size:
            break  # 剩余不足，需要更多数据
        
        result = self._try_match(buffer, pos, text_is_complete=eof_reached)
        # ... 处理匹配结果
```

**支持三种输入形式**：
1. **字符串**：直接作为单块输入
2. **生成器**：通过 `yield` 逐块产生数据
3. **回调函数**：调用函数获取下一块数据，返回 `None` 表示结束

#### 关键技术点

**1. 预读缓冲**：
- 维护至少1024字节的缓冲区
- 确保多行注释、长字符串等能够完整匹配
- 避免因缓冲区不足导致的错误匹配

**2. 边界检测**：
```python
needs_more = (not text_is_complete) and (pos + best_length) == len(text)
```
- 当匹配恰好到达缓冲区末尾时，标记为需要更多数据
- 防止将跨越块边界的Token错误截断

**3. EOF处理**：
- 到达EOF后，`text_is_complete=True`
- 此时可以正确处理缓冲区末尾的Token
- 如果仍有无法匹配的字符，才报告错误

**4. 缓冲区管理**：
- 读取新块前，将缓冲区截断为未处理部分
- 避免内存无限增长
- 处理大文件时内存占用稳定

#### 流式输入的优势
1. **内存效率**：不需要将整个文件加载到内存
2. **实时处理**：可以边接收数据边分词
3. **网络友好**：适用于socket、管道等流式数据源
4. **大文件支持**：可以处理GB级别的文件

---

## 三、示例语言词法规则

### 规则定义位置：[example_language.py L4-L58](file:///d:/trae-bz/TraeProjects/20028/example_language.py#L4-L58)

### 规则分类

#### 1. 跳过规则 (Skip Rules)
```python
gen.add_skip_rule(r'[ \t]+')           # 空白字符
gen.add_skip_rule(r'//[^\n]*')         # 单行注释
gen.add_skip_rule(r'/\*[\s\S]*?\*/')   # 多行注释
gen.add_skip_rule(r'\r?\n')            # 换行符
```

#### 2. 关键字 (Keywords) - 优先级100
```python
gen.add_rule('KW_IF', r'if', priority=100)
gen.add_rule('KW_ELSE', r'else', priority=100)
gen.add_rule('KW_WHILE', r'while', priority=100)
gen.add_rule('KW_FOR', r'for', priority=100)
gen.add_rule('KW_RETURN', r'return', priority=100)
gen.add_rule('KW_FUNC', r'func', priority=100)
gen.add_rule('KW_TRUE', r'true', priority=100)
gen.add_rule('KW_FALSE', r'false', priority=100)
```

#### 3. 标识符 (Identifier) - 优先级10
```python
gen.add_rule('IDENTIFIER', r'[a-zA-Z_][a-zA-Z0-9_]*', priority=10)
```

#### 4. 字面量 (Literals)
```python
# 浮点数 - 优先级按具体程度递减
gen.add_rule('NUMBER_FLOAT', r'\d+\.\d+([eE][+-]?\d+)?', priority=100)
gen.add_rule('NUMBER_FLOAT', r'\d+\.\d+', priority=50)
# 整数
gen.add_rule('NUMBER_INT', r'0[xX][0-9a-fA-F]+', priority=50)  # 十六进制
gen.add_rule('NUMBER_INT', r'\d+', priority=10)                # 十进制
# 字符串 - 支持转义字符
gen.add_rule('STRING', r'"(?:[^"\\]|\\.)*"', priority=50)
```

#### 5. 运算符 (Operators) - 长运算符优先级更高
```python
gen.add_rule('OP_PLUS', r'\+=', priority=50)    # += 比 + 优先级高
gen.add_rule('OP_EQ', r'==', priority=50)       # == 比 = 优先级高
gen.add_rule('OP_LE', r'<=', priority=50)       # <= 比 < 优先级高
# ... 更多运算符
gen.add_rule('OP_PLUS', r'\+', priority=10)
gen.add_rule('OP_ASSIGN', r'=', priority=10)
gen.add_rule('OP_LT', r'<', priority=10)
```

#### 6. 分隔符 (Delimiters)
```python
gen.add_rule('LPAREN', r'\(')      # (
gen.add_rule('RPAREN', r'\)')      # )
gen.add_rule('LBRACE', r'\{')      # {
gen.add_rule('RBRACE', r'\}')      # }
gen.add_rule('COMMA', r',')        # ,
gen.add_rule('SEMICOLON', r';')    # ;
```

---

## 四、使用示例

### 基本使用
```python
from tokenizer import LexerGenerator

# 1. 创建生成器
gen = LexerGenerator()

# 2. 定义规则
gen.add_skip_rule(r'[ \t]+')
gen.add_rule('NUMBER', r'\d+', priority=10)
gen.add_rule('IDENTIFIER', r'[a-zA-Z_]\w*', priority=5)

# 3. 生成词法分析器
lexer = gen.generate()

# 4. 分词
tokens = lexer.tokenize("x = 42")
for tok in tokens:
    print(tok)
```

### 流式使用
```python
# 从生成器读取
def data_generator():
    yield "x = "
    yield "42"
    yield " + "
    yield "100"

for tok in lexer.tokenize_stream(data_generator()):
    print(tok)

# 从回调函数读取
def read_chunk():
    # 从文件、网络等读取数据
    return f.read(1024) or None

for tok in lexer.tokenize_stream(read_chunk):
    print(tok)
```

---

## 五、关键算法总结

| 特性 | 实现方式 | 时间复杂度 |
|------|----------|------------|
| 最长匹配 | 遍历所有规则，记录最长匹配 | O(k)，k为规则数 |
| 优先级裁决 | 相同长度时比较优先级字段 | O(1) |
| 无回溯匹配 | 贪心前进，匹配后直接移动指针 | O(n) |
| 行列跟踪 | 逐字符更新行号列号 | O(n) |
| 流式处理 | 预读缓冲 + 边界检测 | O(n)，内存O(buffer) |

---

## 六、扩展建议

1. **Unicode支持**：修改正则表达式支持Unicode标识符
2. **更多Token类型**：添加运算符、注释等的位置记录
3. **错误恢复**：遇到错误时跳过当前行继续分词
4. **性能优化**：将常用规则的正则表达式合并，减少匹配次数
5. **DFA生成**：将所有正则表达式合并为一个DFA，进一步提高匹配速度
