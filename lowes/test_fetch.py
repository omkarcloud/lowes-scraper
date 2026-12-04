"""The transport's answers to what the box browser hands back (no network)."""
import pytest

from lowes import fetch as F


def _box_answer(monkeypatch, status, body):
    monkeypatch.setattr(F, "_box_call", lambda label, **kw: {"status": status, "body": body, "final_url": ""})


def test_a_product_without_an_faq_has_an_empty_faq(monkeypatch):
    # The FAQ service answers 204 No Content for a product without one
    # (5019325515, 2026-12-04): that is no FAQ, not a failed product.
    _box_answer(monkeypatch, 204, "")
    assert F.fetch_product_faq("5019325515") == []


def test_the_faq_is_read_and_a_failure_still_fails(monkeypatch):
    _box_answer(monkeypatch, 200, '[{"question": "Is it brushless?", "answer": "Yes."}]')
    assert F.fetch_product_faq("5014148635") == [{"question": "Is it brushless?", "answer": "Yes."}]
    _box_answer(monkeypatch, 500, "")
    with pytest.raises(F.LowesUpstreamError):
        F.fetch_product_faq("5014148635")


def test_any_other_json_surface_still_fails_on_204(monkeypatch):
    _box_answer(monkeypatch, 204, "")
    with pytest.raises(F.LowesUpstreamError):
        F.box_json("/wpd/5014148635/productdetail/0595/Guest", "product 5014148635")
