"""离线核对注释整改：C记号、指令边界、宏相邻关系与受保护输入。"""
import argparse
import collections
import datetime
import hashlib
import json
import pathlib
import re
import subprocess
import sys
from dataclasses import dataclass

ROOT = pathlib.Path(__file__).resolve().parents[4]
BASE = '85353f47c2ded5f393ef2f3c9b7eeb5128d6b6eb'
M0 = 'e7c4e2904418d652e4972f772b556ae71367b6d4'
BRANCH = 'codex/ethernet-network-comments'
ORIGINAL = pathlib.Path('D:/32/STM32H7/h7_mac_wk')
M0_ROOT = ORIGINAL / 'output/ethernet_main_integration_m0_20261205'
BUSY_ROOT = ORIGINAL / 'output/udp_controller_busy_work_20261204'
CLASSIFICATION = ROOT / 'Docs/Ethernet/CommentReview_20261205/FILE_SCOPE.json'
OUT = ROOT / 'Docs/Ethernet/CommentReview_20261205/Evidence'
RTE = ORIGINAL / 'MDK-ARM/RTE/_h7_mac_CM7/RTE_Components.h'
RTE_SHA = '270b61dded9e5eeb243f633224ced83b1c81bc11f38abf5bc68e9d03d072ba8d'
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


def git(*args, cwd=ROOT):
    return subprocess.check_output(['git', '-c', 'safe.directory=' + str(cwd).replace('\\', '/'),
                                   *args], cwd=cwd)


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


def eol(data):
    return {'crlf': data.count(b'\r\n'), 'lf_only': data.count(b'\n') - data.count(b'\r\n'),
            'cr_only': data.count(b'\r') - data.count(b'\r\n'),
            'trailing_newline': data.endswith((b'\n', b'\r'))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=pathlib.Path, default=OUT / 'TOKEN_EQUIVALENCE.json')
    args = parser.parse_args()
    output = args.output if args.output.is_absolute() else ROOT / args.output
    output = output.resolve()
    if output.parent != OUT.resolve() or output.exists():
        parser.error('only a new Evidence JSON path is allowed; existing evidence is never overwritten')
    report = {'status': 'FAIL', 'scope': 'COMMENT_ONLY_OFFLINE_LEXICAL_VERIFICATION', 'baseline': BASE,
        'generated_at_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'checks': [],
        'selftests': selftests(), 'files': [], 'errors': [], 'build': 'NOT_RUN', 'hardware': 'NOT_RUN',
        'limitations': ['This is a fail-closed C99 preprocessing-token checker, not a compiler or full C parser.',
            'Trigraphs, #line, multiline directive comments and unsupported non-ASCII tokens fail closed.',
            'Macro-definition __LINE__ positions are recorded; expansion uses the invocation location.',
            'Root must separately compare actual compiler preprocessing and Flash load data.']}
    def check(name, condition, actual):
        report['checks'].append({'name': name, 'status': 'PASS' if condition else 'FAIL', 'actual': actual})
        if not condition:
            report['errors'].append(name)
    try:
        check('lexer_selftests', all(t['status'] == 'PASS' for t in report['selftests']),
              {'cases': len(report['selftests']), 'passed': sum(t['status'] == 'PASS' for t in report['selftests'])})
        classification_bytes = CLASSIFICATION.read_bytes()
        classification = json.loads(classification_bytes.decode('utf-8'))
        allowlist = [r['path'] for r in classification['records'] if r['production_ch']]
        report['allowlist'] = {'path': str(CLASSIFICATION), 'sha256': sha(classification_bytes),
                               'production_files': len(allowlist)}
        check('frozen_54_file_allowlist', len(allowlist) == len(set(allowlist)) == 54,
              {'files': len(allowlist)})
        initial = {name: sha((ROOT / name).read_bytes()) for name in allowlist}
        changes = []
        diagnostic_changes = []
        for name in allowlist:
            previous = git('show', BASE + ':' + name)
            current = (ROOT / name).read_bytes()
            before, after = model(previous), model(current)
            tokens_same = before['model']['tokens'] == after['model']['tokens']
            gaps_same = before['model']['intertoken_whitespace'] == after['model']['intertoken_whitespace']
            directives_same = before['model']['directives'] == after['model']['directives']
            before_d = [d for d in before['diagnostics'] if not d['in_directive']]
            after_d = [d for d in after['diagnostics'] if not d['in_directive']]
            diagnostic_same = before_d == after_d
            if not diagnostic_same:
                diagnostic_changes.append(name)
            old_eol, new_eol = eol(previous), eol(current)
            style_same = ((bool(old_eol['crlf']), bool(old_eol['lf_only']), bool(old_eol['cr_only']), old_eol['trailing_newline']) ==
                          (bool(new_eol['crlf']), bool(new_eol['lf_only']), bool(new_eol['cr_only']), new_eol['trailing_newline']))
            row = {'path': name, 'changed': previous != current,
                'before_sha256': sha(previous), 'after_sha256': sha(current),
                'tokens_equal': tokens_same, 'token_count': len(before['tokens']),
                'before_token_sha256': before['token_hash'], 'after_token_sha256': after['token_hash'],
                'preprocessing_directives_equal': directives_same,
                'directive_count': len(before['model']['directives']),
                'before_directive_sha256': before['directive_hash'], 'after_directive_sha256': after['directive_hash'],
                'intertoken_whitespace_equal': gaps_same, 'before_gap_sha256': before['gap_hash'], 'after_gap_sha256': after['gap_hash'],
                'before_comments': before['comments'], 'after_comments': after['comments'],
                'before_comment_characters': before['comment_characters'], 'after_comment_characters': after['comment_characters'],
                'before_encoding': before['encoding'], 'after_encoding': after['encoding'],
                'before_eol': old_eol, 'after_eol': new_eol, 'eol_style_preserved': style_same,
                'before_line_splices': before['splices'], 'after_line_splices': after['splices'],
                'before_diagnostics': before['diagnostics'], 'after_diagnostics': after['diagnostics'],
                'diagnostic_invocation_lines_equal': diagnostic_same}
            report['files'].append(row)
            if row['changed']:
                changes.append(name)
            if not (tokens_same and gaps_same and directives_same and style_same and before['encoding'] == after['encoding']):
                report['errors'].append('file equivalence: ' + name)
        check('all_54_effective_tokens', all(r['tokens_equal'] for r in report['files']), len(report['files']))
        check('all_directive_boundaries_and_macro_adjacency', all(r['preprocessing_directives_equal'] and r['intertoken_whitespace_equal'] for r in report['files']), len(report['files']))
        check('diagnostic_invocation_lines_preserved', not diagnostic_changes, diagnostic_changes)
        check('encoding_and_eol_preserved', all(r['eol_style_preserved'] and r['before_encoding'] == r['after_encoding'] for r in report['files']), len(report['files']))
        tracked = [x.decode('utf-8') for x in git('diff', '--name-only', '-z', BASE).split(b'\0') if x]
        permitted_docs = 'Docs/Ethernet/CommentReview_20261205/'
        forbidden = [name for name in tracked if name not in allowlist and not name.startswith(permitted_docs)]
        check('no_forbidden_tracked_changes', not forbidden, forbidden)
        check('correct_worktree_branch', git('branch', '--show-current').decode().strip() == BRANCH,
              git('branch', '--show-current').decode().strip())
        check('user_rte_preserved', sha(RTE.read_bytes()) == RTE_SHA, {'path': str(RTE), 'sha256': sha(RTE.read_bytes())})
        branch_rows = []
        for branch, expected, folder in [('codex/ethernet-main-integration-m0', M0, M0_ROOT),
                                         ('codex/ethernet-udp-acceptance-busy-fix', BASE, BUSY_ROOT)]:
            actual = git('rev-parse', 'refs/heads/' + branch).decode().strip()
            dirty = git('status', '--porcelain=v1', '--untracked-files=normal', cwd=folder).decode('utf-8')
            branch_rows.append({'branch': branch, 'expected': expected, 'actual': actual,
                                'worktree': str(folder), 'status_porcelain': dirty})
        check('frozen_source_branches_preserved', all(r['actual'] == r['expected'] and not r['status_porcelain'] for r in branch_rows), branch_rows)
        check('source_stable_during_verification', initial == {name: sha((ROOT / name).read_bytes()) for name in allowlist}, len(initial))
        report['changed_production_files'] = changes
        report['summary'] = {'scope_files': len(allowlist), 'changed_files': len(changes),
            'tokens': sum(r['token_count'] for r in report['files']),
            'directives': sum(r['directive_count'] for r in report['files']),
            'before_comments': sum(sum(r['before_comments'].values()) for r in report['files']),
            'after_comments': sum(sum(r['after_comments'].values()) for r in report['files']),
            'diagnostic_line_change_files': diagnostic_changes}
    except Exception as exc:
        report['errors'].append(type(exc).__name__ + ': ' + str(exc))
    report['tool_sha256'] = sha(pathlib.Path(__file__).read_bytes())
    report['status'] = 'PASS' if not report['errors'] else 'FAIL'
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    print(json.dumps({'status': report['status'], 'summary': report.get('summary'),
                      'errors': report['errors'], 'selftests': report['selftests'], 'output': str(output)}, ensure_ascii=False))
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
