#!/usr/bin/env python3
"""Gitä¸ä¼ éªè¯èæ¬ - åºäºå¤ä»½èæ¬çæé¤è§å
ç¡®ä¿åªä¸ä¼ åºè¯¥ä¸ä¼ çæä»¶å°Git
"""

from pathlib import Path

# å¯¼å¥å¤ä»½å·¥å·
from create_backup import ProjectBackup


def validate_git_upload() -> bool:
    """éªè¯Gitä¸ä¼ æä»¶æ¯å¦ç¬¦åå¤ä»½èæ¬çæé¤è§å"""
    print("ð Gitä¸ä¼ æä»¶éªè¯å·¥ä½")
    print("=" * 50)

    # è·ååºè¯¥ä¸ä¼ çæä»¶åè¡¨ï¼åºäºå¤ä»½èæ¬
    backup_tool = ProjectBackup(".")
    expected_files = set(backup_tool.get_files_to_backup())

    # è·åGitè·è¸ªçæä»¶
    git_tracked_files = get_git_tracked_files()

    print(f"â å¤ä»½èæ¬åå«æä»¶æ°: {len(expected_files)}")
    print(f"ð Gitè·è¸ªæä»¶æ°: {len(git_tracked_files)}")

    # æ£æ¥ä¸åºè¯¥è¢«Gitè·è¸ªçæä»¶
    problematic_files = git_tracked_files - expected_files

    if problematic_files:
        print(f"\nâ åç° {len(problematic_files)} ä¸ªä¸åºè¯¥è¢«Gitè·è¸ªçæä»¶:")
        for file in sorted(problematic_files)[:10]:  # åªæ¾ç¤ºå10ä¸ª
            print(f"  - {file}")
        if len(problematic_files) > 10:
            print(f"  - ... è¿æ {len(problematic_files) - 10} ä¸ªæä»¶")

        return False
    print("\nâ ææGitè·è¸ªçæä»¶é½ç¬¦åå¤ä»½èæ¬çæé¤è§å")
    return True


def get_git_tracked_files() -> set[Path]:
    """è·åGitè·è¸ªçæææä»¶"""
    import subprocess

    try:
        # è·åGitè·è¸ªçæææä»¶
        result = subprocess.run(
            ["git", "ls-files"], check=False, capture_output=True, text=True, cwd="."
        )

        if result.returncode == 0:
            files = result.stdout.strip().split("\n")
            return set(Path(file) for file in files if file.strip())
        print(f"â ï¸ è·åGitè·è¸ªæä»¶å¤±è´¥: {result.stderr}")
        return set()

    except (OSError, subprocess.SubprocessError) as e:
        print(f"â ï¸ æ§è¡Gitå½ä»¤å¤±è´¥: {e}")
        return set()


def create_git_upload_guide() -> None:
    """åå»ºGitä¸ä¼ æå"""
    print("\nð Gitä¸ä¼ ä½ä¸æå")
    print("=" * 50)
    print("1. é¦åæ´æ°.gitignoreæä»¶:")
    print("   echo '/data/' >> .gitignore")
    print("   echo '/backups/' >> .gitignore")
    print("   echo '/docker_data/' >> .gitignore")
    print("\n2. ä»Gitä¸­ç§»é¤ä¸åºè¯¥è·è¸ªçæä»¶:")
    print("   git rm -r --cached data/")
    print("   git rm -r --cached backups/")
    print("   git rm -r --cached docker_data/")
    print("\n3. æäº¤æ´æ¹:")
    print("   git add .gitignore")
    print("   git commit -m 'fix: æ´æ°.gitignoreæé¤è§å'")
    print("\n4. å¨Trae IDEä¸­ä½¿ç¨æºä»£ç ç®¡çå¨æäº¤æ¶:")
    print("   - åªä¼æ¾ç¤ºåºè¯¥ä¸ä¼ çæä»¶")
    print("   - é¿åäºå¾å¤ä¸ä¸ä¼ æä»¶çRuffæ£æ¥")


def validate_git_files() -> bool:
    """éªè¯Gitæä»¶éç½®"""
    return validate_git_upload()


def main() -> None:
    """ä¸»å½æ°"""
    if not validate_git_files():
        print("\nâ åç°é®é¢ï¼å»ºè®®ä¿®å¤.gitignoreæä»¶")
        # è¯¢é®æ¯å¦èªå¨ä¿®å¤
        response = input("\nâ æ¯å¦èªå¨ä¿®å¤.gitignoreæä»¶ï¼(y/N): ").strip().lower()
        if response == "y":
            fix_gitignore()
    else:
        print("\nâ Gitéç½®æ­£å¸¸ï¼å¯ä»¥ç´æ¥ä½¿ç¨Trae IDEçæäº¤åè½")


def fix_gitignore() -> None:
    """èªå¨ä¿®å¤.gitignoreæä»¶"""
    gitignore_path = Path(".gitignore")

    # éè¦æé¤çç®å½åæä»¶
    excludes = [
        "# æ°æ®æä»¶",
        "/data/",
        "/backups/",
        "/docker_data/",
        "# ä¸´æ¶æä»¶",
        "/tmp/",
        "/temp/",
        "# èæç¯å¢",
        "/.venv/",
        "/venv/",
        "/env/",
    ]

    # æ£æ¥æ¯å¦å·²ç»å­å¨è¿äºè§å
    existing_content = gitignore_path.read_text(encoding="utf-8")

    with open(gitignore_path, "a", encoding="utf-8") as f:
        for exclude in excludes:
            if exclude not in existing_content:
                f.write(f"\n{exclude}")

    print("â .gitignoreæä»¶å·²æ´æ°")
    print("ð¡ è¯·è¿è¡: git rm -r --cached data/ backups/ docker_data/")


if __name__ == "__main__":
    main()
