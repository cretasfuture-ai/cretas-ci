"""Pack only test and production bytecode. Run in the Maven module directory."""
from collections import Counter
import hashlib
import os
import stat
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile

ROOTS = ('classes', 'test-classes')


def split_test_compile():
    """Only opt in for a fresh module with the expected sole processor."""
    if Path('target').exists():
        return False
    pom = ET.parse('pom.xml')
    processors = pom.findall('.//{*}annotationProcessorPaths/{*}path')
    if len(processors) != 1 or processors[0].findtext('{*}groupId') != 'org.projectlombok' or \
            processors[0].findtext('{*}artifactId') != 'lombok':
        return False
    # Any new use outside these packages restores normal processing for all tests.
    result = subprocess.run([
        'git', 'grep', '-l', '-F', 'lombok', '--', 'src/test/java',
        ':(exclude)src/test/java/com/cretas/aims/test/**',
        ':(exclude)src/test/java/com/cretas/aims/service/rules/**',
    ], stdout=subprocess.DEVNULL)
    return result.returncode == 1


TEST_SRC = Path('src/test/java')
PARTS = Path('target/parts')
LOMBOK = ('com/cretas/aims/test/', 'com/cretas/aims/service/rules/')


def prepare_parts():
    """Distribute large files first. Only the clean CI producer uses this path."""
    files = [p for p in TEST_SRC.rglob('*.java')
             if not p.relative_to(TEST_SRC).as_posix().startswith(LOMBOK)]
    files.sort(key=lambda p: (-p.stat().st_size, p))
    PARTS.mkdir(parents=True)
    for i in range(3):
        (PARTS / str(i)).mkdir()
        names = [p.relative_to(TEST_SRC).as_posix() for p in files[i::3]]
        (PARTS / f'{i}.lst').write_text(''.join(n + '\n' for n in names), encoding='utf8')


def merge_parts():
    """Require disjoint inputs and outputs before publishing any shared bytecode."""
    seed = Path('target/maven-status/maven-compiler-plugin/testCompile/ci-lombok-tests/inputFiles.lst')
    compiled = {Path(line).resolve() for line in seed.read_text(encoding='utf8').splitlines()}
    if not compiled:
        raise ValueError('missing Lombok compilation')
    dest = Path('target/test-classes')
    outputs = {}
    for i in range(3):
        part = PARTS / str(i)
        names = (PARTS / f'{i}.lst').read_text(encoding='utf8').splitlines()
        paths = {(TEST_SRC / name).resolve() for name in names}
        if not paths or len(paths) != len(names) or paths & compiled:
            raise ValueError('empty or overlapping test compilation')
        compiled.update(paths)
        classes = list(part.rglob('*.class'))
        # Some sources use a different directory from their declared package.
        missing = Counter(p.stem for p in paths) - Counter(p.stem for p in classes)
        if missing:
            raise ValueError(f'missing test bytecode: {missing}')
        for path in classes:
            target = dest / path.relative_to(part)
            if target in outputs or target.exists():
                raise ValueError(f'duplicate test bytecode: {target}')
            outputs[target] = path
        print(f'JAVA_COMPILE_INPUTS part-{i}={len(paths)} classes={len(classes)}')
    if compiled != {p.resolve() for p in TEST_SRC.rglob('*.java')}:
        raise ValueError('incomplete test compilation')
    for target, path in outputs.items():
        target.parent.mkdir(parents=True, exist_ok=True)
        path.rename(target)


def verify_test_inputs():
    """The two compiler executions must partition the full test source tree."""
    status = Path('target/maven-status/maven-compiler-plugin/testCompile')
    expected = {p.resolve() for p in Path('src/test/java').rglob('*.java')}
    compiled = set()
    for execution in ('ci-lombok-tests', 'default-testCompile'):
        manifest = status / execution / 'inputFiles.lst'
        paths = {Path(line).resolve() for line in manifest.read_text(encoding='utf8').splitlines()}
        if not paths or compiled & paths:
            raise ValueError('empty or overlapping test compilation')
        compiled.update(paths)
        print(f'JAVA_COMPILE_INPUTS {execution}={len(paths)}')
    if not expected or expected - compiled:
        raise ValueError('incomplete test compilation')


def compile_inputs(producer=False):
    """Hash modes, object IDs and paths. Only omit files absent from the compile checkout."""
    entries = subprocess.check_output([
        'git', 'ls-files', '--full-name', '--stage', '-t', '-z', '--', ':/',
    ]).split(b'\0')
    result = hashlib.sha256()
    for entry in entries[:-1]:
        state, record = entry.split(b' ', 1)
        header, path = record.split(b'\t', 1)
        mode, _, stage = header.split()
        if stage != b'0' or state not in (b'H', b'S'):
            raise ValueError('unexpected index entry')
        omitted = path.startswith(b'web-admin/src/') or (
            path.startswith(b'backend/python/') and path.endswith(b'.py')
            and not path.startswith(b'backend/python/common/'))
        # The compiler skips large asset trees, but their index records remain
        # in the digest. A change there still invalidates cross-tree reuse.
        assets = path.startswith((b'models/', b'docs/', b'frontend/', b'platform/',
                                  b'prototypes/', b'tests/', b'web_test_images/'))
        if (state == b'S') != (producer and (omitted or assets)):
            raise ValueError('unexpected sparse checkout')
        if omitted:
            if mode not in (b'100644', b'100755'):
                raise ValueError('unexpected non-regular file')
            continue
        result.update(record + b'\0')
    return result.hexdigest()


def verify_tree(tree, expected):
    actual = subprocess.check_output(['git', 'rev-parse', 'HEAD^{tree}'], text=True).strip()
    if not tree or not expected:
        raise ValueError('missing compile metadata')
    if tree != actual:
        if compile_inputs() != expected:
            raise ValueError('compile inputs changed')
        print(f'JAVA_INPUTS_MATCH compiled={tree} current={actual}')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def collect(z, directory):
    # Reject links at each level. Do not resolve every ancestor for every file.
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError('external directory')
    with os.scandir(directory) as entries:
        for e in sorted(entries, key=lambda item: item.name):
            if e.is_symlink() or (os.name == 'nt' and e.stat(follow_symlinks=False).st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                raise ValueError('external file')
            if e.is_dir(follow_symlinks=False):
                collect(z, Path(e.path))
            elif e.name.endswith('.class'):
                if not e.is_file(follow_symlinks=False):
                    raise ValueError('not a regular file')
                f = Path(e.path)
                z.writestr(f.relative_to('target').as_posix(), f.read_bytes())


def pack(path):
    info = Path('target').lstat()
    if not stat.S_ISDIR(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError('external target')
    with zipfile.ZipFile(path, 'x', zipfile.ZIP_DEFLATED, compresslevel=1) as z:
        for root in ROOTS:
            before = len(z.filelist)
            collect(z, Path('target') / root)
            if len(z.filelist) == before:
                raise ValueError('missing compiled ' + root)
    print(digest(path))


def restore(path, expected):
    if path.stat().st_size > 128 * 1024**2 or digest(path) != expected:
        raise ValueError('bundle size or digest mismatch')
    if Path('target').exists():
        raise ValueError('existing target')
    with tempfile.TemporaryDirectory(dir='.') as tmp, zipfile.ZipFile(path) as z:
        stage = Path(tmp) / 'target'
        size = 0
        created = set()
        for item in z.infolist():
            name = item.filename
            if not re.fullmatch(r'(classes|test-classes)/([\w$-]+/)*[\w$-]+\.class', name):
                raise ValueError('unexpected entry')
            size += item.file_size
            if size > 512 * 1024**2:
                raise ValueError('expanded limit')
            dst = stage / name
            if dst.parent not in created:
                dst.parent.mkdir(parents=True, exist_ok=True)
                created.add(dst.parent)
            with z.open(item) as src, dst.open('xb') as out:
                if src.read(4) != b'\xca\xfe\xba\xbe':
                    raise ValueError('invalid class')
                out.write(b'\xca\xfe\xba\xbe')
                shutil.copyfileobj(src, out)
        if not all((stage / root).is_dir() for root in ROOTS):
            raise ValueError('incomplete bundle')
        stage.rename('target')


if __name__ == '__main__':
    if sys.argv[1] == 'split-test-compile':
        sys.exit(0 if split_test_compile() else 1)
    elif sys.argv[1] == 'prepare-parts':
        prepare_parts()
    elif sys.argv[1] == 'merge-parts':
        merge_parts()
    elif sys.argv[1] == 'verify-test-inputs':
        verify_test_inputs()
    elif sys.argv[1] == 'compile-inputs':
        print(compile_inputs(producer=True))
    elif sys.argv[1] == 'verify-tree':
        verify_tree(sys.argv[2], sys.argv[3])
    elif sys.argv[1] == 'pack':
        pack(Path(sys.argv[2]))
    elif sys.argv[1] == 'restore':
        restore(Path(sys.argv[2]), sys.argv[3])
    else:
        raise SystemExit(2)
