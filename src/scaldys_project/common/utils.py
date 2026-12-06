"""
Windows-resilient file system utilities for scaldys-project.

All operations implement retry-with-backoff to handle transient lock errors
that commonly occur on Windows when OneDrive is actively synchronizing files.
The ``safe_*`` functions follow a consistent contract:

- Return silently on success.
- Raise on final failure (after all retries are exhausted).
- Are no-ops when the target does not exist (``safe_unlink``, ``safe_rmtree``).
"""

import logging
import os
import shlex
import shutil
import stat
import subprocess
import tempfile
import time
import uuid
from collections.abc import Callable, Sequence
from pathlib import Path
from subprocess import CalledProcessError, run
from typing import Any

from rich.markup import escape as markup_escape

logger = logging.getLogger(__name__)


def format_command(cmd: Sequence[str | os.PathLike[str]]) -> str:
    """
    Return *cmd* as one command line, quoted for the current platform's shell.

    Arguments containing spaces or special characters are quoted, so the
    line can be copied and run as is.

    Parameters
    ----------
    cmd : sequence of str or path-like
        The command and its arguments.

    Returns
    -------
    str
        The command line.
    """
    parts = [os.fspath(part) for part in cmd]
    if os.name == "nt":
        return subprocess.list2cmdline(parts)
    return shlex.join(parts)


def log_command(cmd: Sequence[str | os.PathLike[str]], cwd: Path | None = None) -> None:
    """
    Show the full command about to run in the terminal feedback.

    Parameters
    ----------
    cmd : sequence of str or path-like
        The command and its arguments.
    cwd : Path, optional
        The working directory the command runs in, shown when given.
    """
    line = f"  [dim]Command: {markup_escape(format_command(cmd))}"
    if cwd is not None:
        line += f"  (in {markup_escape(str(cwd))})"
    logger.info(line + "[/dim]")


def get_safe_temp_dir(path: Path) -> Path:
    """
    Find a temporary directory on the same drive as *path* to allow atomic rename.

    Parameters
    ----------
    path : Path
        The path to find a temporary directory for.

    Returns
    -------
    Path
        System temp directory if it shares the drive with *path*;
        otherwise the parent directory of *path*.
    """
    system_temp = Path(tempfile.gettempdir())
    try:
        # Use case-insensitive comparison for drive letters (e.g., 'C:' == 'c:')
        if system_temp.drive.lower() == path.drive.lower():
            return system_temp
    except (AttributeError, TypeError):
        pass
    return path.parent


def safe_rmtree(path: Path) -> None:
    """
    Safely remove a directory tree, handling read-only files and locks on Windows.

    Parameters
    ----------
    path : Path
        The directory tree to remove.

    Raises
    ------
    OSError
        If the directory cannot be removed after retries.
    """
    if not path.exists():
        return

    was_renamed = False
    # Try to rename the directory first to move it away from any active locks/syncing.
    if path.is_dir():
        temp_base = get_safe_temp_dir(path)
        for i in range(5):
            try:
                temp_path = temp_base / f"{path.name}.{uuid.uuid4().hex}.del"
                path.rename(temp_path)
                path = temp_path
                was_renamed = True
                break
            except (PermissionError, OSError):
                if temp_base != path.parent:
                    try:
                        temp_path = path.parent / f"{path.name}.{uuid.uuid4().hex}.del"
                        path.rename(temp_path)
                        path = temp_path
                        was_renamed = True
                        break
                    except (PermissionError, OSError):
                        pass

                if i == 4:
                    logger.debug(
                        f"Failed to rename {path} for deletion, proceeding with original path."
                    )
                    break
                time.sleep(0.1 * (2**i))

    def handle_error(func: Callable[[Any], None], path_item: Any, exc: Any) -> None:
        """Error handler for shutil.rmtree that retries with backoff."""
        for i in range(10):  # More retries for OneDrive
            try:
                if not os.access(path_item, os.W_OK):
                    try:
                        os.chmod(path_item, stat.S_IWRITE)
                    except OSError:
                        pass
                func(path_item)
                return
            except (PermissionError, OSError):
                if i == 9:
                    raise
                time.sleep(0.1 * (2**i))

    try:
        # Using onexc for Python 3.12+
        shutil.rmtree(path, onexc=handle_error)
    except Exception as e:
        # Final fallback for Windows
        if os.name == "nt":
            try:
                run(["cmd", "/c", "rd", "/s", "/q", str(path)], check=True, capture_output=True)
                return
            except CalledProcessError:
                pass

        if was_renamed:
            logger.warning(
                f"Note: Could not fully delete renamed garbage directory {path}: {e}. "
                "The original path was cleared, so the build will proceed."
            )
        else:
            logger.error(f"Failed to remove directory {path}: {e}")
            raise


def safe_unlink(path: Path) -> None:
    """
    Safely unlink a file, handling read-only files and locks on Windows.

    Parameters
    ----------
    path : Path
        The file to unlink.

    Raises
    ------
    RuntimeError
        If the file cannot be removed after retries.
    """
    if not path.exists():
        return
    for i in range(10):
        try:
            if not os.access(path, os.W_OK):
                os.chmod(path, stat.S_IWRITE)
            path.unlink()
            return
        except (PermissionError, OSError) as e:
            if i == 9:
                raise RuntimeError(f"Failed to remove {path} after retries: {e}") from e
            else:
                time.sleep(0.1 * (2**i))


def safe_empty_dir(path: Path) -> None:
    """
    Safely empty a directory without deleting the directory itself.

    Parameters
    ----------
    path : Path
        The directory to empty.  Created if it does not exist.
    """
    if not path.exists():
        path.mkdir(parents=True, exist_ok=True)
        return

    if not path.is_dir():
        safe_unlink(path)
        path.mkdir(parents=True, exist_ok=True)
        return

    # Efficient approach: move the entire directory aside and create a new empty one.
    temp_base = get_safe_temp_dir(path)
    temp_path = temp_base / f"{path.name}.{uuid.uuid4().hex}.del"

    try:
        path.rename(temp_path)
        path.mkdir(parents=True, exist_ok=True)
        safe_rmtree(temp_path)
    except (PermissionError, OSError) as e:
        logger.debug(
            f"Could not rename root {path} for cleaning: {e}. Falling back to item-by-item."
        )
        for item in path.iterdir():
            try:
                if item.is_dir():
                    safe_rmtree(item)
                else:
                    safe_unlink(item)
            except (OSError, RuntimeError) as ex:
                logger.warning(f"Could not remove {item} while emptying {path}: {ex}")


def safe_copy(src: Path, dst: Path) -> None:
    """
    Safely copy a file with retries for Windows/OneDrive.

    Parameters
    ----------
    src : Path
        The source file path.
    dst : Path
        The destination file path.

    Raises
    ------
    OSError
        If the file cannot be copied after retries.
    """
    for i in range(10):
        try:
            shutil.copy2(src, dst)
            return
        except (PermissionError, OSError) as e:
            if i == 9:
                logger.error(f"Failed to copy {src} to {dst}: {e}")
                raise
            time.sleep(0.1 * (2**i))


def safe_copytree(src: Path, dst: Path, **kwargs: Any) -> None:
    """
    Safely copy a directory tree with retries.

    Parameters
    ----------
    src : Path
        The source directory.
    dst : Path
        The destination directory.
    **kwargs : Any
        Passed through to ``shutil.copytree``.

    Raises
    ------
    OSError
        If the tree cannot be copied after retries.
    """
    for i in range(10):
        try:
            shutil.copytree(src, dst, **kwargs)
            return
        except (PermissionError, OSError) as e:
            if i == 9:
                logger.error(f"Failed to copy tree {src} to {dst}: {e}")
                raise
            time.sleep(0.1 * (2**i))


def safe_rename(src: Path, dst: Path) -> None:
    """
    Safely rename a file or directory with retries.

    Parameters
    ----------
    src : Path
        The source path.
    dst : Path
        The destination path.  Removed first if it already exists.

    Raises
    ------
    OSError
        If the rename cannot be completed after retries.
    """
    for i in range(10):
        try:
            if dst.exists():
                if dst.is_dir():
                    safe_rmtree(dst)
                else:
                    safe_unlink(dst)
            os.rename(src, dst)
            return
        except (PermissionError, OSError) as e:
            if i == 9:
                logger.error(f"Failed to rename {src} to {dst}: {e}")
                raise
            time.sleep(0.1 * (2**i))
