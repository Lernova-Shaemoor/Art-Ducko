"""Check an existing Bradley verdict against a freshly obtained GitHub PR snapshot."""

import argparse
import json
import re
import sys
from pathlib import Path


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key: {key}")
        result[key] = value
    return result


def document(path):
    value = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
    if not isinstance(value, dict):
        raise ValueError(f"expected an object in {path.name}")
    return value


def field(obj, key, kind):
    if not isinstance(obj, dict) or type(obj.get(key)) is not kind:
        raise ValueError(f"missing or invalid {key}")
    value = obj[key]
    if kind is str and not value.strip():
        raise ValueError(f"empty {key}")
    return value


def choice(obj, key, options):
    value = field(obj, key, str)
    if value not in options:
        raise ValueError(f"unknown {key}")
    return value


def identity(repository, number, base, head):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository) or number < 1:
        raise ValueError("invalid repository or PR number")
    for sha in (base, head):
        if not re.fullmatch(r"[0-9a-fA-F]{40}", sha):
            raise ValueError("expected a full GitHub commit SHA")
    return repository.casefold(), number, base.lower(), head.lower()


def check(receipt, current):
    choice(receipt, "schema", ("bradley/review/1",))
    reviewed = identity(field(receipt, "repository", str), field(receipt, "number", int),
                        field(receipt, "base_sha", str), field(receipt, "head_sha", str))
    reviewed_branch = field(receipt, "base_ref", str)
    reviewer = field(receipt, "reviewer", dict)
    choice(reviewer, "project", ("bradley",))
    choice(reviewer, "execution", ("independent-worker", "dedicated-session"))
    field(reviewer, "instance", str)
    verdict = choice(receipt, "verdict", ("approved", "changes requested", "blocked/unverified"))
    basis = field(receipt, "basis", list)
    if not basis or any(not isinstance(item, str) or not item.strip() for item in basis):
        raise ValueError("review evidence is missing or malformed")
    severities = []
    for finding in field(receipt, "findings", list):
        severities.append(choice(finding, "severity", ("blocking", "nonblocking", "unverified")))
        for key in ("reference", "evidence", "impact", "correction"):
            field(finding, key, str)
    if verdict == "approved" and any(level != "nonblocking" for level in severities):
        raise ValueError("approval contains unresolved blocking or unverified findings")
    if verdict == "changes requested" and "blocking" not in severities:
        raise ValueError("changes requested needs a blocking finding")

    base = field(current, "base", dict)
    target_branch = field(base, "ref", str)
    target = identity(field(field(base, "repo", dict), "full_name", str),
                      field(current, "number", int), field(base, "sha", str),
                      field(field(current, "head", dict), "sha", str))
    state = choice(current, "state", ("open", "closed"))
    merged = field(current, "merged", bool)
    if reviewed[:2] != target[:2]:
        return "different pull request", False
    if reviewed_branch != target_branch:
        return "target branch changed", False
    if reviewed[2:] != target[2:]:
        return "revision changed", False
    if state != "open" or merged:
        return "pull request closed", False
    return verdict, verdict == "approved"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("current_pr", type=Path, help="fresh GitHub REST pull request JSON")
    args = parser.parse_args(argv)
    try:
        reason, accepted = check(document(args.receipt), document(args.current_pr))
    except (OSError, ValueError, RecursionError) as error:
        print(json.dumps({"current_approval": False, "error": str(error)}), file=sys.stderr)
        return 2
    print(json.dumps({"current_approval": accepted, "reason": reason}))
    return 0 if accepted else 1


if __name__ == "__main__":
    sys.exit(main())
