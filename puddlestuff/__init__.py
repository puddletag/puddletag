from os import path

version_string = '3.0.0'

# This is only used by the github workflow
_buildid = None
if _buildid:
    version_string += f'.post{_buildid}'

changeset = None
if '__file__' in globals():
    filedir = path.dirname(__file__)
    git_root = path.join(filedir, '..')
    hash_file = path.join(git_root, '.git', 'HEAD')
    if path.exists(hash_file):
        try:
            with open(hash_file, encoding='utf-8') as f:
                changeset = f.read().strip()
            if changeset.startswith('ref: '):
                hash_file = path.join(git_root, '.git', *(changeset[5:].split('/')))
                ref = changeset[5:]
                try:
                    with open(hash_file, encoding='utf-8') as f:
                        changeset = f.read().strip()
                except FileNotFoundError:
                    # git moves branch refs into packed-refs; with the
                    # reftable format neither file exists.
                    changeset = None
                    with open(path.join(git_root, '.git', 'packed-refs'), encoding='utf-8') as f:
                        for line in f:
                            if line[:1] not in '#^' and line.strip().endswith(f' {ref}'):
                                changeset = line.split()[0]
                                break
        except OSError, AttributeError:
            pass

# for PEP-396 compatibility
__version__ = version_string
