"""Create a separate private build checkout for one repository and phone model."""
import argparse
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = "templates/updates.yml"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, help="Destination OWNER/NAME")
    parser.add_argument("--model", required=True, help="Exact Android ro.product.model")
    parser.add_argument("--out", type=Path, required=True, help="New directory outside this clone")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9][A-Za-z0-9._-]*", args.repo):
        parser.error("Expected a GitHub owner and repository name")
    if args.repo.lower() == "qazi0/automated-morphe-updates" or args.repo.lower().endswith(".git"):
        parser.error("Choose a separate private destination")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._()-]{0,100}", args.model):
        parser.error("Unexpected phone model format")
    out = args.out.resolve()
    if out.exists() or out.is_relative_to(ROOT):
        parser.error("Use a new directory outside this clone")

    def git(*arguments):
        return subprocess.check_output(["git", "-C", str(ROOT), *arguments], text=True)

    paths = git("ls-tree", "-r", "--name-only", "HEAD", "--", "scripts", "config",
                "tests", WORKFLOW, ".gitignore", "README.md", "docs/agent-setup.md").splitlines()
    if WORKFLOW not in paths:
        parser.error("Run this helper from the public source clone")
    out.mkdir(parents=True)
    for name in paths:
        data = git("show", f"HEAD:{name}")
        data = re.sub(r"TEMPLATEOWNER/TEMPLATEREPO|TEMPLATEOWNER|TEMPLATEMODEL",
                      lambda m: {"TEMPLATEOWNER/TEMPLATEREPO": args.repo,
                                 "TEMPLATEOWNER": args.repo.split("/")[0],
                                 "TEMPLATEMODEL": args.model}[m[0]], data)
        dest = out / (".github/workflows/updates.yml" if name == WORKFLOW else name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(data)
    print(f"Prepared {out} for {args.repo}. Continue at README step 2.")


if __name__ == "__main__":
    main()
