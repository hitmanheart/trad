import filecmp
import shutil
from datetime import datetime
from pathlib import Path

# --- Configuration ---
ROOT_DIR = Path(__file__).resolve().parent
DOCS_DIR = ROOT_DIR / "DOCS"
SOURCE_FILE = ROOT_DIR / "README.md"


def create_snapshot():
    """Creates a timestamped snapshot of the README.md file in the DOCS directory
    if the content has changed since the last snapshot.
    """
    if not SOURCE_FILE.is_file():
        print(f"Error: Source file not found at '{SOURCE_FILE}'")
        return

    # Ensure the DOCS directory exists
    DOCS_DIR.mkdir(exist_ok=True)

    # Generate timestamped filename
    timestamp = datetime.now().strftime("%Y%m%d_%H%M")
    snapshot_filename = f"README_{timestamp}.md"
    snapshot_path = DOCS_DIR / snapshot_filename

    # Find the most recent snapshot to compare against
    existing_snapshots = sorted(
        DOCS_DIR.glob("README_*.md"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )

    if existing_snapshots:
        latest_snapshot = existing_snapshots[0]
        # Compare content to see if a new snapshot is needed
        if filecmp.cmp(SOURCE_FILE, latest_snapshot, shallow=False):
            print(
                f"Skipping snapshot: Content of README.md has not changed "
                f"since the last snapshot '{latest_snapshot.name}'.",
            )
            return

    # Copy the file since it's new or has changed
    try:
        shutil.copy2(SOURCE_FILE, snapshot_path)
        print(f"Snapshot created successfully: {snapshot_path}")
    except Exception as e:
        print(f"Error creating snapshot: {e}")


if __name__ == "__main__":
    create_snapshot()
