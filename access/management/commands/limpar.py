"""`python manage.py limpar`: the photos and recordings that nothing uses any more.

Deleting or replacing a photo in the panel leaves its file in the media folder,
and every backup takes it. Without options this command only lists those files;
with --apagar it erases them, after a typed confirmation.

The smaller copies of those photos, and the clean copies of those recordings, stay
in the cache folder: they are counted and erased too.
"""
import re
import unicodedata
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.template.defaultfilters import filesizeformat
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from access.management.commands.backup import listed
from family.images import CLEAN_FOLDER, WIDTHS, copies_of, media_fields

CONFIRMATION = "apagar"
_COPY = re.compile(r"[0-9a-f]{20}\.[a-z0-9]+")  # how the cache names a copy


def _plain(name) -> str:
    """The same text for two ways of writing a file name (accents, capitals)."""
    return unicodedata.normalize("NFC", str(name)).casefold()


def _names_in_use() -> set[str]:
    return {
        name
        for model, field in media_fields()
        for name in model.objects.exclude(**{field: ""}).values_list(field, flat=True)
    }


def _files_of(root: Path) -> list[Path]:
    """The files that are really inside the folder.

    A link, or a Windows junction, shows files that are somewhere else (in another
    folder of the photos, or in somebody's documents): it is never entered.
    """
    files = []
    for folder, folders, names in root.walk():
        folders[:] = [name for name in folders if (folder / name).resolve() == folder / name]
        files += [folder / name for name in names if (folder / name).resolve() == folder / name]
    return sorted(files)


def unused_files() -> list[Path]:
    """The files of the media folder that no record of the database uses."""
    root = Path(settings.MEDIA_ROOT).resolve()
    names = _names_in_use()
    plain_names = {_plain(name) for name in names}
    # Two names can lead to one file: compare the files too, not only the names.
    real = [(root / name).stat() for name in names if (root / name).is_file()]
    identities = {(file.st_dev, file.st_ino) for file in real}
    unused = []
    for path in _files_of(root):
        file = path.stat()
        if _plain(path.relative_to(root).as_posix()) in plain_names:
            continue
        if (file.st_dev, file.st_ino) not in identities:
            unused.append(path)
    return unused


def unused_copies() -> tuple[list[Path], list[str]]:
    """The copies in the cache that no photo or recording in use needs.

    Also the names in use whose original is missing. Then no copy is given: which
    ones are theirs is unknown, and they may be all that is left of those photos.
    """
    root = Path(settings.RAIZES_CACHE_DIR).resolve()
    # The files first: a photo added in the meantime already has its name in the database.
    found = [
        path
        for folder in (*map(str, WIDTHS), CLEAN_FOLDER)
        for path in _files_of(root / folder)
        if _COPY.fullmatch(path.name)
    ]
    needed, lost = set(), []
    for name in sorted(_names_in_use()):
        copies = copies_of(name)
        needed.update(root / copy for copy in copies)
        if not copies:
            lost.append(name)
    return ([], lost) if lost else ([path for path in found if path not in needed], [])


class Command(BaseCommand):
    # Translated when argparse reads it (a lazy text crashes `--help`).
    @property
    def help(self):
        return _("Lists the photos and recordings that the site no longer uses, and can erase them.")

    def add_arguments(self, parser):
        parser.add_argument(
            "--apagar", action="store_true", help=_("Erase the files listed, after asking.")
        )

    def handle(self, *args, **options):
        files = unused_files()
        copies, lost = unused_copies()
        if lost:
            self.stdout.write(
                self.style.WARNING(
                    _(
                        "The originals of these photos or recordings are missing, so no smaller copy "
                        "will be erased (it may be all that is left of them):%(files)s"
                    )
                    % {"files": listed(lost)}
                )
            )
        if not files and not copies:
            if not lost:
                self.stdout.write(self.style.SUCCESS(_("Every photo and recording is in use.")))
            return
        if files:
            self.list_files(files)
        if copies:
            size = filesizeformat(sum(path.stat().st_size for path in copies))
            self.stdout.write(
                ngettext(
                    "In %(folder)s: %(count)d copy of a photo or recording no longer used, %(size)s.",
                    "In %(folder)s: %(count)d copies of photos or recordings no longer used, %(size)s.",
                    len(copies),
                )
                % {"folder": settings.RAIZES_CACHE_DIR, "count": len(copies), "size": size}
            )
        if not options["apagar"]:
            self.stdout.write(_("Nothing was erased. To erase them: python manage.py limpar --apagar"))
            return
        if not self.confirmed():
            self.stdout.write(_("Nothing was erased."))
            return
        erased = self.erase(files)
        # Looked for again: a photo may have come into use in the meantime.
        for path in unused_copies()[0]:
            path.unlink(missing_ok=True)
            erased += 1
        self.stdout.write(self.style.SUCCESS(_("Files erased: %(count)d.") % {"count": erased}))

    def list_files(self, files) -> None:
        root = Path(settings.MEDIA_ROOT).resolve()
        self.stdout.write(_("Files in %(folder)s that nothing on the site uses:") % {"folder": root})
        sizes = [path.stat().st_size for path in files]
        for path, size in zip(files, sizes):
            self.stdout.write(f"  {path.relative_to(root).as_posix()} ({filesizeformat(size)})")
        self.stdout.write(
            ngettext("Total: %(count)d file, %(size)s.", "Total: %(count)d files, %(size)s.", len(files))
            % {"count": len(files), "size": filesizeformat(sum(sizes))}
        )

    def erase(self, files) -> int:
        erased, names, unused = 0, None, []
        for path in files:
            # Asked again before each one: a photo may have been added in the meantime.
            names_now = _names_in_use()
            if names_now != names:
                names, unused = names_now, unused_files()
            if path in unused and path.resolve() == path:
                path.unlink(missing_ok=True)
                erased += 1
        return erased

    def confirmed(self) -> bool:
        self.stdout.write(
            _(
                "They will be erased for good. Only the backups you already made, and the sites you "
                "already exported or published, will still have them."
            )
        )
        question = _("Type %(word)s to erase them: ") % {"word": CONFIRMATION}
        try:
            return input(question).strip().lower() == CONFIRMATION
        except EOFError:  # nobody is there to answer
            return False
