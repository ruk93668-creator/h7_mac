"""Pure offline parser; no repository, hardware or historical CLI side effects."""


import collections


import hashlib


import json


import re


from dataclasses import dataclass


PUNCT = tuple(sorted(('>>=', '<<=', '...', '->', '++', '--', '<<', '>>', '<=', '>=',
    '==', '!=', '&&', '||', '*=', '/=', '%=', '+=', '-=', '&=', '^=', '|=', '##',
    '<:', ':>', '<%', '%>', '%:', '%:%:', '[', ']', '(', ')', '{', '}', '.', '&',
    '*', '+', '-', '~', '!', '/', '%', '<', '>', '^', '|', '?', ':', ';', '=', ',', '#'),
    key=lambda value: (-len(value), value)))


UCN = re.compile(r'\\(?:u[0-9a-fA-F]{4}|U[0-9a-fA-F]{8})')


TRIGRAPH = re.compile(r'\?\?[=/\'()!<>-]')


IDENT_START = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_'


IDENT_CONT = IDENT_START + '0123456789'


DIAGNOSTIC = {'__LINE__', 'configASSERT', 'LWIP_ASSERT', 'LWIP_ERROR',
              'LWIP_PLATFORM_ASSERT', 'assert_param', 'assert'}


class ParseError(ValueError):
    pass


@dataclass(frozen=True)
class Token:
    kind: str
    text: str
    start: int
    end: int
    physical_line: int
    pp_line: int
    separated: bool


def sha(data):
    return hashlib.sha256(data).hexdigest()


def serial_sha(value):
    return sha(json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))


def decode_source(data):
    if b'\0' in data:
        raise ParseError('NUL is not accepted in C input')
    if data.startswith(b'\xef\xbb\xbf'):
        return data.decode('utf-8-sig'), 'utf-8-bom'
    try:
        return data.decode('utf-8'), 'utf-8'
    except UnicodeDecodeError:
        return data.decode('gb18030'), 'gb18030'


def splice_lines(source):
    # Trigraph interpretation is compiler-option dependent; never assume a mode.
    if TRIGRAPH.search(source):
        raise ParseError('trigraph input requires an explicit compiler-mode audit')
    source = source.replace('\r\n', '\n').replace('\r', '\n')
    chars = []
    lines = []
    physical = 1
    index = 0
    splices = 0
    while index < len(source):
        if source.startswith('\\\n', index):
            index += 2
            physical += 1
            splices += 1
            continue
        char = source[index]
        chars.append(char)
        lines.append(physical)
        physical += char == '\n'
        index += 1
    return ''.join(chars), lines, splices


def lex(data):
    source, encoding = decode_source(data)
    text, physical_lines, splices = splice_lines(source)
    tokens = []
    line_tokens = []
    comments = collections.Counter()
    comment_chars = 0
    index = 0
    pp_line = 1
    separated = False
    while index < len(text):
        char = text[index]
        if char in ' \t\v\f\n':
            separated = True
            if char == '\n':
                pp_line += 1
                line_tokens = []
            index += 1
            continue
        if text.startswith('//', index):
            end = text.find('\n', index + 2)
            end = len(text) if end < 0 else end
            comments['line'] += 1
            comment_chars += end - index
            separated = True
            index = end
            continue
        if text.startswith('/*', index):
            end = text.find('*/', index + 2)
            if end < 0:
                raise ParseError('unterminated block comment at physical line ' + str(physical_lines[index]))
            end += 2
            # Do not infer compiler handling of newline-bearing comments in directives.
            # Such input is rejected rather than recorded as equivalent.
            if '\n' in text[index:end] and line_tokens and line_tokens[0].text in ('#', '%:'):
                raise ParseError('multiline directive comment requires compiler preprocessing')
            comments['block'] += 1
            comment_chars += end - index
            separated = True
            index = end
            continue
        start = index
        kind = None
        # A header-name is a preprocessing token: spaces inside <...> are significant.
        include = (len(line_tokens) == 2 and line_tokens[0].text in ('#', '%:')
                   and line_tokens[1].text in ('include', 'include_next', 'import'))
        if include and char == '<':
            end = text.find('>', index + 1)
            if end < 0 or '\n' in text[index:end]:
                raise ParseError('unterminated angle header-name')
            index = end + 1
            kind = 'HEADER'
        if kind is None:
            literal = next((prefix for prefix in ('u8', 'u', 'U', 'L', '')
                            if text.startswith(prefix, index) and index + len(prefix) < len(text)
                            and text[index + len(prefix)] in ('"', "'")), None)
            if literal is not None:
                quote = text[index + len(literal)]
                index += len(literal) + 1
                while index < len(text):
                    if text[index] == '\n':
                        raise ParseError('unescaped newline in literal')
                    if text[index] == '\\':
                        if index + 1 >= len(text):
                            raise ParseError('unfinished literal escape')
                        index += 2
                        continue
                    if text[index] == quote:
                        index += 1
                        break
                    index += 1
                else:
                    raise ParseError('unterminated literal')
                kind = 'STRING' if quote == '"' else 'CHAR'
        if kind is None and (char in IDENT_START or UCN.match(text, index)):
            while index < len(text):
                if text[index] in IDENT_CONT:
                    index += 1
                    continue
                universal = UCN.match(text, index)
                if universal:
                    index = universal.end()
                    continue
                break
            kind = 'IDENT'
        if kind is None and (char in '0123456789' or
                             (char == '.' and index + 1 < len(text) and text[index + 1] in '0123456789')):
            # C preprocessing numbers include exponent signs and are maximal-munch tokens.
            index += 1
            while index < len(text):
                current = text[index]
                if current in IDENT_CONT + '.':
                    index += 1
                    continue
                universal = UCN.match(text, index)
                if universal:
                    index = universal.end()
                    continue
                if current in '+-' and text[index - 1] in 'eEpP':
                    index += 1
                    continue
                break
            kind = 'PP_NUMBER'
        if kind is None:
            punctuator = next((p for p in PUNCT if text.startswith(p, index)), None)
            if punctuator is None:
                raise ParseError('unsupported preprocessing character at physical line ' +
                                 str(physical_lines[index]) + ': ' + repr(char))
            index += len(punctuator)
            kind = 'PUNCT'
        token = Token(kind, text[start:index], start, index, physical_lines[start], pp_line,
                      bool(tokens) and separated)
        tokens.append(token)
        line_tokens.append(token)
        separated = False
    return {'tokens': tokens, 'comments': dict(comments), 'comment_characters': comment_chars,
            'encoding': encoding, 'splices': splices}


def directives(tokens):
    grouped = collections.defaultdict(list)
    for token in tokens:
        grouped[token.pp_line].append(token)
    result = []
    directive_lines = set()
    for pp_line, line in grouped.items():
        if line[0].text not in ('#', '%:'):
            continue
        directive_lines.add(pp_line)
        if len(line) > 1 and line[1].kind != 'IDENT':
            raise ParseError('non-identifier directive requires compiler preprocessing')
        name = line[1].text if len(line) > 1 else ''
        if name == 'line':
            raise ParseError('#line requires compiler location mapping')
        item = {'name': name, 'tokens': [(t.kind, t.text) for t in line]}
        if name == 'define':
            if len(line) < 3 or line[2].kind != 'IDENT':
                raise ParseError('malformed #define')
            item['macro_name'] = line[2].text
            item['function_like'] = (len(line) > 3 and line[3].text == '(' and
                                     line[3].start == line[2].end)
        result.append(item)
    return result, directive_lines


def model(data):
    item = lex(data)
    tokens = item['tokens']
    ds, directive_lines = directives(tokens)
    # Gap presence also preserves stringification: STR(a+b) differs from STR(a + b).
    item['model'] = {'tokens': [(t.kind, t.text) for t in tokens],
                     'intertoken_whitespace': [t.separated for t in tokens[1:]],
                     'directives': ds}
    item['diagnostics'] = [{'symbol': t.text, 'physical_line': t.physical_line,
                            'in_directive': t.pp_line in directive_lines}
                           for t in tokens if t.kind == 'IDENT' and t.text in DIAGNOSTIC]
    item['token_hash'] = serial_sha(item['model']['tokens'])
    item['directive_hash'] = serial_sha(ds)
    item['gap_hash'] = serial_sha(item['model']['intertoken_whitespace'])
    return item


def equivalent(left, right):
    try:
        return model(left.encode('utf-8'))['model'] == model(right.encode('utf-8'))['model']
    except ParseError:
        return False


def selftests():
    tests = [
        ('ordinary_comments', 'int f(void) { return 1; }', '/*职责*/ int f(void) { //说明\n return 1; }', True),
        ('literal_comment_markers', 'char *p = "a/*b*/\\\"//c";', 'char *p = "a/*b*/\\\"//c"; //说明', True),
        ('phase2_identifier_splice', 'int va\\\nlue;', 'int value;', True),
        ('pp_number_maximal_munch', 'double x=1e+2;', 'double x=1 e +2;', False),
        ('punctuator_maximal_munch', 'a++;', 'a+ +;', False),
        ('function_macro_adjacency', '#define F(x) x\n', '#define F (x) x\n', False),
        ('directive_boundary', '#define X 1\nint y;', '#define X 1 int y;\n', False),
        ('angle_header_payload', '#include <a b.h>\n', '#include <a  b.h>\n', False),
        ('stringification_gap', 'STR(a+b)', 'STR(a + b)', False),
        ('multiline_directive_comment_fail_closed', '#define A 1 /*\n说明*/ + 2\n', '#define A 1 + 2\n', False),
        ('unterminated_comment_fail_closed', 'int x;', 'int x; /*', False),
        ('literal_payload_change', 'char *p="a";', 'char *p="b";', False),
    ]
    result = []
    for name, left, right, expected in tests:
        actual = equivalent(left, right)
        result.append({'name': name, 'expected_equivalent': expected, 'actual_equivalent': actual,
                       'status': 'PASS' if actual == expected else 'FAIL'})
    return result
