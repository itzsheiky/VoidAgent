"""Workspace-only source revisions and read-only repository observations."""
import difflib
import hashlib
import json
import subprocess
import uuid
from pathlib import Path


def sha(content: str) -> str:
    return hashlib.sha256(content.encode('utf-8')).hexdigest()


def revision_dir(policy) -> Path:
    folder = policy.workspace_path('.voidagent-revisions')
    folder.mkdir(exist_ok=True)
    return folder


def preserve_before_write(policy, path: Path, new_content: str) -> str | None:
    if not path.exists():
        return None
    old = path.read_bytes().decode('utf-8')
    if len(old) > 200_000:
        raise ValueError('Existing file exceeds the 200 KB revision limit')
    revision = uuid.uuid4().hex
    record = {'path': str(path.relative_to(policy.workspace)), 'previous': old,
              'previous_sha256': sha(old), 'expected_current_sha256': sha(new_content)}
    (revision_dir(policy) / (revision + '.json')).write_text(json.dumps(record), encoding='utf-8')
    return revision


def _record(policy, revision: str) -> dict:
    path = policy.workspace_path('.voidagent-revisions/' + revision + '.json')
    if not path.is_file():
        raise FileNotFoundError('Revision not found')
    return json.loads(path.read_text(encoding='utf-8'))


def diff_latest(policy, raw_path: str) -> dict:
    target = policy.workspace_path(raw_path)
    if not target.is_file():
        raise FileNotFoundError(raw_path)
    current = target.read_bytes().decode('utf-8')
    for item in sorted(revision_dir(policy).glob('*.json'), key=lambda p: p.stat().st_mtime_ns, reverse=True):
        record = json.loads(item.read_text(encoding='utf-8'))
        if record['path'] == str(target.relative_to(policy.workspace)):
            before = record['previous']
            return {'path': str(target), 'revision': item.stem, 'current_sha256': sha(current),
                    'diff': ''.join(difflib.unified_diff(before.splitlines(True), current.splitlines(True),
                               fromfile='previous', tofile='current'))[:100_000]}
    return {'path': str(target), 'revision': None, 'current_sha256': sha(current), 'diff': '',
            'reason': 'No saved VoidAgent revision for this file'}


def rollback(policy, raw_path: str, revision: str) -> dict:
    target = policy.workspace_path(raw_path)
    record = _record(policy, revision)
    if record['path'] != str(target.relative_to(policy.workspace)):
        raise ValueError('Revision belongs to another file')
    if not target.is_file() or sha(target.read_bytes().decode('utf-8')) != record['expected_current_sha256']:
        raise ValueError('File changed after this revision; refusing to overwrite newer work')
    current = target.read_bytes().decode('utf-8')
    preserve_before_write(policy, target, record['previous'])
    target.write_text(record['previous'], encoding='utf-8', newline='\n')
    return {'path': str(target), 'revision': revision, 'restored_sha256': sha(record['previous']),
            'previous_current_sha256': sha(current)}


def repo_status(policy) -> dict:
    result = subprocess.run(['git', '-C', str(policy.workspace), 'status', '--short', '--untracked-files=normal'],
                            capture_output=True, text=True, timeout=5)
    if result.returncode:
        return {'repository': False, 'workspace': str(policy.workspace), 'reason': result.stderr.strip()[:500]}
    return {'repository': True, 'workspace': str(policy.workspace), 'status': result.stdout[:20_000]}
