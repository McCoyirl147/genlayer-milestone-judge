import json
import pytest

SPEC = "https://example.org/specs/landing-page"
DELIV = "https://example.org/work/landing-page-v1"
DELIV2 = "https://example.org/work/landing-page-v2"
CLIENT = "0x" + "11" * 20
WORKER = "0x" + "22" * 20
STRANGER = "0x" + "33" * 20
CRITERIA = [
    "Page has a headline naming the product",
    "Page has a contact form with email field",
    "Page loads a pricing table with three tiers",
]


def _llm(payload):
    return json.dumps(json.dumps(payload))


def _pages(vm):
    vm.mock_web(r"example\.org/specs/landing-page", {"status": 200, "body": "<html><body>Spec: landing page for Solar Saver.</body></html>"})
    vm.mock_web(r"example\.org/work/landing-page-v1", {"status": 200, "body": "<html><body><h1>Solar Saver</h1><form><input name=email></form></body></html>"})
    vm.mock_web(r"example\.org/work/landing-page-v2", {"status": 200, "body": "<html><body><h1>Solar Saver</h1><form><input name=email></form><table>Basic Standard Premium</table></body></html>"})


def _judgement(statuses, reasoning="Judged from the live pages."):
    return _llm({"criteria": [{"status": s, "note": "n"} for s in statuses], "reasoning": reasoning})


def _open(vm, c):
    with vm.prank(CLIENT):
        return c.open_milestone("Landing page", SPEC, CRITERIA, WORKER)


def _submit(vm, c, mid, url=DELIV):
    with vm.prank(WORKER):
        c.submit_deliverable(mid, url)


def test_open_and_views(direct_vm, direct_deploy):
    direct_vm.check_pickling = True
    c = direct_deploy("contracts/milestone_judge.py")
    assert c.get_milestone_count() == 0
    mid = _open(direct_vm, c)
    assert mid == 1
    m = json.loads(c.get_milestone(mid))
    assert m["status"] == "open"
    assert m["client"] == CLIENT
    assert m["worker"] == WORKER
    assert m["criteria"] == CRITERIA
    assert c.get_latest_verdict(mid) == ""
    assert c.get_milestone_count() == 1


def test_open_validation(direct_vm, direct_deploy):
    c = direct_deploy("contracts/milestone_judge.py")
    with direct_vm.prank(CLIENT):
        with direct_vm.expect_revert("Invalid spec URL"):
            c.open_milestone("x", "http://insecure.example.org/spec", CRITERIA, WORKER)
        with direct_vm.expect_revert("between 1 and"):
            c.open_milestone("x", SPEC, [], WORKER)
        with direct_vm.expect_revert("Worker must be"):
            c.open_milestone("x", SPEC, CRITERIA, "bob")
        with direct_vm.expect_revert("different addresses"):
            c.open_milestone("x", SPEC, CRITERIA, CLIENT)
    with direct_vm.expect_revert("does not exist"):
        c.get_milestone(99)


def test_only_worker_submits_and_state_rules(direct_vm, direct_deploy):
    c = direct_deploy("contracts/milestone_judge.py")
    mid = _open(direct_vm, c)
    with direct_vm.prank(STRANGER):
        with direct_vm.expect_revert("Only the assigned worker"):
            c.submit_deliverable(mid, DELIV)
    with direct_vm.expect_revert("Nothing to judge"):
        c.judge(mid)
    _submit(direct_vm, c, mid)
    assert c.get_status(mid) == "submitted"
    with direct_vm.prank(WORKER):
        with direct_vm.expect_revert("Cannot submit"):
            c.submit_deliverable(mid, DELIV2)


def test_partial_gives_needs_revision_then_resubmit_accepts(direct_vm, direct_deploy):
    direct_vm.check_pickling = True
    c = direct_deploy("contracts/milestone_judge.py")
    mid = _open(direct_vm, c)
    _submit(direct_vm, c, mid)
    _pages(direct_vm)
    direct_vm.mock_llm(r"neutral reviewer", _judgement(["met", "met", "not_met"]))
    v = json.loads(c.judge(mid))
    assert v["verdict"] == "needs_revision"
    assert v["criteria"] == ["met", "met", "not_met"]
    assert c.get_status(mid) == "needs_revision"

    _submit(direct_vm, c, mid, DELIV2)
    direct_vm.clear_mocks()
    _pages(direct_vm)
    direct_vm.mock_llm(r"neutral reviewer", _judgement(["met", "met", "met"]))
    v = json.loads(c.judge(mid))
    assert v["verdict"] == "accepted"
    assert c.get_status(mid) == "accepted"
    m = json.loads(c.get_milestone(mid))
    assert len(m["history"]) == 2 and m["submissions"] == 2
    assert c.get_total_judgements() == 2


def test_all_not_met_is_rejected(direct_vm, direct_deploy):
    c = direct_deploy("contracts/milestone_judge.py")
    mid = _open(direct_vm, c)
    _submit(direct_vm, c, mid)
    _pages(direct_vm)
    direct_vm.mock_llm(r"neutral reviewer", _judgement(["not_met", "not_met", "not_met"]))
    assert json.loads(c.judge(mid))["verdict"] == "rejected"


def test_bad_judge_output_reverts(direct_vm, direct_deploy):
    c = direct_deploy("contracts/milestone_judge.py")
    mid = _open(direct_vm, c)
    _submit(direct_vm, c, mid)
    _pages(direct_vm)
    direct_vm.mock_llm(r"neutral reviewer", _judgement(["met", "met"]))
    with direct_vm.expect_revert("one status per criterion"):
        c.judge(mid)
    assert c.get_status(mid) == "submitted"


def test_unreachable_deliverable_reverts(direct_vm, direct_deploy):
    c = direct_deploy("contracts/milestone_judge.py")
    mid = _open(direct_vm, c)
    _submit(direct_vm, c, mid)
    direct_vm.mock_web(r"example\.org/specs/landing-page", {"status": 200, "body": "spec"})
    direct_vm.mock_web(r"example\.org/work/landing-page-v1", {"status": 404, "body": "missing"})
    with direct_vm.expect_revert("Failed to fetch deliverable"):
        c.judge(mid)


def test_validator_agreement_rules(direct_vm, direct_deploy):
    c = direct_deploy("contracts/milestone_judge.py")
    mid = _open(direct_vm, c)
    _submit(direct_vm, c, mid)
    _pages(direct_vm)
    direct_vm.mock_llm(r"neutral reviewer", _judgement(["met", "met", "not_met"]))
    c.judge(mid)

    # Same criterion results, different wording: agree
    direct_vm.clear_mocks()
    _pages(direct_vm)
    direct_vm.mock_llm(r"neutral reviewer", _judgement(["met", "met", "not_met"], "Different phrasing."))
    assert direct_vm.run_validator() is True

    # Same overall verdict but different criterion breakdown: disagree
    direct_vm.clear_mocks()
    _pages(direct_vm)
    direct_vm.mock_llm(r"neutral reviewer", _judgement(["met", "partial", "not_met"]))
    assert direct_vm.run_validator() is False

    # Opposite outcome: disagree
    direct_vm.clear_mocks()
    _pages(direct_vm)
    direct_vm.mock_llm(r"neutral reviewer", _judgement(["met", "met", "met"]))
    assert direct_vm.run_validator() is False


def test_appeal_once_by_party_and_final(direct_vm, direct_deploy):
    direct_vm.check_pickling = True
    c = direct_deploy("contracts/milestone_judge.py")
    mid = _open(direct_vm, c)
    with direct_vm.prank(WORKER):
        with direct_vm.expect_revert("only appeal after a verdict"):
            c.appeal(mid, "too early")
    _submit(direct_vm, c, mid)
    _pages(direct_vm)
    direct_vm.mock_llm(r"neutral reviewer", _judgement(["met", "met", "not_met"]))
    c.judge(mid)

    with direct_vm.prank(STRANGER):
        with direct_vm.expect_revert("Only the client or the worker"):
            c.appeal(mid, "I disagree")

    direct_vm.clear_mocks()
    _pages(direct_vm)
    direct_vm.mock_llm(r"THIS IS AN APPEAL", _judgement(["met", "met", "partial"]))
    with direct_vm.prank(WORKER):
        a = json.loads(c.appeal(mid, "The pricing table is linked in the footer, please re-check."))
    assert a["kind"] == "appeal" and a["appealed_by_role"] == "worker"
    assert a["verdict"] == "needs_revision"
    assert c.get_status(mid) == "final_needs_revision"

    with direct_vm.prank(CLIENT):
        with direct_vm.expect_revert("only appeal after a verdict"):
            c.appeal(mid, "again")
    with direct_vm.prank(WORKER):
        with direct_vm.expect_revert("Cannot submit"):
            c.submit_deliverable(mid, DELIV2)


def test_cancel_rules(direct_vm, direct_deploy):
    c = direct_deploy("contracts/milestone_judge.py")
    mid = _open(direct_vm, c)
    with direct_vm.prank(WORKER):
        with direct_vm.expect_revert("Only the client can cancel"):
            c.cancel_milestone(mid)
    with direct_vm.prank(CLIENT):
        c.cancel_milestone(mid)
    assert c.get_status(mid) == "cancelled"
