"""Private TeX project import, exact edits, isolated builds and structural observations."""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import tempfile

from .isolation import execute, regular_bytes

_TEXT = {'.tex', '.bib', '.bst', '.sty', '.cls', '.clo', '.def', '.bbx', '.cbx', '.lbx',
         '.bbl', '.tikz', '.pgf', '.pdf_tex', '.csv', '.tsv', '.dat', '.txt', '.ltx', '.cfg'}
_ASSETS = {'.pdf', '.png', '.jpg', '.jpeg', '.eps', '.ps', '.svg', '.otf', '.ttf', '.icc'}
_MEDIA = ['.pdf', '.png', '.jpg', '.jpeg', '.eps', '.svg']
_LIMIT = 64 * 1024 * 1024
_BUNDLE_LIMIT = 12 * 1024 * 1024
_DEP = re.compile(r'\\(input|include|subfile|includegraphics\*?|includepdf|'
                  r'addbibresource|bibliography|bibliographystyle|documentclass|LoadClass|'
                  r'usepackage|RequirePackage|lstinputlisting|VerbatimInput)\s*'
                  r'(?:\[[^\]]*\]\s*)?\{([^{}]*)\}')
# These guards compare actual declaration text and register assignments. TeX
# expansion is programmable, so reviewers also inspect the whole source diff.
_LAYOUT = re.compile(r'\\(?:geometry|newgeometry|restoregeometry|fontsize|linespread|'
                     r'setstretch|documentclass|usepackage|RequirePackage|pagestyle|thispagestyle|'
                     r'setlength|addtolength|vspace|hspace|enlargethispage|'
                     r'changefontsizes|setmainfont|renewgeometry|scalebox|resizebox|'
                     r'pagebreak|nopagebreak|linebreak|nolinebreak)'
                     r'(?![A-Za-z@])\*?\s*(?:\[[^\]]*\]\s*)?'
                     r'(?:\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}\s*){0,3}')
_FONT_OR_PAGE = re.compile(r'\\(?:tiny|scriptsize|footnotesize|small|normalsize|large|Large|'
                          r'LARGE|huge|Huge|selectfont|singlespacing|onehalfspacing|doublespacing|'
                          r'flushbottom|raggedbottom|newpage|clearpage|cleardoublepage|'
                          r'onecolumn|twocolumn|sloppy|fussy)(?![A-Za-z@])')
_DIMEN = (r'baselineskip|baselinestretch|arraystretch|jot|parskip|parindent|hsize|vsize|'
          r'linewidth|columnwidth|textwidth|textheight|paperwidth|paperheight|'
          r'pdfpagewidth|pdfpageheight|hoffset|voffset|topmargin|oddsidemargin|'
          r'evensidemargin|headheight|headsep|footskip|columnsep|lineskip|lineskiplimit|'
          r'abovedisplayskip|belowdisplayskip|abovedisplayshortskip|belowdisplayshortskip|'
          r'topsep|partopsep|itemsep|parsep|floatsep|textfloatsep|intextsep|'
          r'clubpenalty|widowpenalty|tolerance|pretolerance|emergencystretch')
_GLUE = r'[+-]?\s*(?:\d+(?:[.,]\d*)?|[.,]\d+)\s*(?:true\s*)?(?:[A-Za-z]+|\\[A-Za-z@]+)?'
_ASSIGNMENT = re.compile(r'\\(?:' + _DIMEN + r'|vskip|hskip|kern|mkern)(?![A-Za-z@])'
                         r'(?:\s*(?:=|by)?\s*(?:' + _GLUE + r'|\\[A-Za-z@]+)'
                         r'(?:\s*(?:plus|minus)\s*' + _GLUE + r')*)?')
_REDEFINE = re.compile(r'\\(?:renewcommand|providecommand|newcommand|def|gdef|edef|xdef)\*?'
                       r'\s*\{?\s*\\(?:' + _DIMEN +
                       r'|tiny|scriptsize|footnotesize|small|normalsize|large|Large|LARGE|huge|Huge)'
                       r'(?![A-Za-z@])\s*\}?\s*\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}')
_LAYOUT_ENV = re.compile(r'\\(?:begin|end)\s*\{(?:spacing|singlespace|onehalfspace|doublespace|'
                         r'multicols\*?|small|footnotesize|scriptsize|tiny)\}(?:\s*\{[^{}]*\})?')
_ENGINES = {'pdflatex', 'xelatex', 'lualatex'}


def _plaintext(path: Path) -> str:
    return regular_bytes(path, _BUNDLE_LIMIT).decode('utf-8')


def _uncomment(source: str) -> str:
    return re.sub(r'(?<!\\)%[^\n]*', '', source)


def _path(tree: Path, name: str) -> Path:
    if not isinstance(name, str):
        raise ValueError('A manuscript path must be a string.')
    relative = PurePosixPath(name)
    if (not relative.parts or relative.is_absolute() or '\\' in name or
            any(part.startswith('.') for part in relative.parts) or
            any(ord(c) < 32 for c in name) or name.startswith('-')):
        raise ValueError(f'Unsafe manuscript path: {name!r}')
    path = tree / relative
    check = path
    while check != tree:
        if check.is_symlink():
            raise ValueError(f'Symbolic links are unsupported: {name}')
        check = check.parent
    return path


def _source_paths(tree: Path):
    for directory, names, files in os.walk(tree):
        names[:] = sorted(name for name in names if not name.startswith('.'))
        for name in names:
            if (Path(directory) / name).is_symlink():
                raise ValueError('Symbolic link in manuscript tree.')
        for name in sorted(files):
            if name.startswith('.') or Path(name).suffix.lower() not in _TEXT | _ASSETS:
                continue
            yield _path(tree, (Path(directory) / name).relative_to(tree).as_posix())


def _references(source: Path, root: Path) -> list[Path]:
    data = _uncomment(_plaintext(source))
    graphic_dirs = [root]
    for block in re.findall(r'\\graphicspath\s*\{((?:\s*\{[^{}]*\}\s*)+)\}', data):
        for raw in re.findall(r'\{([^{}]*)\}', block):
            if raw and raw != './':
                graphic_dirs.append(_path(root, raw.rstrip('/')))
    links: list[Path] = []
    dependencies = _DEP.findall(data)
    dependencies += [('input', raw) for raw in re.findall(r'\\input[ \t]+([^{}\\%\s]+)', data)]
    for folder, name in re.findall(r'\\(?:sub)?import\s*\{([^{}]+)\}\s*\{([^{}]+)\}', data):
        if '\\' not in folder + name and '#' not in folder + name:
            dependencies.append(('input', str(PurePosixPath(folder) / name)))
    for command, argument in dependencies:
        if command in {'input', 'include', 'subfile'}:
            suffixes = ['', '.tex']
        elif command.startswith('includegraphics') or command == 'includepdf':
            suffixes = ['', *_MEDIA]
        elif command in {'documentclass', 'LoadClass'}:
            suffixes = ['.cls']
        elif command in {'usepackage', 'RequirePackage'}:
            suffixes = ['.sty']
        elif command in {'addbibresource', 'bibliography'}:
            suffixes = ['', '.bib']
        elif command == 'bibliographystyle':
            suffixes = ['.bst']
        else:
            suffixes = ['']
        for raw in argument.split(','):
            raw = raw.strip()
            if not raw or '\\' in raw or '#' in raw:
                continue
            dirs = [root, source.parent]
            if command.startswith('includegraphics'):
                dirs += graphic_dirs
            for directory in dirs:
                for suffix in suffixes:
                    rel = (directory.relative_to(root) / (raw + suffix)).as_posix()
                    candidate = _path(root, rel)
                    if candidate.is_file() and candidate.suffix.lower() in _TEXT | _ASSETS:
                        links.append(candidate)
                        break
                else:
                    continue
                break
    return links


def _empty_stage(dest: Path):
    dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if dest.is_symlink() or (dest.exists() and (not dest.is_dir() or any(dest.iterdir()))):
        raise ValueError(f'Destination must be new or empty: {dest.name}')
    return tempfile.TemporaryDirectory(prefix='.tamps-stage-', dir=dest.parent)


def import_project(entry: Path, dest: Path, source_root: Path | None = None) -> str:
    """By default import the reachable source closure; an explicit root imports its assets."""
    if entry.is_symlink() or (source_root and source_root.is_symlink()):
        raise ValueError('Symbolic link entry or source root.')
    entry = entry.absolute()
    root = source_root.absolute() if source_root is not None else entry.parent
    name = entry.relative_to(root).as_posix()
    entry = _path(root, name)
    if entry.suffix.lower() != '.tex' or not entry.is_file():
        raise ValueError('Specify a regular .tex manuscript entry point.')
    if dest.resolve() == root.resolve() or root.resolve().is_relative_to(dest.resolve()):
        raise ValueError('Import destination overlaps the source root.')
    if source_root is not None and dest.resolve().is_relative_to(root.resolve()):
        raise ValueError('The runtime directory must be outside the explicit source root.')
    if source_root is not None:
        files = list(_source_paths(root))
    else:
        pending = [entry]
        seen: set[Path] = set()
        while pending:
            item = pending.pop()
            if item in seen:
                continue
            seen.add(item)
            if len(seen) > 4000:
                raise ValueError('Project exceeds 4000 files.')
            if item.suffix.lower() in {'.tex', '.sty', '.cls', '.ltx', '.clo', '.tikz', '.pgf', '.pdf_tex'}:
                pending.extend(_references(item, root))
        files = sorted(seen)
    if len(files) > 4000:
        raise ValueError('Project exceeds 4000 files.')
    with _empty_stage(dest) as temporary:
        staged = Path(temporary) / 'source'
        staged.mkdir(mode=0o700)
        total = 0
        for path in files:
            raw = regular_bytes(path, _LIMIT)
            total += len(raw)
            if total > 256 * 1024 * 1024:
                raise ValueError('Project exceeds 256 MiB.')
            target = staged / path.relative_to(root)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
        os.replace(staged, dest)
    return name


def source_bundle(tree: Path) -> dict[str, str]:
    bundle = {}
    total = 0
    for path in _source_paths(tree):
        if path.suffix.lower() in _TEXT:
            text = _plaintext(path)
            total += len(text.encode())
            if total > _BUNDLE_LIMIT:
                raise ValueError('Text bundle exceeds the supported 12 MiB limit.')
            bundle[path.relative_to(tree).as_posix()] = text
    return bundle


def _formatting(source: str) -> list[str]:
    cleaned = _uncomment(source)
    guards = (_LAYOUT, _FONT_OR_PAGE, _ASSIGNMENT, _REDEFINE, _LAYOUT_ENV)
    matches = ((match.start(), match[0].strip()) for pattern in guards
               for match in pattern.finditer(cleaned))
    return [command for _, command in sorted(matches)]


def apply_edits(base: Path, dest: Path, edits: list[dict]) -> None:
    """Assemble a new tree atomically. Every replacement must match unique literal text."""
    if not edits:
        raise ValueError('A candidate must contain a source edit.')
    if base.resolve() == dest.resolve() or dest.resolve().is_relative_to(base.resolve()):
        raise ValueError('Candidate must be outside the accepted manuscript.')
    changed: dict[str, str] = {}
    originals: dict[str, str] = {}
    for edit in edits:
        name, before, after = (edit[k] for k in ('path', 'before', 'after'))
        src = _path(base, name)
        if src.suffix.lower() not in {'.tex', '.ltx'}:
            raise ValueError('Proof edits are limited to TeX source files.')
        if not all(isinstance(s, str) for s in (before, after)) or before == after:
            raise ValueError('Expected a substantive literal replacement.')
        if name not in originals:
            originals[name] = _plaintext(src) if src.exists() else ''
        source = changed.get(name, originals[name])
        if not before and not src.exists() and name not in changed:
            changed[name] = after
        elif not before or source.count(before) != 1:
            raise ValueError(f'Edit preimage is absent or ambiguous in {name}.')
        else:
            changed[name] = source.replace(before, after, 1)
    for name, candidate in changed.items():
        if _formatting(originals[name]) != _formatting(candidate):
            raise ValueError(f'Protected layout command changed in {name}.')
        if len(candidate.encode()) > _BUNDLE_LIMIT:
            raise ValueError('Candidate source exceeds the supported limit.')
    with _empty_stage(dest) as temporary:
        staged = Path(temporary) / 'source'
        staged.mkdir()
        for src in _source_paths(base):
            target = staged / src.relative_to(base)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(regular_bytes(src, _LIMIT))
        for name, content in changed.items():
            target = _path(staged, name)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content.encode())
        os.replace(staged, dest)


def _fingerprint(directory: Path) -> str:
    digest = hashlib.sha256()
    for extension in ['aux', 'toc', 'out', 'bbl', 'bcf', 'lof', 'lot']:
        for file in sorted(directory.rglob(f'*.{extension}')):
            if any(part.startswith('.') for part in file.relative_to(directory).parts):
                continue
            _path(directory, file.relative_to(directory).as_posix())
            digest.update(regular_bytes(file, _BUNDLE_LIMIT))
    return digest.hexdigest()


_BOX_NAMES = ('MediaBox', 'CropBox', 'BleedBox', 'TrimBox', 'ArtBox')


def _pdf_page_geometry(info: str, pages: int) -> list[dict]:
    """Parse Poppler's per-page records, grouping contiguous identical physical formats."""
    observed: dict[int, dict] = {}
    for page, key, raw in re.findall(r'^Page\s+(\d+)\s+(rot|\w+Box):\s*([^\n]+)$', info, re.M):
        if key in _BOX_NAMES:
            coords = [float(n) for n in raw.split()]
            if len(coords) != 4:
                raise ValueError('Invalid PDF page box.')
            observed.setdefault(int(page), {})[key] = coords
        elif key == 'rot':
            observed.setdefault(int(page), {})['rotation'] = int(raw)
    runs: list[dict] = []
    for index in range(1, pages + 1):
        geometry = observed.get(index, {})
        if set(geometry) != {*_BOX_NAMES, 'rotation'}:
            raise ValueError(f'Missing physical dimensions for PDF page {index}.')
        if runs and geometry == runs[-1]['format']:
            runs[-1]['pages'] += 1
        else:
            runs.append({'pages': 1, 'format': geometry})
    return runs


def compare_page_geometry(accepted: dict, candidate: dict) -> dict:
    """Compare physical page formats, allowing a section to span more or fewer pages."""
    old, new = accepted.get('page_geometry'), candidate.get('page_geometry')
    if old and new:
        if accepted['pages'] != candidate['pages']:
            old, new = ([row['format'] for row in runs] for runs in (old, new))
        if old == new:
            return {'status': 'matched', 'detail': 'PDF page boxes and rotation agree.'}
        return {'status': 'changed', 'detail': 'Physical PDF page boxes or rotation changed.'}
    sizes = [re.search(r'([\d.]+)\s*x\s*([\d.]+)\s*pts', side.get('page_size') or '')
             for side in (accepted, candidate)]
    if all(sizes):
        old_size, new_size = (tuple(float(n) for n in m.groups()) for m in sizes if m)
        if old_size != new_size:
            return {'status': 'changed', 'detail': 'First-page physical dimensions changed.'}
        return {'status': 'limited', 'detail': 'First-page dimensions agree. A legacy build lacks full page boxes.'}
    if old or new or any(sizes):
        return {'status': 'uncomparable', 'detail': 'Only one build has comparable PDF geometry evidence.'}
    return {'status': 'unavailable', 'detail': 'PDF geometry unavailable for both builds. '
            'The physical layout comparison requires Poppler pdfinfo.'}


def compile_project(tree: Path, entry: str, out: Path) -> dict:
    """Build from a disposable copy, converge references, and retain a private build receipt."""
    report: dict = {'ok': False, 'pages': None, 'error': '', 'runs': [], 'runtime_error': False}
    if out.resolve().is_relative_to(tree.resolve()):
        raise ValueError('Place compiler outputs outside the manuscript source.')
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        source = _plaintext(_path(tree, entry))
        hint = re.search(r'^%\s*!\s*TeX\s+program\s*=\s*([\w-]+)', source[:1000], re.I | re.M)
        engine = hint[1].lower() if hint else 'pdflatex'
        if engine not in _ENGINES:
            raise ValueError('Unsupported TeX engine directive.')
        binary = shutil.which(engine)
        if not binary:
            raise RuntimeError(f'Missing TeX engine: {engine}')
        with tempfile.TemporaryDirectory(prefix='tamps-tex-') as temporary:
            work = Path(temporary).resolve()
            for src in _source_paths(tree):
                target = work / src.relative_to(tree)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(regular_bytes(src, _LIMIT))
            env = {'openin_any': 'p', 'openout_any': 'p', 'shell_escape': 'f',
                   'TEXMFHOME': str(work / '.texmf'), 'TEXMFVAR': str(work / '.texvar'),
                   'TEXMFCACHE': str(work / '.texvar'), 'TEXMFCONFIG': str(work / '.texcfg'),
                   'TEXINPUTS': f'.:{Path(entry).parent}:', 'SOURCE_DATE_EPOCH': '946684800',
                   'force_source_date': '1'}
            def run(command: list[str]) -> str:
                receipt = execute(command, work, extra_env=env)
                report['runs'].append(receipt)
                if not receipt['ok']:
                    report['runtime_error'] = receipt['runtime_error']
                    raise ValueError((receipt['stderr'] + '\n' + receipt['stdout']).strip()[-3500:]
                                     or f'{Path(command[0]).name} failed.')
                return receipt['stdout']

            previous = None
            cited = None
            job = 'tamps-build'
            report['engine'] = engine
            for attempt in range(6):
                run([binary, '-no-shell-escape', '-interaction=nonstopmode', '-halt-on-error',
                     '-file-line-error', f'-jobname={job}', *(['-no-pdf'] if engine == 'xelatex' else []), entry])
                aux = regular_bytes(work / f'{job}.aux', _BUNDLE_LIMIT)
                bib = None
                if (work / f'{job}.bcf').exists():
                    bib = ('biber', regular_bytes(work / f'{job}.bcf', _BUNDLE_LIMIT))
                elif b'\\bibdata' in aux:
                    bib = ('bibtex', aux)
                if bib:
                    # TeX's references can change independently of the bibliography.
                    signature = hashlib.sha256(bib[1]).digest()
                    if signature != cited:
                        bibtool = shutil.which(bib[0])
                        if not bibtool:
                            raise RuntimeError(f'Missing bibliography processor: {bib[0]}')
                        run([bibtool, job])
                        cited = signature
                signature_tex = _fingerprint(work)
                if attempt and signature_tex == previous:
                    break
                previous = signature_tex
            else:
                raise ValueError('References did not stabilize after six TeX passes.')
            log = _plaintext(work / f'{job}.log')
            warnings = re.findall(r'^.*(?:undefined (?:references|citations)|'
                                  r'(?:Reference|Citation) [^\n]*undefined|multiply[- ]defined|'
                                  r'Rerun to get cross-references right|Please \(re\)run Biber).*$', log, re.I | re.M)
            if warnings:
                raise ValueError('Unresolved manuscript dependencies: ' + ' '.join(warnings)[:1600])
            if engine == 'xelatex':
                converter = shutil.which('xdvipdfmx')
                if not converter:
                    raise RuntimeError('Missing xdvipdfmx for XeLaTeX PDF generation.')
                run([converter, '-o', f'{job}.pdf', f'{job}.xdv'])
            pdf = regular_bytes(work / f'{job}.pdf', _LIMIT)
            if not pdf.startswith(b'%PDF-'):
                raise ValueError('The engine did not produce a PDF document.')
            printed = re.findall(r'Output written on [^\n]*?\((\d+) pages?[,)]', log)
            if not printed:
                raise ValueError('Could not establish the compiled page count.')
            report['pages'] = int(printed[-1])
            pdfinfo = shutil.which('pdfinfo')
            if pdfinfo:
                info = run([pdfinfo, '-box', '-f', '1', '-l', str(report['pages']), f'{job}.pdf'])
                pagecount = re.search(r'^Pages:\s+(\d+)\s*$', info, re.M)
                size = re.search(r'^Page\s+1 size:\s+([^\n]+)', info, re.M)
                if not pagecount or int(pagecount[1]) != report['pages']:
                    raise ValueError('PDF page count disagrees with the TeX log.')
                report['page_size'] = size[1] if size else None
                report['page_geometry'] = _pdf_page_geometry(info, report['pages'])
            fd, staged = tempfile.mkstemp(dir=out)
            with os.fdopen(fd, 'wb') as handle:
                handle.write(pdf)
            os.replace(staged, out / 'manuscript.pdf')
            report.update(ok=True, sha256=hashlib.sha256(pdf).hexdigest())
    except (ValueError, OSError, RuntimeError) as exc:
        report['error'] = str(exc)
        report['runtime_error'] |= isinstance(exc, RuntimeError)
    (out / 'build.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    return report

_DECLARATION = re.compile(r'\\newtheorem\*?\s*\{([^}]+)\}(?:\s*\[[^\]]+\])?\s*\{([^}]+)\}')
_REF = re.compile(r'\\(?:ref|eqref|cref|Cref|autoref|pageref)\*?\s*\{([^}]+)\}')
_LABEL = re.compile(r'\\label\s*\{([^}]+)\}')
_TOKEN = re.compile(r'\\[a-zA-Z@]+|[a-zA-Z0-9]+|[^\s]')
_PROOF = re.compile(r'\\begin\{proof\}(.*?)\\end\{proof\}', re.S)


def metrics(tree: Path, pages: int | None = None) -> dict:
    """Approximate TeX graph. An explicit unknown is preferable to a word-count proxy."""
    sources = {name: _uncomment(value) for name, value in source_bundle(tree).items()
               if Path(name).suffix in {'.tex', '.ltx', '.sty', '.cls'}}
    names = {n: n for n in ('theorem', 'proposition', 'lemma', 'corollary', 'claim')}
    for text in sources.values():
        names.update((env, title.casefold()) for env, title in _DECLARATION.findall(text))
    choices = '|'.join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    statement = re.compile(r'\\begin\{(' + choices + r')\}(.*?)\\end\{\1\}', re.S)
    graph: dict[str, list[str]] = {}
    observed: dict[str, set[str]] = {}
    aliases: dict[str, str] = {}
    proof_tokens, exposition = 0, 0
    counts: Counter = Counter()
    for name, text in sources.items():
        if Path(name).suffix not in {'.tex', '.ltx'}:
            continue
        proofs = list(_PROOF.finditer(text))
        proof_tokens += sum(len(_TOKEN.findall(p[1])) for p in proofs)
        exposition += len(text)
        matches = list(statement.finditer(text))
        for index, item in enumerate(matches):
            labels = _LABEL.findall(item[2])
            key = labels[0] if labels else f'{name}#{item[1]}-{index + 1}'
            for label in labels:
                aliases[label] = key
            counts[names[item[1]]] += 1
            next_start = matches[index + 1].start() if index + 1 < len(matches) else len(text)
            fragments = [item[2], *(p[1] for p in proofs if item.end() <= p.start() < next_start)]
            refs = {r.strip() for fragment in fragments for group in _REF.findall(fragment)
                    for r in group.split(',')}
            observed[key] = refs
    for node, refs in observed.items():
        graph[node] = sorted({aliases[r] for r in refs if r in aliases})
    # Work from leaves toward statements depending on them. A cyclic graph has
    # no finite dependency depth, and unresolved references are kept separate.
    indegrees = {key: len(deps) for key, deps in graph.items()}
    dependent: dict[str, list[str]] = {key: [] for key in graph}
    for key, deps in graph.items():
        for dep in deps:
            dependent[dep].append(key)
    ready = [node for node, count in indegrees.items() if count == 0]
    depth = {node: 0 for node in graph}
    while ready:
        dep = ready.pop()
        for node in dependent[dep]:
            depth[node] = max(depth[node], depth[dep] + 1)
            indegrees[node] -= 1
            if not indegrees[node]:
                ready.append(node)
    cyclic = sorted(key for key, count in indegrees.items() if count)
    return {
        'auxiliary_lemma_environments': counts['lemma'],
        'theorem_environment_counts': dict(sorted(counts.items())),
        'dependency_graph': graph, 'cycle_or_cycle_dependent_nodes': cyclic,
        'maximum_dependency_depth': None if cyclic else max(depth.values(), default=0),
        'unmapped_references': sorted({r for refs in observed.values() for r in refs if r not in aliases}),
        'proof_tokens': proof_tokens, 'exposition_characters': exposition, 'pages': pages,
        'qualitative_axes_for_review': [
            'nontrivial_auxiliary_lemmas', 'distinct_technical_mechanisms', 'independent_estimates',
            'auxiliary_parameters', 'repeated_arguments', 'unresolved_assumptions',
            'external_theorem_dependencies', 'mathematical_readability', 'quantitative_strength',
        ],
        'method': 'Lexical TeX observations. Statements use explicit labels and the next proofs '
                  'in the same file. Implicit dependencies require mathematical review.',
    }
