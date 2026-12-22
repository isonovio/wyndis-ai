from wyndis_ai.state.changes.comparison import Difference, compare, fingerprint_of, fingerprint_of_content
from wyndis_ai.state.changes.format import Changes
from wyndis_ai.state.files import write_in_one_rename
from wyndis_ai.state.folder import State


class MergeError(Exception):
    pass


def merge(state: State, changes: Changes) -> Difference:
    """Makes every change under the state's lock, or none when a file it changes is no longer as the changes found
    it. A file whose new content is the content it had then is left alone, whatever happened to it since."""
    _refuse_what_is_not_a_path(state, changes)
    fingerprints_after = {path: fingerprint_of_content(content) for path, content in changes.contents_after.items()}
    difference = compare(changes.fingerprints_before, fingerprints_after)
    with state.lock():
        _refuse_what_changed_since(state, difference, changes)
        _commit(state, difference, changes)
    return difference


def _refuse_what_is_not_a_path(state: State, changes: Changes) -> None:
    refused = sorted(path for path in changes.fingerprints_before if not state.is_valid_path(path))
    if refused:
        raise MergeError(f"not a path of a file in the state, so nothing was merged: {', '.join(refused)}")


def _refuse_what_changed_since(state: State, difference: Difference, changes: Changes) -> None:
    before = changes.fingerprints_before
    changed = [path for path in difference.paths if fingerprint_of(state.file_of(path)) != before.get(path)]
    if changed:
        raise MergeError(f"no longer as the changes found it, so nothing was merged: {', '.join(changed)}")


def _commit(state: State, difference: Difference, changes: Changes) -> None:
    for path in [*difference.replaced, *difference.created]:
        write_in_one_rename(state.file_of(path), changes.contents_after[path])
    for path in difference.deleted:
        state.delete(path)
