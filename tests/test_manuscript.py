from __future__ import annotations

import shutil

import pytest

from tamps.manuscript import apply_edits, compile_project, import_project, metrics, source_bundle


ARTICLE = r"""\documentclass{article}
\usepackage{amsthm}
\newtheorem{lem}{Lemma}
\newtheorem{thm}{Theorem}
\begin{document}
\input{parts/argument}
\end{document}
"""
ARGUMENT = r"""\begin{lem}\label{lem:one}One plus one equals two.\end{lem}
\begin{proof}By addition.\end{proof}
\begin{thm}\label{thm:sum}Twice one equals two.\end{thm}
\begin{proof}Use Lemma~\ref{lem:one}.\end{proof}
"""


@pytest.fixture
def paper(tmp_path):
    root = tmp_path / 'private'
    (root / 'parts').mkdir(parents=True)
    (root / 'main.tex').write_text(ARTICLE)
    (root / 'parts' / 'argument.tex').write_text(ARGUMENT)
    (root / 'unrelated.tex').write_text('Private neighboring manuscript.')
    (root / '.env').write_text('DO_NOT_IMPORT=test_fixture')
    return root


def test_project_scope_and_multifile_graph(tmp_path, paper):
    dest = tmp_path / 'import'
    assert import_project(paper / 'main.tex', dest) == 'main.tex'
    assert set(source_bundle(dest)) == {'main.tex', 'parts/argument.tex'}
    observed = metrics(dest, pages=1)
    assert observed['auxiliary_lemma_environments'] == 1
    assert observed['dependency_graph'] == {'lem:one': [], 'thm:sum': ['lem:one']}
    assert observed['maximum_dependency_depth'] == 1
    assert observed['proof_tokens'] > 0


def test_explicit_project_root_preserves_assets(tmp_path, paper):
    (paper / 'diagram.pdf').write_bytes(b'placeholder')
    (paper / 'refs.bib').write_text('@misc{a,title={Example}}')
    (paper / 'custom.cls').write_text(r'\LoadClass{article}')
    dest = tmp_path / 'import'
    import_project(paper / 'main.tex', dest, source_root=paper)
    assert (dest / 'diagram.pdf').read_bytes() == b'placeholder'
    assert set(source_bundle(dest)) == {'main.tex', 'parts/argument.tex',
                                       'unrelated.tex', 'refs.bib', 'custom.cls'}
    assert not (dest / '.env').exists()


@pytest.mark.parametrize('value', ['../secret', '/etc/passwd', '.hidden'])
def test_reject_out_of_scope_dependencies(tmp_path, paper, value):
    (paper / 'parts/argument.tex').write_text(r'\input{' + value + '}')
    with pytest.raises(ValueError, match='Unsafe'):
        import_project(paper / 'main.tex', tmp_path / 'out')
    assert not (tmp_path / 'out').exists()


def test_symlink_refused(tmp_path, paper):
    (paper / 'parts' / 'argument.tex').unlink()
    (paper / 'parts' / 'argument.tex').symlink_to(paper / 'unrelated.tex')
    with pytest.raises(ValueError, match='link'):
        import_project(paper / 'main.tex', tmp_path / 'out')


def test_isolated_atomic_edits_and_failed_preimages(tmp_path, paper):
    base, candidate = tmp_path / 'base', tmp_path / 'candidate'
    import_project(paper / 'main.tex', base)
    edit = {'path': 'parts/argument.tex', 'before': 'By addition.', 'after': 'By definition.'}
    with pytest.raises(ValueError, match='preimage'):
        apply_edits(base, candidate, [edit, edit])
    assert not candidate.exists()
    apply_edits(base, candidate, [edit])
    assert 'By definition.' in source_bundle(candidate)['parts/argument.tex']
    assert source_bundle(base)['parts/argument.tex'] == ARGUMENT
    with pytest.raises(ValueError, match='outside'):
        apply_edits(base, base / 'new', [edit])


@pytest.mark.parametrize('edit', [
    {'path': '../private/main.tex', 'before': 'x', 'after': 'y'},
    {'path': 'main.tex', 'before': '{article}', 'after': '[8pt]{article}'},
    {'path': 'parts/argument.tex', 'before': 'By addition.', 'after': r'\vspace{-20pt}By addition.'},
    {'path': 'parts/argument.tex', 'before': r'\end{proof}', 'after': 'short'},
])
def test_reject_invalid_or_layout_edits(tmp_path, paper, edit):
    with pytest.raises(ValueError):
        apply_edits(paper, tmp_path / 'candidate', [edit])
    assert not (tmp_path / 'candidate').exists()


def _require_latex():
    if not shutil.which('pdflatex'):
        pytest.skip('Requires a real TeX installation.')


def _check_isolation(receipt):
    if receipt['runtime_error'] and ('sandbox_apply: Operation not permitted' in receipt['error'] or
                                     'bwrap' in receipt['error']):
        pytest.skip('Requires permission to start the OS sandbox.')


def test_real_compilation_and_ref_errors(tmp_path, paper):
    _require_latex()
    dest = tmp_path / 'project'
    import_project(paper / 'main.tex', dest)
    report = compile_project(dest, 'main.tex', tmp_path / 'build')
    _check_isolation(report)
    assert report['ok'], report['error']
    assert report['pages'] == 1
    assert (tmp_path / 'build' / 'manuscript.pdf').read_bytes().startswith(b'%PDF')
    assert not (dest / 'tamps-build.aux').exists()
    (dest / 'parts/argument.tex').write_text(ARGUMENT.replace(r'\ref{lem:one}', r'\ref{missing}'))
    failure = compile_project(dest, 'main.tex', tmp_path / 'error')
    assert not failure['ok'] and not failure['runtime_error']
    assert 'undefined' in failure['error'].lower()


def test_detects_duplicate_labels(tmp_path, paper):
    _require_latex()
    (paper / 'parts/argument.tex').write_text(ARGUMENT.replace('thm:sum', 'lem:one'))
    report = compile_project(paper, 'main.tex', tmp_path / 'build')
    _check_isolation(report)
    assert not report['ok'] and 'multiply' in report['error'].lower()


def test_missing_engine_is_runtime_error(tmp_path, paper, monkeypatch):
    monkeypatch.setenv('PATH', str(tmp_path / 'nothing'))
    report = compile_project(paper, 'main.tex', tmp_path / 'build')
    assert not report['ok'] and report['runtime_error']


def test_build_rejects_entry_traversal(tmp_path, paper):
    result = compile_project(paper, '../elsewhere.tex', tmp_path / 'build')
    assert not result['ok']
    assert not (tmp_path / 'build' / 'manuscript.pdf').exists()


def test_graph_cycle_and_removed_dependency(tmp_path, paper):
    path = paper / 'parts/argument.tex'
    path.write_text(ARGUMENT.replace('By addition.', r'Use \ref{thm:sum}.'))
    assert metrics(paper)['maximum_dependency_depth'] is None
    path.write_text(ARGUMENT.replace(r'\ref{lem:one}', 'multiplication'))
    assert metrics(paper)['maximum_dependency_depth'] == 0


def test_import_primitive_input_and_local_packages(tmp_path):
    root = tmp_path / 'input'
    root.mkdir()
    (root / 'main.tex').write_text(r'\documentclass{local}\usepackage{notation}\input appendix')
    (root / 'appendix.tex').write_text('An appendix.')
    (root / 'local.cls').write_text(r'\LoadClass{article}')
    (root / 'notation.sty').write_text(r'\newcommand{\Z}{Z}')
    dest = tmp_path / 'copy'
    import_project(root / 'main.tex', dest)
    assert set(source_bundle(dest)) == {'main.tex', 'appendix.tex', 'local.cls', 'notation.sty'}


def test_supports_new_math_macro(tmp_path, paper):
    edit = {'path': 'main.tex', 'before': r'\begin{document}',
            'after': '\\newcommand{\\id}{I}\n\\begin{document}'}
    apply_edits(paper, tmp_path / 'revision', [edit])
    assert r'\newcommand{\id}{I}' in source_bundle(tmp_path / 'revision')['main.tex']


@pytest.mark.parametrize('engine', ['xelatex', 'lualatex'])
def test_alternate_tex_engine(tmp_path, engine):
    if not shutil.which(engine):
        pytest.skip(f'{engine} is unavailable.')
    src = tmp_path / 'source'
    src.mkdir()
    (src / 'paper.tex').write_text(f'% !TeX program = {engine}\n'
                                   r'\documentclass{article}\begin{document}Proof.\end{document}')
    report = compile_project(src, 'paper.tex', tmp_path / 'build')
    _check_isolation(report)
    assert report['ok'] and report['pages'] == 1, report['error']


@pytest.mark.parametrize('backend', ['bibtex', 'biber'])
def test_real_bibliography(tmp_path, backend):
    _require_latex()
    if not shutil.which(backend):
        pytest.skip(f'{backend} is unavailable.')
    src = tmp_path / 'paper'
    src.mkdir()
    config, print_bib = '', r'\bibliography{references}\bibliographystyle{plain}'
    if backend == 'biber':
        config = r'\usepackage[backend=biber]{biblatex}\addbibresource{references.bib}'
        print_bib = r'\printbibliography'
    (src / 'paper.tex').write_text(r'\documentclass{article}' + config +
                                  r'\begin{document}\cite{demo}' + print_bib + r'\end{document}')
    (src / 'references.bib').write_text('@book{demo,title={Example},author={Example, E.},'
                                        'publisher={Example Press},year={2000}}')
    imported = tmp_path / 'input'
    import_project(src / 'paper.tex', imported)
    report = compile_project(imported, 'paper.tex', tmp_path / 'build')
    _check_isolation(report)
    assert report['ok'], report['error']
    assert any(run['argv'][0] == backend for run in report['runs'])


@pytest.mark.parametrize(('old', 'new'), [
    ('A proof.', r'{\small A proof.}'),
    (r'{\footnotesize A proof.}', r'{\tiny A proof.}'),
    (r'\baselineskip=12pt', r'\baselineskip=8pt'),
    (r'\vskip 8pt plus 1pt', r'\vskip 8pt plus 4pt'),
    (r'\renewcommand{\baselinestretch}{1.0}', r'\renewcommand{\baselinestretch}{0.5}'),
    (r'\advance\textheight by 1in', r'\advance\textheight by 3in'),
    (r'\begin{spacing}{1.5}', r'\begin{spacing}{0.9}'),
    (r'A proof.', r'\twocolumn A proof.'),
])
def test_layout_declarations_are_frozen(tmp_path, old, new):
    src = tmp_path / 'src'
    src.mkdir()
    (src / 'main.tex').write_text(old)
    with pytest.raises(ValueError, match='layout'):
        apply_edits(src, tmp_path / 'candidate', [{'path': 'main.tex', 'before': old, 'after': new}])


def test_real_pdf_geometry_covers_later_pages_and_accepts_added_length(tmp_path):
    from tamps.manuscript import compare_page_geometry

    _require_latex()
    if not shutil.which('pdfinfo'):
        pytest.skip('Requires Poppler for physical page geometry.')
    src = tmp_path / 'base'
    src.mkdir()
    (src / 'main.tex').write_text(
        r'\documentclass{article}\begin{document}First.\newpage Second.\end{document}')
    old = compile_project(src, 'main.tex', tmp_path / 'first-build')
    _check_isolation(old)
    assert old['ok'], old['error']
    for name, text, status in (
        ('crop', r'\pdfpageattr{/CropBox [0 0 240 300]}Second.', 'changed'),
        ('longer', 'Second.' + 70 * r'\par Additional proof detail.', 'matched'),
    ):
        # Page 1 has the original size and the source layout guards allow both edits.
        tree = tmp_path / name
        apply_edits(src, tree, [{'path': 'main.tex', 'before': 'Second.', 'after': text}])
        new = compile_project(tree, 'main.tex', tmp_path / (name + '-build'))
        assert new['ok'], new['error']
        assert new['page_size'] == old['page_size']
        assert compare_page_geometry(old, new)['status'] == status
    assert new['pages'] > old['pages']


def test_page_geometry_evidence_gaps_are_explicit():
    from tamps.manuscript import compare_page_geometry

    assert compare_page_geometry({}, {})['status'] == 'unavailable'
    old = {'page_size': '595.00 x 842.00 pts (A4)'}
    assert compare_page_geometry(old, {})['status'] == 'uncomparable'
    assert compare_page_geometry(old, {'page_size': '595 x 842 pts'})['status'] == 'limited'
    assert compare_page_geometry(old, {'page_size': '612 x 792 pts'})['status'] == 'changed'
