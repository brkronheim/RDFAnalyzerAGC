"""Explicit caller-owned Git context for immutable benchmark artifacts."""
import re
import subprocess
import time


def capture_git_snapshot(repository):
    started=time.perf_counter()
    result={'hash':'unknown','dirty':'unknown','origin':'caller checkout at artifact staging'}
    try:
        revision=subprocess.check_output(['git','rev-parse','--verify','HEAD'],cwd=repository,text=True,stderr=subprocess.PIPE,timeout=30).strip()
        if not re.fullmatch(r'(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})',revision):raise ValueError('invalid Git revision')
        dirty=bool(subprocess.check_output(['git','status','--porcelain'],cwd=repository,text=True,stderr=subprocess.PIPE,timeout=30).strip())
        result.update(hash=revision,dirty=str(dirty).lower())
    except (OSError,ValueError,subprocess.SubprocessError) as error:
        result['unavailable']=str(error)
    result['collection_s']=time.perf_counter()-started
    return result


def native_snapshot_options(snapshot):
    return {'metadataAnalysisGitHash':snapshot['hash'],'metadataAnalysisGitDirty':snapshot['dirty']}
