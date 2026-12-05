# -*- coding: utf-8 -*-
"""
FastLocations Data Refresh - deploy rebuilt data to Railway
===========================================================
The scoring API on Railway deploys from the `main` branch of the Projects
repo. A refresh only rewrites files on this PC; nothing reaches the live
scorer until those files are committed and pushed. This module does that
step, and only when asked ("Deploy now" in the UI, or the command line).

    python refresh_deploy.py            what would be deployed (changes nothing)
    python refresh_deploy.py --test     also run the test gate (changes nothing)
    python refresh_deploy.py --deploy   test, commit, push to main

What it will and will not do:

  * Commits ONLY the data files the registry names (plus their tracked
    _meta sidecars). Work in progress in scorer.py, intake.js and so on is
    never included.
  * Tests what Railway will actually run: the committed code plus the new
    data, exported to a temp folder - not the working folder, whose scorer.py
    may carry edits that are not deployed.
  * Refuses to push when origin/main has moved, or when this branch carries
    commits of your own that are not on main yet (pushing would deploy them).
  * Nothing is committed unless the tests pass and the push is clear to go.
"""

import os
import shutil
import subprocess
import sys
import tarfile
import tempfile

import refresh_engine as eng
import refresh_registry as reg

BRANCH = "main"
TRAILER = "Auto-deploy: data-refresh-tool"
# commits these tools make themselves; anything else ahead of main is the
# owner's own work and must not ride along with a data push
AUTO_TRAILERS = (TRAILER, "Auto-sync: organizations-editor")
# registered so the inventory is honest, but owned by the Organizations editor
EXCLUDE = {"organizations.json"}
TESTS = ["test_scorer.py", "test_labor.py"]


def repo_dir(cfg=None):
    cfg = cfg or eng.load_config()
    return eng.resolve(cfg.get("data_dir", ".."))


def _git(repo, *args, timeout=120, binary=False):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    kw = {"creationflags": 0x08000000} if os.name == "nt" else {}
    r = subprocess.run(["git", "-C", repo] + list(args), capture_output=True,
                       timeout=timeout, env=env, **kw)
    if binary:
        return r.returncode, r.stdout, r.stderr.decode("utf-8", "replace").strip()
    return (r.returncode, r.stdout.decode("utf-8", "replace").strip(),
            r.stderr.decode("utf-8", "replace").strip())


def candidates(repo):
    """{file: dataset title} for every file a refresh can write."""
    out = {}
    for d in reg.DATASETS:
        for name in eng.outputs_of(d):
            if name in EXCLUDE:
                continue
            out.setdefault(name, d["title"])
            side = os.path.splitext(name)[0] + "_meta.json"
            if os.path.exists(os.path.join(repo, side)):
                out.setdefault(side, d["title"] + " (provenance)")
    return out


def pending(cfg=None):
    """Rebuilt files that differ from the last commit.
    Returns {"files": [{file, title, state, added, removed}], "ignored": [names]}."""
    repo = repo_dir(cfg)
    cand = candidates(repo)
    names = sorted(cand)
    code, out, err = _git(repo, "status", "--porcelain", "--", *names)
    if code:
        raise RuntimeError("git status failed: %s" % err)
    files = []
    for line in out.splitlines():
        # _git() strips the output, which eats the first line's leading space,
        # so split on whitespace rather than on fixed columns
        bits = line.strip().split(None, 1)
        if len(bits) != 2:
            continue
        state, name = bits[0], bits[1].strip().strip('"')
        if name not in cand:
            continue
        files.append({"file": name, "title": cand[name], "added": None, "removed": None,
                      "state": "new" if state == "??" else "changed"})
    changed = [f["file"] for f in files if f["state"] == "changed"]
    if changed:
        for line in _git(repo, "diff", "--numstat", "HEAD", "--", *changed)[1].splitlines():
            parts = line.split("\t")
            hit = next((f for f in files if len(parts) == 3 and f["file"] == parts[2]), None)
            if hit and parts[0].isdigit():
                hit["added"], hit["removed"] = int(parts[0]), int(parts[1])
    # a file .gitignore hides can never deploy, however often it is rebuilt
    ignored = []
    here = [n for n in names if os.path.exists(os.path.join(repo, n))]
    if here:
        tracked = set(_git(repo, "ls-files", "--", *here)[1].splitlines())
        loose = [n for n in here if n not in tracked]
        if loose:
            ignored = _git(repo, "check-ignore", "--", *loose)[1].splitlines()
    return {"files": files, "ignored": ignored}


def push_guard(repo, fetch=True):
    """'' when a push to main is clear to go, otherwise the reason it is not."""
    if fetch:
        code, _, err = _git(repo, "fetch", "origin", BRANCH, timeout=180)
        if code:
            return "could not reach GitHub (fetch failed): %s" % err
    if _git(repo, "merge-base", "--is-ancestor", "origin/" + BRANCH, "HEAD")[0]:
        return ("origin/%s has commits this folder does not - pull them into Projects first"
                % BRANCH)
    ahead = _git(repo, "rev-list", "origin/%s..HEAD" % BRANCH)[1].split()
    foreign = [c for c in ahead
               if not any(t in _git(repo, "log", "-1", "--format=%B", c)[1] for t in AUTO_TRAILERS)]
    if foreign:
        return ("this branch has %d commit(s) of your own that are not on %s yet, and pushing "
                "would deploy them too. Push or merge them yourself first." % (len(foreign), BRANCH))
    return ""


def preview(cfg=None, fetch=False):
    repo = repo_dir(cfg)
    p = pending(cfg)
    p["blocked"] = push_guard(repo, fetch=fetch) if p["files"] else ""
    p["unpushed"] = len(_git(repo, "rev-list", "origin/%s..HEAD" % BRANCH)[1].split())
    p["branch"] = BRANCH
    return p


def run_tests(repo, files, log=print):
    """Run the scorer tests against exactly what Railway would get: the last
    commit plus the rebuilt files. True when every test file exits 0."""
    tmp = tempfile.mkdtemp(prefix="fl_deploy_test_")
    try:
        code, tar_bytes, err = _git(repo, "archive", "--format=tar", "HEAD",
                                    timeout=300, binary=True)
        if code:
            log("[test] could not export the last commit: %s" % err)
            return False
        tar_path = os.path.join(tmp, "_head.tar")
        with open(tar_path, "wb") as fh:
            fh.write(tar_bytes)
        tree = os.path.join(tmp, "tree")
        with tarfile.open(tar_path) as tf:
            tf.extractall(tree)
        for name in files:
            shutil.copy2(os.path.join(repo, name), os.path.join(tree, name))
        log("[test] committed code + %d rebuilt file(s), in a temp copy" % len(files))
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
        kw = {"creationflags": 0x08000000} if os.name == "nt" else {}
        ok = True
        for t in TESTS:
            if not os.path.exists(os.path.join(tree, t)):
                log("[test] %s is not in the repo - skipped" % t)
                continue
            try:
                r = subprocess.run([sys.executable, t], cwd=tree, capture_output=True,
                                   timeout=1200, env=env, **kw)
            except subprocess.TimeoutExpired:
                log("[test] %s did not finish in 20 minutes - FAILED" % t)
                ok = False
                continue
            text = (r.stdout + b"\n" + r.stderr).decode("utf-8", "replace").strip()
            tail = [ln for ln in text.splitlines() if ln.strip()]
            if r.returncode:
                ok = False
                log("[test] %s FAILED (exit %d)" % (t, r.returncode))
                for ln in tail[-25:]:
                    log("        " + ln)
            else:
                log("[test] %s passed%s" % (t, " - " + tail[-1] if tail else ""))
        return ok
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def deploy(cfg=None, log=print, push=True):
    """Test, commit and push the rebuilt data files. push=False stops after the
    tests and changes nothing. Returns {"ok", "pushed", "commit", "message"}."""
    out = {"ok": False, "pushed": False, "commit": "", "message": ""}

    def stop(msg):
        out["message"] = msg
        log("[deploy] " + msg)
        return out

    repo = repo_dir(cfg)
    p = pending(cfg)
    for name in p["ignored"]:
        log("[deploy] note: %s is hidden by .gitignore and cannot deploy until it is whitelisted"
            % name)
    files = p["files"]
    names = [f["file"] for f in files]
    unpushed = _git(repo, "rev-list", "origin/%s..HEAD" % BRANCH)[1].split()
    if not files and not unpushed:
        out["ok"] = True
        return stop("nothing to deploy - every rebuilt file is already on %s" % BRANCH)

    log("[deploy] %d file(s) to deploy:" % len(files))
    for f in files:
        size = ("" if f["added"] is None else "  +%d / -%d lines" % (f["added"], f["removed"]))
        log("           %s  (%s)%s" % (f["file"], f["title"], size))

    blocked = push_guard(repo, fetch=True)
    if blocked:
        return stop("not deployed: " + blocked)

    if files:
        if not run_tests(repo, names, log):
            return stop("not deployed: the scorer tests failed with the new data. "
                        "Nothing was committed.")
        if not push:
            out["ok"] = True
            return stop("test run only - nothing committed or pushed")
        new = [f["file"] for f in files if f["state"] == "new"]
        if new and _git(repo, "add", "--", *new)[0]:
            return stop("git add failed for %s" % ", ".join(new))
        msg = ("Refresh scoring data (Data Refresh tool)\n\n"
               + "\n".join("- %s: %s" % (f["file"], f["title"]) for f in files)
               + "\n\n" + TRAILER)
        code, _, err = _git(repo, "commit", "-m", msg, "--", *names)
        if code:
            return stop("commit failed: %s" % err)
        # OneDrive can swallow git's object writes; check every blob landed
        for name in names:
            if _git(repo, "cat-file", "-e", "HEAD:" + name)[0]:
                return stop("commit made but the object for %s is missing (OneDrive) - "
                            "run git fsck in Projects before pushing" % name)
        log("[deploy] committed %s" % _git(repo, "rev-parse", "--short", "HEAD")[1])
    elif not push:
        out["ok"] = True
        return stop("test run only - nothing committed or pushed")

    code, _, err = _git(repo, "push", "origin", "HEAD:" + BRANCH, timeout=300)
    if code:
        return stop("committed but NOT pushed: %s. Press Deploy now again to retry." % err)
    head = _git(repo, "rev-parse", "--short", "HEAD")[1]
    # keep the working branch's remote copy level too, when that is a plain fast-forward
    cur = _git(repo, "rev-parse", "--abbrev-ref", "HEAD")[1]
    if cur not in ("HEAD", BRANCH) and not _git(repo, "rev-parse", "--verify", "origin/" + cur)[0] \
            and not _git(repo, "merge-base", "--is-ancestor", "origin/" + cur, "HEAD")[0]:
        _git(repo, "push", "origin", "HEAD:" + cur, timeout=300)
    out.update(ok=True, pushed=True, commit=head)
    return stop("pushed %s to %s - Railway redeploys the scoring API in a minute or two"
                % (head, BRANCH))


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    if arg == "--deploy":
        sys.exit(0 if deploy()["ok"] else 1)
    if arg == "--test":
        sys.exit(0 if deploy(push=False)["ok"] else 1)
    pv = preview(fetch=True)
    for f in pv["files"]:
        print("%-8s %s  (%s)" % (f["state"], f["file"], f["title"]))
    for n in pv["ignored"]:
        print("ignored  %s  (hidden by .gitignore - cannot deploy)" % n)
    if not pv["files"]:
        print("nothing to deploy")
    if pv["blocked"]:
        print("BLOCKED: " + pv["blocked"])
